from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.schemas.market import NewsItem

logger = logging.getLogger(__name__)

# SEC requires a descriptive User-Agent header for fair-access API usage
SEC_USER_AGENT = "InvestGenius Research/1.0 (investgenius-research@local.dev)"
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"

# Material filing types we surface to long-term investors
IMPORTANT_FORMS: dict[str, str] = {
    "10-K": "Annual Report (Full-year financials, risks & subsidiaries)",
    "10-Q": "Quarterly Report (Latest quarterly financials & MD&A)",
    "8-K": "Material Current Event (Earnings, M&A, guidance or leadership change)",
    "20-F": "Foreign Annual Report (Full-year financials & risk disclosures)",
    "6-K": "Foreign Current Report (Material interim corporate update)",
    "SC 13D": "Activist / >5% Major Shareholder Stake Disclosure",
    "SC 13G": "Institutional >5% Passive Stake Disclosure",
}

_TICKER_CIK_CACHE: tuple[float, dict[str, tuple[str, str]]] | None = None
_TICKER_CIK_TTL_SEC = 86400.0  # 24 hours


def _is_us_sec_eligible_ticker(ticker: str) -> bool:
    """Only US-listed tickers (no .HK / .SS / .SZ suffix) have SEC EDGAR CIKs."""
    t = ticker.strip().upper()
    if not t or "." in t:
        return False
    return True


def _load_ticker_cik_map(client: httpx.Client) -> dict[str, tuple[str, str]]:
    """Fetch and cache SEC's official ticker -> (10-digit CIK, company title) mapping."""
    global _TICKER_CIK_CACHE
    now = time.time()
    if _TICKER_CIK_CACHE and (now - _TICKER_CIK_CACHE[0]) < _TICKER_CIK_TTL_SEC:
        return _TICKER_CIK_CACHE[1]

    resp = client.get(SEC_TICKERS_URL, headers={"User-Agent": SEC_USER_AGENT})
    resp.raise_for_status()
    raw = resp.json()

    mapping: dict[str, tuple[str, str]] = {}
    if isinstance(raw, dict):
        for entry in raw.values():
            if not isinstance(entry, dict):
                continue
            sym = str(entry.get("ticker") or "").strip().upper()
            cik_num = entry.get("cik_str")
            title = str(entry.get("title") or sym).strip()
            if sym and cik_num is not None:
                mapping[sym] = (f"{int(cik_num):010d}", title)

    _TICKER_CIK_CACHE = (now, mapping)
    return mapping


def _build_edgar_doc_url(cik_padded: str, accession_number: str, primary_doc: str) -> str:
    cik_int = str(int(cik_padded))
    acc_nodash = accession_number.replace("-", "")
    if primary_doc:
        return f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{primary_doc}"
    return f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{accession_number}-index.htm"


def parse_sec_submissions(
    ticker: str,
    cik_padded: str,
    company_name: str,
    submissions: dict[str, Any],
    days: int = 90,
    max_items: int = 6,
) -> list[NewsItem]:
    """Deterministically parse SEC EDGAR submissions JSON into high-signal NewsItem entries."""
    recent = (submissions.get("filings") or {}).get("recent") or {}
    forms: list[str] = recent.get("form") or []
    dates: list[str] = recent.get("filingDate") or []
    accessions: list[str] = recent.get("accessionNumber") or []
    primary_docs: list[str] = recent.get("primaryDocument") or []
    descriptions: list[str] = recent.get("primaryDocDescription") or []

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    major_items: list[NewsItem] = []
    form4_records: list[tuple[str, str]] = []  # (filing_date, url)

    total = min(len(forms), len(dates), len(accessions))
    for i in range(total):
        form = str(forms[i] or "").strip().upper()
        fdate_str = str(dates[i] or "").strip()
        acc = str(accessions[i] or "").strip()
        pdoc = str(primary_docs[i] or "").strip() if i < len(primary_docs) else ""
        desc = str(descriptions[i] or "").strip() if i < len(descriptions) else ""

        if not fdate_str or not acc:
            continue
        try:
            fdt = datetime.strptime(fdate_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if fdt < cutoff:
            continue

        url = _build_edgar_doc_url(cik_padded, acc, pdoc)

        if form in {"4", "4/A"}:
            form4_records.append((fdate_str, url))
            continue

        if form in IMPORTANT_FORMS:
            meaning = IMPORTANT_FORMS[form]
            extra = f" — {desc}" if desc and desc.upper() != form else ""
            major_items.append(
                NewsItem(
                    title=f"[SEC {form}] {company_name} ({ticker}) filed Form {form} on {fdate_str}",
                    source="SEC EDGAR (Official)",
                    published_at=fdt.strftime("%Y-%m-%dT00:00:00Z"),
                    url=url,
                    snippet=f"Official SEC filing: {meaning}{extra}. Verified primary disclosure directly from SEC EDGAR.",
                    provider="sec_edgar",
                )
            )
            if len(major_items) >= max_items - 1:
                # Reserve 1 slot for aggregated Form 4 insider summary
                pass

    results = major_items[: max(1, max_items - 1)]

    # Aggregate Form 4 insider trading filings into one crisp, grounded signal
    if form4_records:
        latest_date, latest_url = form4_records[0]
        count = len(form4_records)
        try:
            latest_dt = datetime.strptime(latest_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            pub_iso = latest_dt.strftime("%Y-%m-%dT00:00:00Z")
        except ValueError:
            pub_iso = latest_date
        results.append(
            NewsItem(
                title=f"[SEC Form 4] {company_name} ({ticker}): {count} insider trading filing(s) in last {days}d (latest {latest_date})",
                source="SEC EDGAR (Form 4 Insider)",
                published_at=pub_iso,
                url=latest_url,
                snippet=(
                    f"Official SEC Form 4 insider transaction activity: {count} filing(s) recorded within the last {days} days. "
                    "Inspect the linked SEC filing to distinguish routine pre-scheduled 10b5-1 sales from open-market insider buys/sells."
                ),
                provider="sec_edgar",
            )
        )

    return results[:max_items]


class SecEdgarProvider:
    """Zero-key official SEC EDGAR filings & Form 4 insider trading provider for US equities."""

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    def fetch(self, ticker: str, days: int = 90, max_items: int = 6) -> list[NewsItem]:
        norm = ticker.strip().upper()
        if not _is_us_sec_eligible_ticker(norm):
            return []

        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                cik_map = _load_ticker_cik_map(client)
                hit = cik_map.get(norm)
                if not hit:
                    return []
                cik_padded, company_name = hit
                url = SEC_SUBMISSIONS_URL.format(cik=cik_padded)
                resp = client.get(url, headers={"User-Agent": SEC_USER_AGENT})
                resp.raise_for_status()
                submissions = resp.json()
                return parse_sec_submissions(
                    ticker=norm,
                    cik_padded=cik_padded,
                    company_name=company_name,
                    submissions=submissions,
                    days=days,
                    max_items=max_items,
                )
        except Exception as exc:  # pragma: no cover - network defensive
            logger.warning("SEC EDGAR lookup failed for %s: %s", norm, exc)
            return []
