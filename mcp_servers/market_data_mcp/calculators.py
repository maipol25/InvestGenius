from __future__ import annotations

import math
import re

from app.schemas.market import (
    ThermometerBreakdownItem,
    ThermometerZone,
    TrailingPeStatus,
    ValuationThermometer,
)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def safe_round(value: float | None, digits: int = 2) -> float | None:
    if value is None or math.isnan(value) or math.isinf(value):
        return None
    return round(float(value), digits)


def normalize_ticker(raw_ticker: str) -> str:
    """Normalize user input ticker (e.g., '0700' or '700.hk' -> '0700.HK', 'nvda' -> 'NVDA')."""
    cleaned = raw_ticker.strip().upper()
    if not cleaned:
        raise ValueError("Ticker cannot be empty.")

    # Pure numeric Hong Kong stock code (e.g., 700 -> 0700.HK, 03195 -> 3195.HK)
    if re.fullmatch(r"\d{1,5}", cleaned):
        stripped = cleaned.lstrip("0")
        if not stripped:
            raise ValueError(f"Invalid ticker '{raw_ticker}'.")
        return f"{stripped.zfill(4)}.HK"

    # HK ticker with leading/short digits (e.g., 700.HK -> 0700.HK, 03195.HK -> 3195.HK)
    hk_match = re.fullmatch(r"(\d{1,5})\.HK", cleaned)
    if hk_match:
        stripped = hk_match.group(1).lstrip("0")
        if not stripped:
            raise ValueError(f"Invalid ticker '{raw_ticker}'.")
        return f"{stripped.zfill(4)}.HK"

    return cleaned


def classify_trailing_pe(
    trailing_pe: float | None,
    forward_pe: float | None = None,
) -> tuple[TrailingPeStatus, str | None]:
    """Safeguard against negative or distorted trailing PE (e.g., TTWO pre-launch R&D cycles)."""
    if trailing_pe is None:
        note = (
            "Static Trailing PE is unavailable (often due to negative GAAP net income during "
            "heavy R&D or investment cycles). Evaluating Forward PE, P/S, and Cash-to-Debt instead."
        )
        return "MISSING", note

    if trailing_pe <= 0 or trailing_pe > 150:
        detail = (
            f"Trailing PE ({trailing_pe:.1f}x) is negative or temporarily distorted "
            "(common during major product R&D cycles or cyclical earnings troughs)."
        )
        if forward_pe is not None and forward_pe > 0:
            detail += f" Falling back to Forward PE ({forward_pe:.1f}x) and balance sheet strength."
        else:
            detail += " Evaluating P/S and Cash-to-Debt instead."
        return "NEGATIVE_OR_DISTORTED", detail

    return "NORMAL", None


def score_to_zone(score: float) -> ThermometerZone:
    if score <= 35.0:
        return "COOL"
    if score <= 65.0:
        return "FAIR"
    return "HOT"


def _aggregate_thermometer(
    asset_type: str,
    raw_components: list[tuple[str, float, float | None, str]],
) -> ValuationThermometer:
    """Re-normalize weights across available components and compute final 0-100 score."""
    available_weight = sum(w for _, w, s, _ in raw_components if s is not None)
    breakdown: list[ThermometerBreakdownItem] = []
    missing: list[str] = []

    if available_weight <= 0:
        for name, weight, _, detail in raw_components:
            missing.append(name)
            breakdown.append(
                ThermometerBreakdownItem(
                    component=name,
                    weight_original=weight,
                    weight_effective=0.0,
                    sub_score=None,
                    detail=detail,
                )
            )
        return ValuationThermometer(
            score=50.0,
            zone="FAIR",
            asset_type=asset_type,  # type: ignore[arg-type]
            breakdown=breakdown,
            missing_components=missing,
        )

    weighted_sum = 0.0
    for name, weight, sub_score, detail in raw_components:
        if sub_score is None:
            missing.append(name)
            breakdown.append(
                ThermometerBreakdownItem(
                    component=name,
                    weight_original=weight,
                    weight_effective=0.0,
                    sub_score=None,
                    detail=detail,
                )
            )
        else:
            eff_weight = weight / available_weight
            weighted_sum += sub_score * eff_weight
            breakdown.append(
                ThermometerBreakdownItem(
                    component=name,
                    weight_original=weight,
                    weight_effective=round(eff_weight, 4),
                    sub_score=round(sub_score, 2),
                    detail=detail,
                )
            )

    final_score = round(clamp(weighted_sum, 0.0, 100.0), 1)
    return ValuationThermometer(
        score=final_score,
        zone=score_to_zone(final_score),
        asset_type=asset_type,  # type: ignore[arg-type]
        breakdown=breakdown,
        missing_components=missing,
    )


def compute_equity_thermometer(
    *,
    current_price: float | None,
    low_3y: float | None,
    high_3y: float | None,
    forward_pe: float | None,
    trailing_pe: float | None,
    trailing_pe_status: TrailingPeStatus,
    analyst_target_mean: float | None,
    fcf_yield_pct: float | None,
    dividend_yield_pct: float | None,
    max_fair_pe: float = 28.0,
) -> ValuationThermometer:
    """Deterministic Anti-FOMO Valuation Thermometer (0-100) for EQUITY assets."""
    # 1. 3Y Price Position Percentile (35%)
    pos_score: float | None = None
    pos_detail = "Missing 3Y price range."
    if (
        current_price is not None
        and low_3y is not None
        and high_3y is not None
        and high_3y > low_3y
    ):
        pos_score = clamp((current_price - low_3y) / (high_3y - low_3y) * 100.0)
        pos_detail = f"Price at {pos_score:.1f}% of 3Y range ({low_3y:.2f} - {high_3y:.2f})."

    # 2. Valuation Multiple Heat (30%) — prefer Forward PE, fallback to NORMAL Trailing PE
    pe_score: float | None = None
    pe_detail = "No usable Forward or Trailing PE available."
    effective_pe: float | None = None
    pe_label = ""
    if forward_pe is not None and 0 < forward_pe <= 250:
        effective_pe = forward_pe
        pe_label = "Forward PE"
    elif trailing_pe_status == "NORMAL" and trailing_pe is not None and trailing_pe > 0:
        effective_pe = trailing_pe
        pe_label = "Trailing PE"

    if effective_pe is not None and max_fair_pe > 0:
        # Ratio 1.0 (at max_fair_pe) -> 50 (Fair), 1.5x -> 75 (Hot), 0.5x -> 25 (Cool)
        ratio = effective_pe / max_fair_pe
        pe_score = clamp(50.0 * ratio)
        pe_detail = (
            f"{pe_label} {effective_pe:.1f}x vs strategy fair cap {max_fair_pe:.1f}x "
            f"(heat {pe_score:.1f})."
        )

    # 3. Analyst Target Upside/Downside (20%)
    target_score: float | None = None
    target_detail = "Analyst consensus target unavailable."
    if current_price is not None and current_price > 0 and analyst_target_mean is not None and analyst_target_mean > 0:
        upside_pct = (analyst_target_mean - current_price) / current_price * 100.0
        # 0% upside -> 55; +30% upside -> 17.5; -20% (above target) -> 80
        target_score = clamp(55.0 - upside_pct * 1.25)
        target_detail = (
            f"Consensus target {analyst_target_mean:.2f} implies {upside_pct:+.1f}% "
            f"upside (heat {target_score:.1f})."
        )

    # 4. Shareholder Yield Cushion (15%)
    yield_score: float | None = None
    yield_detail = "FCF yield and dividend yield both unavailable."
    if fcf_yield_pct is not None or dividend_yield_pct is not None:
        total_yield = (fcf_yield_pct or 0.0) + (dividend_yield_pct or 0.0)
        # 0% yield -> 75; 3% -> 45; 6%+ -> 15; negative FCF -> up to 95
        yield_score = clamp(75.0 - total_yield * 10.0)
        yield_detail = (
            f"Combined shareholder yield {total_yield:.2f}% "
            f"(FCF {fcf_yield_pct if fcf_yield_pct is not None else 'N/A'}% + "
            f"Div {dividend_yield_pct if dividend_yield_pct is not None else 'N/A'}%)."
        )

    return _aggregate_thermometer(
        "EQUITY",
        [
            ("3Y Price Position", 0.35, pos_score, pos_detail),
            ("Valuation Multiple Heat", 0.30, pe_score, pe_detail),
            ("Analyst Target Consensus", 0.20, target_score, target_detail),
            ("Shareholder Yield Cushion", 0.15, yield_score, yield_detail),
        ],
    )


def compute_etf_thermometer(
    *,
    current_price: float | None,
    low_3y: float | None,
    high_3y: float | None,
    ma_200d: float | None,
) -> ValuationThermometer:
    """Deterministic Anti-FOMO Valuation Thermometer (0-100) for ETF assets."""
    # 1. 3Y Price Position Percentile (50%)
    pos_score: float | None = None
    pos_detail = "Missing 3Y price range."
    if (
        current_price is not None
        and low_3y is not None
        and high_3y is not None
        and high_3y > low_3y
    ):
        pos_score = clamp((current_price - low_3y) / (high_3y - low_3y) * 100.0)
        pos_detail = f"Price at {pos_score:.1f}% of 3Y range ({low_3y:.2f} - {high_3y:.2f})."

    # 2. Distance from 200-Day Moving Average (30%)
    ma_score: float | None = None
    ma_detail = "200-day moving average unavailable."
    if current_price is not None and ma_200d is not None and ma_200d > 0:
        dist_pct = (current_price - ma_200d) / ma_200d * 100.0
        # 0% -> 50; +15% -> 87.5; -15% -> 12.5
        ma_score = clamp(50.0 + dist_pct * 2.5)
        ma_detail = f"Trading {dist_pct:+.1f}% vs 200D MA ({ma_200d:.2f})."

    # 3. Current Drawdown from 3Y High (20%)
    dd_score: float | None = None
    dd_detail = "3Y high unavailable."
    if current_price is not None and high_3y is not None and high_3y > 0:
        dd_pct = max(0.0, (high_3y - current_price) / high_3y * 100.0)
        # 0% drawdown (at peak) -> 90; 10% pullback -> 55; 25% pullback -> 2.5
        dd_score = clamp(90.0 - dd_pct * 3.5)
        dd_detail = f"Current drawdown {dd_pct:.1f}% below 3Y high ({high_3y:.2f})."

    return _aggregate_thermometer(
        "ETF",
        [
            ("3Y Price Position", 0.50, pos_score, pos_detail),
            ("200-Day MA Stretch", 0.30, ma_score, ma_detail),
            ("Drawdown from 3Y High", 0.20, dd_score, dd_detail),
        ],
    )


def compute_cagr_and_max_drawdown(
    closes: list[float],
    years: float,
) -> tuple[float | None, float | None]:
    """Compute annualized return (CAGR %) and maximum peak-to-trough drawdown (%) from closes."""
    valid = [c for c in closes if c is not None and c > 0 and not math.isnan(c)]
    if len(valid) < 2 or years <= 0:
        return None, None

    start_price = valid[0]
    end_price = valid[-1]
    cagr_pct = ((end_price / start_price) ** (1.0 / years) - 1.0) * 100.0

    peak = valid[0]
    max_dd = 0.0
    for price in valid:
        if price > peak:
            peak = price
        dd = (peak - price) / peak * 100.0
        if dd > max_dd:
            max_dd = dd

    return round(cagr_pct, 2), round(max_dd, 2)
