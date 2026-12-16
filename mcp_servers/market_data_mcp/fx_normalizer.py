from __future__ import annotations

import logging
from typing import Callable

import yfinance as yf

from app.schemas.market import CurrencyAudit

logger = logging.getLogger(__name__)

_CURRENCY_ALIASES: dict[str, str] = {
    "RMB": "CNY",
    "CNH": "CNY",
}


def canonical_currency(code: str | None, default: str = "USD") -> str:
    if not code:
        return default
    cleaned = code.strip().upper()
    return _CURRENCY_ALIASES.get(cleaned, cleaned)


def fetch_fx_rate(from_ccy: str, to_ccy: str) -> float | None:
    """Fetch live FX rate converting 1 unit of `from_ccy` into `to_ccy` via yfinance."""
    src = canonical_currency(from_ccy)
    dst = canonical_currency(to_ccy)
    if src == dst:
        return 1.0

    # Try direct pair first (e.g., CNYHKD=X)
    for pair, invert in ((f"{src}{dst}=X", False), (f"{dst}{src}=X", True)):
        try:
            fx_ticker = yf.Ticker(pair)
            hist = fx_ticker.history(period="5d")
            if hist is not None and not hist.empty and "Close" in hist.columns:
                last_close = float(hist["Close"].dropna().iloc[-1])
                if last_close > 0:
                    return (1.0 / last_close) if invert else last_close
        except Exception as exc:  # pragma: no cover - network defensive
            logger.warning("FX pair lookup failed for %s: %s", pair, exc)

    return None


def build_currency_audit(
    trading_currency: str | None,
    reporting_currency: str | None,
    fx_fetcher: Callable[[str, str], float | None] = fetch_fx_rate,
) -> CurrencyAudit:
    """Inspect trading vs reporting currency and determine FX rate if mismatched."""
    t_ccy = canonical_currency(trading_currency, default="USD")
    r_ccy = canonical_currency(reporting_currency, default=t_ccy)

    if t_ccy == r_ccy:
        return CurrencyAudit(
            trading_currency=t_ccy,
            reporting_currency=r_ccy,
            fx_rate_applied=1.0,
            normalized=False,
            note=f"Trading and reporting currencies match ({t_ccy}).",
        )

    rate = fx_fetcher(r_ccy, t_ccy)
    if rate is None or rate <= 0:
        return CurrencyAudit(
            trading_currency=t_ccy,
            reporting_currency=r_ccy,
            fx_rate_applied=1.0,
            normalized=False,
            note=(
                f"Currency mismatch detected (trades in {t_ccy}, reports in {r_ccy}), "
                "but live FX rate lookup failed; financial amounts left unadjusted."
            ),
        )

    return CurrencyAudit(
        trading_currency=t_ccy,
        reporting_currency=r_ccy,
        fx_rate_applied=round(rate, 4),
        normalized=True,
        note=(
            f"Converted financial statement figures from {r_ccy} to {t_ccy} "
            f"at FX rate {rate:.4f} ({r_ccy}/{t_ccy})."
        ),
    )


def convert_to_trading_currency(amount: float | None, audit: CurrencyAudit) -> float | None:
    """Convert a financial statement figure into trading_currency using CurrencyAudit."""
    if amount is None:
        return None
    if audit.normalized and audit.fx_rate_applied > 0:
        return round(amount * audit.fx_rate_applied, 2)
    return amount
