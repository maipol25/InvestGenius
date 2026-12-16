"""Pre-generate the 5 showcase preset reports (VOO, QQQM, AAPL, NVDA, TTWO) in EN & ZH.

Usage:
    python backend/app/db/seed_presets.py              # Generate JSON seed file + upsert to DB (if reachable)
    python backend/app/db/seed_presets.py --json-only  # Only write backend/app/db/preset_seeds.json
    python backend/app/db/seed_presets.py --db-only    # Only load existing preset_seeds.json into DB
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Literal

_REPO_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_DIR = _REPO_ROOT / "backend"
for p in (str(_REPO_ROOT), str(_BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.agents.graph import run_analysis
from app.db.database import (
    PRESET_SEEDS_PATH,
    PRESET_TICKER_ORDER,
    dispose_db,
    init_db,
    load_preset_seeds_if_empty,
    save_report,
)
from app.schemas.report import AnalysisReport


async def generate_presets(
    tickers: list[str],
    languages: list[Literal["en", "zh"]],
    output_path: Path = PRESET_SEEDS_PATH,
) -> list[AnalysisReport]:
    reports: list[AnalysisReport] = []
    # Preserve any already-generated presets in output_path so partial runs can resume cleanly
    existing: dict[tuple[str, str], dict] = {}
    if output_path.exists():
        try:
            for item in json.loads(output_path.read_text(encoding="utf-8")):
                existing[(item["ticker"], item["language"])] = item
        except Exception:
            existing = {}

    for lang in languages:
        for ticker in tickers:
            print(f"[seed_presets] Generating {ticker} ({lang})...", file=sys.stderr, flush=True)
            report = await run_analysis(ticker, language=lang, strategy_id="steady_compounder")
            reports.append(report)
            existing[(report.ticker, report.language)] = report.model_dump(mode="json")
            # Flush after every ticker so progress is never lost
            ordered_dump = list(existing.values())
            output_path.write_text(
                json.dumps(ordered_dump, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            print(
                f"  -> Done {report.ticker} ({lang}): score={report.valuation_thermometer.score}, "
                f"guardrail={report.guardrail.passed} ({report.guardrail.matched_numbers_count}/"
                f"{report.guardrail.checked_numbers_count})",
                file=sys.stderr,
                flush=True,
            )
    return reports


async def _main_async() -> None:
    parser = argparse.ArgumentParser(description="Seed 5 preset ValueGuard demo reports.")
    parser.add_argument("--json-only", action="store_true", help="Only generate preset_seeds.json")
    parser.add_argument("--db-only", action="store_true", help="Only import preset_seeds.json into DB")
    parser.add_argument(
        "--langs",
        default="en,zh",
        help="Comma-separated languages to generate (default: en,zh)",
    )
    parser.add_argument(
        "--tickers",
        default=",".join(PRESET_TICKER_ORDER),
        help="Comma-separated tickers (default: VOO,QQQM,AAPL,NVDA,TTWO)",
    )
    args = parser.parse_args()

    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    languages: list[Literal["en", "zh"]] = [
        "zh" if l.strip() == "zh" else "en" for l in args.langs.split(",") if l.strip()
    ]

    if args.db_only:
        await init_db()
        count = await load_preset_seeds_if_empty(PRESET_SEEDS_PATH)
        print(f"Imported {count} preset reports into database.")
        await dispose_db()
        return

    reports = await generate_presets(tickers=tickers, languages=languages)
    print(f"Saved {len(reports)} preset report(s) to {PRESET_SEEDS_PATH}")

    if not args.json_only:
        try:
            await init_db()
            for rep in reports:
                await save_report(rep, is_preset=True)
            print(f"Upserted {len(reports)} preset report(s) into database.")
        except Exception as exc:
            print(f"DB upsert skipped (PostgreSQL not reachable yet): {exc}", file=sys.stderr)
        finally:
            await dispose_db()


if __name__ == "__main__":
    asyncio.run(_main_async())
