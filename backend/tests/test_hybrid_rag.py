from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.db.database import dispose_db, init_db
from app.main import create_app
from app.rag.chunker import PageText, chunk_pages
from app.rag.embeddings import tokenize_bilingual
from app.rag.retriever import (
    delete_research_document,
    hybrid_search,
    ingest_research_document,
    list_research_documents,
)


def test_bilingual_financial_tokenizer() -> None:
    tokens = tokenize_bilingual("0700.HK 2025 Non-IFRS 净利润率达到 34.5%，毛利率提升")
    assert "0700.hk" in tokens
    assert "non-ifrs" in tokens
    assert "ifrs" in tokens
    assert "毛利" in tokens
    assert "净利" in tokens


def test_page_aware_chunking_preserves_page_spans() -> None:
    pages = [
        PageText(page_number=1, text="Page 1 Revenue overview. " * 40),
        PageText(page_number=2, text="Page 2 Non-IFRS operating margin was 38.2%. " * 40),
        PageText(page_number=3, text="Page 3 Capital expenditure and AI cloud guidance. " * 40),
    ]
    chunks = chunk_pages(pages, chunk_size=700, chunk_overlap=100)
    assert len(chunks) >= 3
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 3


@pytest.mark.asyncio
async def test_hybrid_rag_ingest_search_and_delete(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'rag_test.db').as_posix()}"
    await init_db(db_url)
    try:
        filing_md = (
            "Tencent Holdings (0700.HK) FY2025 Annual Report.\n"
            "Non-IFRS profit attributable to equity holders increased 22% YoY to RMB 222.7 billion. "
            "Gross margin expanded to 53.1% driven by Video Accounts advertising and AI-enhanced ad targeting.\n\n"
            "Capital Expenditure & Cloud Outlook:\n"
            "Management guided FY2026 capex at low-teens percentage of revenue to expand Hunyuan foundation model "
            "and GPU inference clusters while maintaining strong free cash flow of RMB 155 billion."
        ).encode("utf-8")

        doc = await ingest_research_document(
            ticker="0700.HK",
            filename="Tencent_FY2025_Annual_Report.md",
            raw_bytes=filing_md,
            doc_type="annual_report",
        )
        assert doc["ticker"] == "0700.HK"
        assert doc["chunk_count"] >= 1

        # Exact financial acronym + numeric query
        hits = await hybrid_search(query="Non-IFRS profit gross margin 53.1%", ticker="0700.HK", top_k=3)
        assert len(hits) >= 1
        assert "Non-IFRS" in hits[0].content
        assert hits[0].citation_label.startswith("Tencent_FY2025_Annual_Report.md p.")
        assert hits[0].bm25_score > 0
        assert hits[0].vector_score > 0
        assert hits[0].rrf_score > 0

        docs = await list_research_documents(ticker="0700.HK")
        assert len(docs) == 1

        deleted = await delete_research_document(doc["id"])
        assert deleted is True
        assert await list_research_documents(ticker="0700.HK") == []
    finally:
        await dispose_db()


@pytest.mark.asyncio
async def test_rag_api_endpoints_roundtrip(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'rag_api.db').as_posix()}"
    await init_db(db_url)
    app = create_app()
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            sample_text = (
                "AAPL FY2025 10-K Services segment gross margin reached 74.2% with $96.2B revenue. "
                "Installed base of active devices surpassed 2.35 billion worldwide."
            ).encode("utf-8")

            up = await client.post(
                "/api/rag/documents",
                data={"ticker": "AAPL", "doc_type": "annual_report"},
                files={"file": ("AAPL_FY2025_10K.txt", sample_text, "text/plain")},
            )
            assert up.status_code == 200
            doc_id = up.json()["document"]["id"]

            listed = await client.get("/api/rag/documents", params={"ticker": "AAPL"})
            assert listed.status_code == 200
            assert listed.json()["total"] == 1

            searched = await client.post(
                "/api/rag/search",
                json={"query": "Services gross margin 74.2%", "ticker": "AAPL", "top_k": 3},
            )
            assert searched.status_code == 200
            hits = searched.json()["hits"]
            assert len(hits) == 1
            assert "74.2%" in hits[0]["content"]

            removed = await client.delete(f"/api/rag/documents/{doc_id}")
            assert removed.status_code == 200
            assert removed.json()["ok"] is True
    finally:
        await dispose_db()
