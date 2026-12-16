from __future__ import annotations

import math
import re
from typing import Literal

from app.schemas.market import (
    QuadrantCode,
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
        valuation_safety_score=round(clamp(100.0 - final_score, 0.0, 100.0), 1),
    )


def _classify_quadrant(
    *,
    quality: float | None,
    safety: float,
    completeness: int,
) -> QuadrantCode:
    if quality is None or completeness <= 50:
        return "LOW_CONFIDENCE"
    if quality >= 75.0 and safety >= 65.0:
        return "GOLDEN_ZONE"
    if quality >= 75.0 and safety < 65.0:
        return "QUALITY_EXPENSIVE"
    if quality >= 55.0 and safety >= 70.0:
        return "VALUE_CASH_COW"
    if quality < 55.0 and safety >= 70.0:
        return "VALUE_TRAP"
    return "BALANCED"


def enrich_equity_2d_score(
    thermometer: ValuationThermometer,
    *,
    roe_pct: float | None,
    free_cash_flow: float | None,
    fcf_yield_pct: float | None,
    revenue_growth_yoy_pct: float | None,
    net_income_growth_yoy_pct: float | None,
    debt_to_equity: float | None,
    cash_to_debt: float | None,
) -> ValuationThermometer:
    """Attach 2D Quality x Valuation Safety composite score with Anti-Value-Trap, Missing-Data Cap & 4-Quadrant tag."""
    safety = round(clamp(100.0 - thermometer.score, 0.0, 100.0), 1)
    weighted_pillars: list[tuple[float, float]] = []

    # 1. Growth (30% weight — distinguishes true compounders from stalled cash cows)
    growth_vals = [v for v in (revenue_growth_yoy_pct, net_income_growth_yoy_pct) if v is not None]
    avg_g: float | None = None
    if growth_vals:
        avg_g = sum(growth_vals) / len(growth_vals)
        if avg_g >= 20.0:
            s_g = 95.0
        elif avg_g >= 12.0:
            s_g = 78.0 + (avg_g - 12.0) * 2.1
        elif avg_g >= 5.0:
            s_g = 52.0 + (avg_g - 5.0) * 3.7
        elif avg_g >= 0.0:
            s_g = 38.0 + avg_g * 2.8
        else:
            s_g = clamp(38.0 + avg_g * 2.0, 10.0, 38.0)
        weighted_pillars.append((0.30, clamp(s_g)))

    # 2. Profitability — ROE (25% weight; cap ROE credit when earnings growth is stalled <6%)
    if roe_pct is not None:
        if roe_pct >= 25.0:
            s_roe = 92.0
        elif roe_pct >= 15.0:
            s_roe = 74.0 + (roe_pct - 15.0) * 1.8
        elif roe_pct >= 5.0:
            s_roe = 45.0 + (roe_pct - 5.0) * 2.9
        elif roe_pct > 0.0:
            s_roe = 25.0 + roe_pct * 4.0
        else:
            s_roe = 15.0
        if avg_g is not None and avg_g < 6.0:
            s_roe = min(s_roe, 76.0)
        weighted_pillars.append((0.25, clamp(s_roe)))

    # 3. Free Cash Flow Quality (25% weight)
    if free_cash_flow is not None or fcf_yield_pct is not None:
        if free_cash_flow is not None and free_cash_flow < 0:
            s_fcf = 20.0
        elif fcf_yield_pct is not None:
            s_fcf = clamp(55.0 + fcf_yield_pct * 6.0, 20.0, 90.0)
        else:
            s_fcf = 70.0
        weighted_pillars.append((0.25, s_fcf))

    # 4. Balance Sheet Fortress — D/E & Cash/Debt (20% weight)
    if debt_to_equity is not None or cash_to_debt is not None:
        bs_parts: list[float] = []
        if debt_to_equity is not None:
            if debt_to_equity <= 0.5:
                bs_parts.append(92.0)
            elif debt_to_equity <= 1.2:
                bs_parts.append(75.0)
            elif debt_to_equity <= 2.0:
                bs_parts.append(50.0)
            else:
                bs_parts.append(22.0)
        if cash_to_debt is not None:
            if cash_to_debt >= 1.5:
                bs_parts.append(92.0)
            elif cash_to_debt >= 0.8:
                bs_parts.append(76.0)
            elif cash_to_debt >= 0.35:
                bs_parts.append(55.0)
            else:
                bs_parts.append(30.0)
        weighted_pillars.append((0.20, sum(bs_parts) / len(bs_parts)))

    completeness = int(round((len(weighted_pillars) / 4.0) * 100))
    confidence: Literal["HIGH", "MEDIUM", "LOW"] = (
        "HIGH" if completeness >= 75 else ("MEDIUM" if completeness == 50 else "LOW")
    )
    if weighted_pillars:
        total_w = sum(w for w, _ in weighted_pillars)
        quality = round(sum(w * s for w, s in weighted_pillars) / total_w, 1)
    else:
        quality = None

    quadrant = _classify_quadrant(quality=quality, safety=safety, completeness=completeness)

    warning: str | None = None
    if quality is not None:
        composite = round(0.55 * quality + 0.45 * safety, 1)
    else:
        composite = round(min(50.0, safety), 1)

    if completeness <= 50 or quality is None:
        if composite > 55.0:
            composite = 55.0
        warning = (
            f"数据完整度偏低（{completeness}%，核心质量指标缺失 ≥2 项），"
            "已触发置信度封顶（上限 55 分），暂不给出高评级。"
        )
    elif quality < 55.0 and safety >= 70.0:
        if composite > 59.0:
            composite = 59.0
        warning = (
            f"疑似价值陷阱（质量分 {quality:.1f} < 55）："
            "估值虽偏低但基本面质量偏弱，谨防接飞刀。"
        )
    elif quality < 50.0:
        if composite > 59.0:
            composite = 59.0
        warning = f"基本面质量偏弱（质量分 {quality:.1f} < 50），综合分已封顶，请谨慎评估。"

    return thermometer.model_copy(
        update={
            "valuation_safety_score": safety,
            "quality_score": quality,
            "composite_score": round(clamp(composite, 0.0, 100.0), 1),
            "data_completeness_pct": completeness,
            "confidence_level": confidence,
            "quadrant": quadrant,
            "value_trap_warning": warning,
        }
    )


def enrich_etf_2d_score(
    thermometer: ValuationThermometer,
    *,
    expense_ratio_pct: float | None,
    cagr_3y_pct: float | None,
    max_drawdown_3y_pct: float | None,
    top_10_weight_pct: float | None,
) -> ValuationThermometer:
    """Attach 2D Quality x Valuation Safety composite score for ETFs."""
    safety = round(clamp(100.0 - thermometer.score, 0.0, 100.0), 1)
    pillar_scores: list[float] = []

    if expense_ratio_pct is not None:
        if expense_ratio_pct <= 0.10:
            pillar_scores.append(95.0)
        elif expense_ratio_pct <= 0.20:
            pillar_scores.append(85.0)
        elif expense_ratio_pct <= 0.45:
            pillar_scores.append(65.0)
        else:
            pillar_scores.append(35.0)

    if cagr_3y_pct is not None:
        pillar_scores.append(clamp(50.0 + cagr_3y_pct * 2.5, 15.0, 95.0))

    if max_drawdown_3y_pct is not None:
        pillar_scores.append(clamp(100.0 - max_drawdown_3y_pct * 1.4, 20.0, 95.0))

    if top_10_weight_pct is not None:
        pillar_scores.append(90.0 if top_10_weight_pct <= 35 else (75.0 if top_10_weight_pct <= 55 else 55.0))

    completeness = int(round((len(pillar_scores) / 4.0) * 100))
    confidence: Literal["HIGH", "MEDIUM", "LOW"] = (
        "HIGH" if completeness >= 75 else ("MEDIUM" if completeness == 50 else "LOW")
    )
    quality = round(sum(pillar_scores) / len(pillar_scores), 1) if pillar_scores else None
    composite = round(0.55 * quality + 0.45 * safety, 1) if quality is not None else round(min(55.0, safety), 1)

    warning: str | None = None
    if completeness <= 25:
        composite = min(composite, 55.0)
        warning = f"ETF 核心指标完整度较低（{completeness}%），已触发置信度封顶。"
    elif quality is not None and quality < 50.0:
        composite = min(composite, 59.0)
        warning = f"ETF 质量分偏低（{quality:.1f} < 50），请注意费用、回撤或长期收益偏弱风险。"

    quadrant = _classify_quadrant(quality=quality, safety=safety, completeness=completeness)
    return thermometer.model_copy(
        update={
            "valuation_safety_score": safety,
            "quality_score": quality,
            "composite_score": round(clamp(composite, 0.0, 100.0), 1),
            "data_completeness_pct": completeness,
            "confidence_level": confidence,
            "quadrant": quadrant,
            "value_trap_warning": warning,
        }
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
