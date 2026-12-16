from __future__ import annotations

import re
from typing import Any

from app.schemas.market import EquityFundamentals, EtfFundamentals, NewsItem
from app.schemas.report import GuardrailMismatch, GuardrailResult
from app.schemas.strategy import StrategyPlaybook

# Tolerance: ±1.5% relative rounding error
DEFAULT_RELATIVE_TOLERANCE = 0.015

# Extract numeric financial claims with clear financial units or metric keywords.
# Avoid matching dates, years (2020-2035), time windows (90 days, 200-day, 3-year),
# index names (S&P 500, Nasdaq 100), or game titles (GTA 6).
_FINANCIAL_CLAIM_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # Currency-prefixed numbers: $123.45, HK$343.2, US$633.02, $77.3B, ¥100.5
    (
        "currency",
        re.compile(
            r"(?:HK\$|US\$|CN¥|RMB|USD|HKD|CNY|\$|¥)\s*([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*([BMKTbmkt]\b|billion|million|trillion)?",
            re.IGNORECASE,
        ),
    ),
    # Percentages: 15.26%, -40.22%, +94.7%
    (
        "percent",
        re.compile(r"([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*%"),
    ),
    # Multiples: 19.9x, 28.0x
    (
        "multiple",
        re.compile(r"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)\s*[xX](?![A-Za-z0-9])"),
    ),
    # Explicit score out of 100: 22.9/100 or 56.5 / 100
    (
        "score",
        re.compile(r"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)\s*/\s*100\b"),
    ),
    # Named financial metrics followed by a bare number (PE, ROE, P/S, thermometer, D/E, cash-to-debt)
    (
        "metric",
        re.compile(
            r"\b(?:trailing\s+p/?e|forward\s+p/?e|p/?e|p/?s|roe|fcf\s+yield|debt[- ]to[- ]equity|d/?e|cash[- ]to[- ]debt|thermometer(?:\s+score)?|score|expense\s+ratio|cagr|drawdown)\s*(?:of|is|at|=|:)?\s*([+-]?\d+(?:\.\d+)?)",
            re.IGNORECASE,
        ),
    ),
]

# Non-financial numeric contexts to ignore (e.g. "100%", "0%", or index names)
_IGNORE_CONTEXT_PATTERNS = [
    re.compile(r"\bS&P\s*500\b", re.IGNORECASE),
    re.compile(r"\bNasdaq[- ]?100\b", re.IGNORECASE),
    re.compile(r"\bRussell\s*2000\b", re.IGNORECASE),
    re.compile(r"\b(?:top|前)\s*10\b", re.IGNORECASE),
]


def _scale_suffix(value: float, suffix: str | None) -> list[float]:
    """Return possible scaled interpretations of a suffixed number (e.g., 77.3B -> 77.3e9 and 77.3)."""
    vals = [value]
    if not suffix:
        return vals
    s = suffix.lower()
    if s in ("t", "trillion"):
        vals.append(value * 1e12)
    elif s in ("b", "billion"):
        vals.append(value * 1e9)
    elif s in ("m", "million"):
        vals.append(value * 1e6)
    elif s in ("k",):
        vals.append(value * 1e3)
    return vals


def _add_scaled_variants(pool: set[float], val: float) -> None:
    """Add raw value and common human-readable scales (B/M/T and abs value) to the grounded pool."""
    pool.add(val)
    pool.add(abs(val))
    av = abs(val)
    if av >= 1e12:
        pool.add(val / 1e12)
        pool.add(av / 1e12)
        pool.add(val / 1e9)
        pool.add(av / 1e9)
    elif av >= 1e9:
        pool.add(val / 1e9)
        pool.add(av / 1e9)
        pool.add(val / 1e6)
        pool.add(av / 1e6)
    elif av >= 1e6:
        pool.add(val / 1e6)
        pool.add(av / 1e6)


def collect_grounded_numbers(
    fundamentals: EquityFundamentals | EtfFundamentals,
    strategy: StrategyPlaybook | None = None,
) -> set[float]:
    """Collect every deterministic numerical truth from raw MCP fundamentals and strategy rules."""
    pool: set[float] = set()

    def _walk(obj: Any) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            _add_scaled_variants(pool, float(obj))
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    _walk(fundamentals.model_dump())

    # Derived deterministic values that are directly implied by MCP fields:
    # e.g., combined shareholder yield (fcf_yield + dividend_yield)
    if isinstance(fundamentals, EquityFundamentals):
        fcf_y = fundamentals.fcf_yield_pct or 0.0
        div_y = fundamentals.dividend_yield_pct or 0.0
        if fundamentals.fcf_yield_pct is not None or fundamentals.dividend_yield_pct is not None:
            pool.add(round(fcf_y + div_y, 2))
        if fundamentals.current_price and fundamentals.high_3y and fundamentals.high_3y > 0:
            dd = max(0.0, (fundamentals.high_3y - fundamentals.current_price) / fundamentals.high_3y * 100.0)
            pool.add(round(dd, 2))

    # Standard zone thresholds (35, 65, 100) and strategy thresholds
    pool.update({0.0, 35.0, 65.0, 100.0})
    if strategy is not None:
        _walk(strategy.quant_rules.model_dump())

    return pool


def _collect_news_numbers(news_items: list[NewsItem]) -> set[float]:
    """Extract numbers explicitly present in raw MCP news titles/snippets."""
    pool: set[float] = set()
    num_re = re.compile(r"([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*([BMKTbmkt]\b|billion|million|trillion)?")
    for item in news_items:
        text = f"{item.title} {item.snippet}"
        for match in num_re.finditer(text):
            raw = match.group(1).replace(",", "")
            try:
                val = float(raw)
            except ValueError:
                continue
            for v in _scale_suffix(val, match.group(2)):
                _add_scaled_variants(pool, v)
    return pool


def extract_numeric_claims(text: str) -> list[tuple[str, list[float], str]]:
    """Extract (raw_token, candidate_float_values, context_snippet) from narrative text."""
    claims: list[tuple[str, list[float], str]] = []
    seen_spans: set[tuple[int, int]] = set()

    for kind, pattern in _FINANCIAL_CLAIM_PATTERNS:
        for match in pattern.finditer(text):
            span = match.span()
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
                continue

            start_ctx = max(0, span[0] - 25)
            end_ctx = min(len(text), span[1] + 25)
            ctx = text[start_ctx:end_ctx].strip()

            # Skip index names / non-financial boilerplate if overlapping
            if any(p.search(ctx) for p in _IGNORE_CONTEXT_PATTERNS):
                continue

            raw_num = match.group(1).replace(",", "")
            try:
                val = float(raw_num)
            except ValueError:
                continue

            suffix = match.group(2) if kind == "currency" and match.lastindex and match.lastindex >= 2 else None
            candidates = _scale_suffix(val, suffix)
            seen_spans.add(span)
            claims.append((match.group(0).strip(), candidates, ctx))

    return claims


def _matches_pool(
    candidates: list[float],
    pool: set[float],
    rel_tol: float = DEFAULT_RELATIVE_TOLERANCE,
) -> bool:
    for cand in candidates:
        for truth in pool:
            # Small absolute floor to handle rounding of small decimals (e.g. 0.03% -> 0.03)
            abs_floor = 0.01 if abs(truth) < 1.0 else 0.06
            allowed = max(abs(truth) * rel_tol, abs_floor)
            if abs(cand - truth) <= allowed:
                return True
            # Also match unsigned magnitude when text phrases "-5.83%" as "down 5.83%"
            if abs(abs(cand) - abs(truth)) <= allowed:
                return True
    return False


def verify_draft_report(
    *,
    draft_narrative: dict[str, Any],
    fundamentals: EquityFundamentals | EtfFundamentals,
    news_items: list[NewsItem],
    strategy: StrategyPlaybook | None = None,
    retry_count: int = 0,
    rel_tol: float = DEFAULT_RELATIVE_TOLERANCE,
) -> GuardrailResult:
    """Deterministic Python Guardrail:
    1. Verifies every numeric financial claim in the LLM narrative against raw MCP numbers (±1.5%).
    2. Verifies every RiskEvent URL exists verbatim in fetched news_items.
    """
    core_pool = collect_grounded_numbers(fundamentals, strategy=strategy)
    news_pool = core_pool | _collect_news_numbers(news_items)
    valid_urls = {item.url.strip() for item in news_items if item.url}

    core_texts: list[tuple[str, str]] = []
    if draft_narrative.get("verdict_summary"):
        core_texts.append(("verdict_summary", str(draft_narrative["verdict_summary"])))

    for key, analogy in (draft_narrative.get("card_analogies") or {}).items():
        if analogy:
            core_texts.append((f"card_analogies.{key}", str(analogy)))

    for idx, pt in enumerate(draft_narrative.get("bull_case") or []):
        title = pt.get("title", "") if isinstance(pt, dict) else getattr(pt, "title", "")
        detail = pt.get("detail", "") if isinstance(pt, dict) else getattr(pt, "detail", "")
        core_texts.append((f"bull_case[{idx}]", f"{title} {detail}"))

    for idx, pt in enumerate(draft_narrative.get("bear_case") or []):
        title = pt.get("title", "") if isinstance(pt, dict) else getattr(pt, "title", "")
        detail = pt.get("detail", "") if isinstance(pt, dict) else getattr(pt, "detail", "")
        core_texts.append((f"bear_case[{idx}]", f"{title} {detail}"))

    for idx, note in enumerate(draft_narrative.get("cross_verification_notes") or []):
        core_texts.append((f"cross_verification_notes[{idx}]", str(note)))

    checked = 0
    matched = 0
    mismatches: list[GuardrailMismatch] = []

    # 1. Verify core financial narrative against strict fundamentals + strategy pool
    for field_name, text in core_texts:
        for raw_token, candidates, ctx in extract_numeric_claims(text):
            checked += 1
            if _matches_pool(candidates, core_pool, rel_tol=rel_tol):
                matched += 1
            else:
                mismatches.append(
                    GuardrailMismatch(
                        claimed_value=raw_token,
                        context=f"[{field_name}] ...{ctx}...",
                        reason=(
                            f"Value '{raw_token}' does not match any grounded MCP fundamental "
                            f"metric within ±{rel_tol * 100:.1f}% tolerance."
                        ),
                    )
                )

    # 2. Verify risk radar URLs and news-grounded numbers
    invalid_urls: list[str] = []
    for idx, event in enumerate(draft_narrative.get("risk_radar") or []):
        if isinstance(event, dict):
            url = str(event.get("url") or "").strip()
            headline = str(event.get("headline") or "")
            summary = str(event.get("summary") or "")
        else:
            url = str(getattr(event, "url", "") or "").strip()
            headline = str(getattr(event, "headline", "") or "")
            summary = str(getattr(event, "summary", "") or "")

        if not url or url not in valid_urls:
            invalid_urls.append(url or f"<missing_url_at_risk_radar[{idx}]>")

        for raw_token, candidates, ctx in extract_numeric_claims(f"{headline} {summary}"):
            checked += 1
            if _matches_pool(candidates, news_pool, rel_tol=rel_tol):
                matched += 1
            else:
                mismatches.append(
                    GuardrailMismatch(
                        claimed_value=raw_token,
                        context=f"[risk_radar[{idx}]] ...{ctx}...",
                        reason=(
                            f"Value '{raw_token}' in risk_radar does not match raw MCP fundamentals "
                            f"or fetched news snippets within ±{rel_tol * 100:.1f}% tolerance."
                        ),
                    )
                )

    passed = len(mismatches) == 0 and len(invalid_urls) == 0
    warning: str | None = None
    if not passed and retry_count >= 2:
        warning = (
            f"Guardrail flagged {len(mismatches)} unverified number(s) and "
            f"{len(invalid_urls)} invalid URL(s) after {retry_count} self-correction retries."
        )

    return GuardrailResult(
        passed=passed,
        checked_numbers_count=checked,
        matched_numbers_count=matched,
        mismatches=mismatches,
        invalid_urls=invalid_urls,
        retry_count=retry_count,
        warning=warning,
    )
