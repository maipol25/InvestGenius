from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings
from app.db.models import Base, MarketCacheRecord, RateLimitRecord, ReportRecord
from app.schemas.report import AnalysisReport

logger = logging.getLogger(__name__)

PRESET_TICKER_ORDER = ["VOO", "QQQM", "AAPL", "NVDA", "TTWO"]
PRESET_SEEDS_PATH = Path(__file__).resolve().parent / "preset_seeds.json"

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def configure_database(database_url: str | None = None) -> async_sessionmaker[AsyncSession]:
    """Initialize (or reconfigure, e.g. in tests) the async SQLAlchemy engine & session factory."""
    global _engine, _session_factory
    url = database_url or get_settings().database_url
    kwargs: dict[str, Any] = {"echo": False, "future": True}
    if url.startswith("postgresql"):
        # Low-memory pool settings for 2C2G VPS (postgres max_connections=20)
        kwargs.update({"pool_size": 5, "max_overflow": 5, "pool_pre_ping": True})
    _engine = create_async_engine(url, **kwargs)
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
    return _session_factory


def is_db_configured() -> bool:
    """Return True if an async DB engine has already been initialized for this process."""
    return _engine is not None


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _session_factory is None:
        return configure_database()
    return _session_factory


async def init_db(database_url: str | None = None) -> None:
    if database_url is not None or _engine is None:
        configure_database(database_url)
    assert _engine is not None
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def dispose_db() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def check_db_health() -> tuple[bool, str]:
    try:
        factory = get_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:
        return False, str(exc)


# ==============================================================================
# Reports Repository
# ==============================================================================


async def save_report(
    report: AnalysisReport,
    *,
    is_preset: bool = False,
) -> AnalysisReport:
    report_id = report.report_id or str(uuid.uuid4())
    saved_report = report.model_copy(update={"report_id": report_id})
    telemetry = {
        "models": sorted({t.model_used for t in saved_report.trace if t.model_used}),
        "prompt_tokens": sum(t.prompt_tokens for t in saved_report.trace),
        "completion_tokens": sum(t.completion_tokens for t in saved_report.trace),
        "sum_node_ms": sum(t.latency_ms for t in saved_report.trace),
        "guardrail_passed": saved_report.guardrail.passed,
        "guardrail_retries": saved_report.guardrail.retry_count,
    }

    factory = get_session_factory()
    async with factory() as session:
        if is_preset:
            # Replace any older preset for the same (ticker, language)
            await session.execute(
                delete(ReportRecord).where(
                    ReportRecord.is_preset.is_(True),
                    ReportRecord.ticker == saved_report.ticker,
                    ReportRecord.language == saved_report.language,
                )
            )
        rec = ReportRecord(
            id=report_id,
            ticker=saved_report.ticker,
            asset_type=saved_report.asset_type,
            language=saved_report.language,
            strategy_id=saved_report.strategy_id,
            is_preset=is_preset,
            report_json=saved_report.model_dump(mode="json"),
            telemetry_json=telemetry,
        )
        session.add(rec)
        await session.commit()
    return saved_report


async def get_report_by_id(report_id: str) -> AnalysisReport | None:
    factory = get_session_factory()
    async with factory() as session:
        rec = await session.get(ReportRecord, report_id)
        if rec is None:
            return None
        return AnalysisReport.model_validate(rec.report_json)


async def get_preset_reports(language: str = "en") -> list[AnalysisReport]:
    lang = "zh" if language == "zh" else "en"
    factory = get_session_factory()
    async with factory() as session:
        stmt = select(ReportRecord).where(
            ReportRecord.is_preset.is_(True),
            ReportRecord.language == lang,
        )
        rows = (await session.execute(stmt)).scalars().all()

    reports_by_ticker: dict[str, AnalysisReport] = {}
    for row in rows:
        reports_by_ticker[row.ticker] = AnalysisReport.model_validate(row.report_json)

    # Return in deterministic showcase order: VOO, QQQM, AAPL, NVDA, TTWO
    ordered: list[AnalysisReport] = []
    for ticker in PRESET_TICKER_ORDER:
        if ticker in reports_by_ticker:
            ordered.append(reports_by_ticker.pop(ticker))
    ordered.extend(reports_by_ticker.values())
    return ordered


async def load_preset_seeds_if_empty(seeds_path: Path = PRESET_SEEDS_PATH) -> int:
    """Import pre-generated preset reports from JSON seed file into DB if presets are missing."""
    if not seeds_path.exists():
        return 0
    existing_en = await get_preset_reports("en")
    existing_zh = await get_preset_reports("zh")
    if len(existing_en) >= len(PRESET_TICKER_ORDER) and len(existing_zh) >= len(PRESET_TICKER_ORDER):
        return 0

    raw = json.loads(seeds_path.read_text(encoding="utf-8"))
    imported = 0
    for item in raw:
        report = AnalysisReport.model_validate(item)
        existing_set = existing_zh if report.language == "zh" else existing_en
        if any(r.ticker == report.ticker for r in existing_set):
            continue
        await save_report(report, is_preset=True)
        imported += 1
    logger.info("Loaded %d preset demo report(s) from %s", imported, seeds_path.name)
    return imported


# ==============================================================================
# Market & News Cache (TTL: 6h market, 2h news)
# ==============================================================================


async def get_cached_payload(cache_key: str) -> dict[str, Any] | None:
    try:
        factory = get_session_factory()
        now = datetime.now(timezone.utc)
        async with factory() as session:
            rec = await session.get(MarketCacheRecord, cache_key)
            if rec is None:
                return None
            exp = rec.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= now:
                await session.delete(rec)
                await session.commit()
                return None
            return rec.payload_json
    except Exception as exc:  # pragma: no cover - cache is best-effort
        logger.debug("Cache read skipped for %s: %s", cache_key, exc)
        return None


async def set_cached_payload(cache_key: str, payload: dict[str, Any], ttl_seconds: int) -> None:
    try:
        factory = get_session_factory()
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        async with factory() as session:
            rec = await session.get(MarketCacheRecord, cache_key)
            if rec is None:
                rec = MarketCacheRecord(
                    cache_key=cache_key,
                    payload_json=payload,
                    expires_at=expires_at,
                )
                session.add(rec)
            else:
                rec.payload_json = payload
                rec.expires_at = expires_at
            await session.commit()
    except Exception as exc:  # pragma: no cover - cache is best-effort
        logger.debug("Cache write skipped for %s: %s", cache_key, exc)


# ==============================================================================
# IP Daily Rate Limiter (3 live runs / IP / day)
# ==============================================================================


async def check_and_increment_rate_limit(
    client_ip: str,
    *,
    daily_limit: int = 3,
    bypass_passcode: str | None = None,
    admin_passcode: str = "",
) -> tuple[bool, int, int]:
    """Returns (allowed, used_count, remaining_count)."""
    if admin_passcode and bypass_passcode and bypass_passcode.strip() == admin_passcode.strip():
        return True, 0, 9999

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    factory = get_session_factory()
    async with factory() as session:
        stmt = select(RateLimitRecord).where(
            RateLimitRecord.client_ip == client_ip,
            RateLimitRecord.date_bucket == today,
        )
        rec = (await session.execute(stmt)).scalar_one_or_none()
        if rec is None:
            rec = RateLimitRecord(client_ip=client_ip, date_bucket=today, request_count=1)
            session.add(rec)
            await session.commit()
            return True, 1, max(0, daily_limit - 1)

        if rec.request_count >= daily_limit:
            return False, rec.request_count, 0

        rec.request_count += 1
        await session.commit()
        return True, rec.request_count, max(0, daily_limit - rec.request_count)
