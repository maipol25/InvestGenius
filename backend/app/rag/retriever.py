from __future__ import annotations

import logging
import math
import re
import uuid
from collections import Counter
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select, text

from app.db.database import get_session_factory
from app.db.models import ResearchChunkRecord, ResearchDocumentRecord
from app.observability import get_observability
from app.rag.chunker import chunk_pages, extract_pages_from_bytes
from app.rag.embeddings import (
    cosine_similarity,
    embed_text,
    tokenize_bilingual,
    vector_to_pg_literal,
)

logger = logging.getLogger(__name__)

_NUMERIC_QUERY_RE = re.compile(
    r"(%|margin|revenue|profit|ebitda|eps|pe|roe|fcf|cash|debt|capex|non-ifrs|毛利|营收|收入|利润|现金流|股息|负债|增长)",
    flags=re.IGNORECASE,
)
_NUMBER_IN_TEXT_RE = re.compile(r"\b\d+(?:\.\d+)?%?")


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    ticker: str
    filename: str
    page_start: int
    page_end: int
    content: str
    bm25_score: float = 0.0
    vector_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0

    @property
    def citation_label(self) -> str:
        pages = (
            f"p.{self.page_start}"
            if self.page_start == self.page_end
            else f"p.{self.page_start}-{self.page_end}"
        )
        return f"{self.filename} {pages}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "ticker": self.ticker,
            "filename": self.filename,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "citation": self.citation_label,
            "content": self.content,
            "bm25_score": round(self.bm25_score, 4),
            "vector_score": round(self.vector_score, 4),
            "rrf_score": round(self.rrf_score, 6),
            "rerank_score": round(self.rerank_score, 4),
        }


async def ingest_research_document(
    *,
    ticker: str,
    filename: str,
    raw_bytes: bytes,
    doc_type: str = "annual_report",
) -> dict[str, Any]:
    """Parse PDF/MD/TXT, chunk with page numbers, embed, and store in DB (+ pgvector on Postgres)."""
    norm_ticker = ticker.strip().upper()
    if not norm_ticker:
        raise ValueError("Ticker is required for research document ingestion.")

    pages = extract_pages_from_bytes(filename, raw_bytes)
    if not pages:
        raise ValueError("Could not extract any readable text from the uploaded document.")

    chunks = chunk_pages(pages)
    if not chunks:
        raise ValueError("Document produced zero chunks after cleaning.")

    doc_id = str(uuid.uuid4())
    total_chars = sum(len(c.content) for c in chunks)

    factory = get_session_factory()
    async with factory() as session:
        doc_rec = ResearchDocumentRecord(
            id=doc_id,
            ticker=norm_ticker,
            filename=filename,
            doc_type=doc_type or "annual_report",
            page_count=max(p.page_number for p in pages),
            chunk_count=len(chunks),
            char_count=total_chars,
        )
        session.add(doc_rec)

        chunk_vectors: list[tuple[str, list[float]]] = []
        for ch in chunks:
            ch_id = str(uuid.uuid4())
            vec = embed_text(ch.content)
            chunk_vectors.append((ch_id, vec))
            session.add(
                ResearchChunkRecord(
                    id=ch_id,
                    document_id=doc_id,
                    ticker=norm_ticker,
                    chunk_index=ch.chunk_index,
                    page_start=ch.page_start,
                    page_end=ch.page_end,
                    content=ch.content,
                    embedding_json=vec,
                )
            )
        await session.flush()

        # Populate native pgvector column when running on PostgreSQL
        dialect_name = session.bind.dialect.name if session.bind is not None else ""
        if dialect_name == "postgresql":
            for ch_id, vec in chunk_vectors:
                await session.execute(
                    text(
                        "UPDATE research_chunks SET embedding = CAST(:vec AS vector) WHERE id = :cid"
                    ),
                    {"vec": vector_to_pg_literal(vec), "cid": ch_id},
                )

        await session.commit()

    return {
        "id": doc_id,
        "ticker": norm_ticker,
        "filename": filename,
        "doc_type": doc_type or "annual_report",
        "page_count": max(p.page_number for p in pages),
        "chunk_count": len(chunks),
        "char_count": total_chars,
    }


async def list_research_documents(ticker: str | None = None) -> list[dict[str, Any]]:
    factory = get_session_factory()
    async with factory() as session:
        stmt = select(ResearchDocumentRecord).order_by(ResearchDocumentRecord.created_at.desc())
        if ticker and ticker.strip():
            stmt = stmt.where(ResearchDocumentRecord.ticker == ticker.strip().upper())
        rows = (await session.execute(stmt)).scalars().all()

    return [
        {
            "id": r.id,
            "ticker": r.ticker,
            "filename": r.filename,
            "doc_type": r.doc_type,
            "page_count": r.page_count,
            "chunk_count": r.chunk_count,
            "char_count": r.char_count,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


async def delete_research_document(doc_id: str) -> bool:
    factory = get_session_factory()
    async with factory() as session:
        rec = await session.get(ResearchDocumentRecord, doc_id)
        if rec is None:
            return False
        await session.execute(
            delete(ResearchChunkRecord).where(ResearchChunkRecord.document_id == doc_id)
        )
        await session.delete(rec)
        await session.commit()
    return True


def _compute_bm25_scores(
    query_tokens: list[str],
    docs_tokens: list[list[str]],
    k1: float = 1.5,
    b: float = 0.75,
) -> list[float]:
    n_docs = len(docs_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs

    avgdl = sum(len(d) for d in docs_tokens) / max(1, n_docs)
    df: Counter[str] = Counter()
    for d in docs_tokens:
        for tok in set(d):
            df[tok] += 1

    q_unique = list(dict.fromkeys(query_tokens))
    scores: list[float] = []
    for d in docs_tokens:
        tf = Counter(d)
        dl = len(d)
        score = 0.0
        for q in q_unique:
            f = tf.get(q, 0)
            if f == 0:
                continue
            idf = math.log(1.0 + (n_docs - df[q] + 0.5) / (df[q] + 0.5))
            denom = f + k1 * (1.0 - b + b * (dl / max(1.0, avgdl)))
            score += idf * (f * (k1 + 1.0) / max(1e-9, denom))
        scores.append(score)
    return scores


def _rerank_candidates(query: str, candidates: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Lightweight deterministic financial-aware reranker (zero PyTorch RAM overhead).

    Combines RRF rank fusion with exact financial term coverage and numeric-evidence boost.
    """
    q_low = (query or "").lower()
    q_tokens = [t for t in dict.fromkeys(tokenize_bilingual(query)) if len(t) >= 2]
    wants_numbers = bool(_NUMERIC_QUERY_RE.search(query or ""))

    for item in candidates:
        c_low = item.content.lower()
        exact_hits = sum(1 for tok in q_tokens if tok in c_low)
        coverage = exact_hits / max(1, len(q_tokens))
        phrase_bonus = 0.25 if (len(q_low) >= 4 and q_low in c_low) else 0.0
        numeric_bonus = (
            0.12 if (wants_numbers and len(_NUMBER_IN_TEXT_RE.findall(item.content)) >= 2) else 0.0
        )
        # Blend normalized RRF with lexical/financial precision signals
        item.rerank_score = (item.rrf_score * 30.0) + (coverage * 0.55) + phrase_bonus + numeric_bonus

    candidates.sort(key=lambda c: c.rerank_score, reverse=True)
    return candidates


async def hybrid_search(
    *,
    query: str,
    ticker: str | None = None,
    top_k: int = 5,
    rrf_k: int = 60,
) -> list[RetrievedChunk]:
    """Hybrid RAG retrieval: BM25 lexical + pgvector/cosine dense retrieval + RRF + Reranker."""
    clean_query = (query or "").strip()
    if not clean_query:
        return []

    norm_ticker = ticker.strip().upper() if ticker and ticker.strip() else None
    obs = get_observability()

    with obs.observe(
        name="rag.hybrid_search",
        as_type="retriever",
        input={"query": clean_query[:400], "ticker": norm_ticker, "top_k": top_k},
        metadata={"ticker": norm_ticker, "top_k": top_k},
    ) as span:
        q_vec = embed_text(clean_query)
        q_tokens = tokenize_bilingual(clean_query)

        factory = get_session_factory()
        async with factory() as session:
            dialect_name = session.bind.dialect.name if session.bind is not None else "sqlite"

            # Fast native PostgreSQL path (pgvector <=> + tsvector GIN) when available
            if dialect_name == "postgresql":
                try:
                    results = await _hybrid_search_postgres(
                        session=session,
                        query=clean_query,
                        q_vec=q_vec,
                        ticker=norm_ticker,
                        top_k=top_k,
                        rrf_k=rrf_k,
                    )
                    span.update(
                        output={"engine": "postgresql_pgvector_tsvector", "hits": len(results)},
                        metadata={"citations": [r.citation_label for r in results]},
                    )
                    return results
                except Exception as exc:
                    logger.warning("Native pgvector hybrid query fallback to portable path: %s", exc)

            # Portable SQLite/PostgreSQL path (BM25 + 384d cosine + RRF + Reranker)
            stmt = (
                select(ResearchChunkRecord, ResearchDocumentRecord.filename)
                .join(ResearchDocumentRecord, ResearchChunkRecord.document_id == ResearchDocumentRecord.id)
            )
            if norm_ticker:
                stmt = stmt.where(ResearchChunkRecord.ticker == norm_ticker)
            rows = (await session.execute(stmt)).all()

        if not rows:
            span.update(output={"engine": dialect_name, "hits": 0})
            return []

        docs_tokens = [tokenize_bilingual(r[0].content) for r in rows]
        bm25_scores = _compute_bm25_scores(q_tokens, docs_tokens)
        vec_scores = [cosine_similarity(q_vec, r[0].embedding_json or []) for r in rows]

        # Rank both channels descending (1-based ranks) for Reciprocal Rank Fusion
        bm25_order = sorted(range(len(rows)), key=lambda i: bm25_scores[i], reverse=True)
        vec_order = sorted(range(len(rows)), key=lambda i: vec_scores[i], reverse=True)
        bm25_rank = {idx: rank for rank, idx in enumerate(bm25_order, start=1)}
        vec_rank = {idx: rank for rank, idx in enumerate(vec_order, start=1)}

        candidates: list[RetrievedChunk] = []
        for i, (chunk_rec, filename) in enumerate(rows):
            b_score = bm25_scores[i]
            v_score = vec_scores[i]
            if b_score <= 0.0 and v_score <= 0.05:
                continue
            rrf = (1.0 / (rrf_k + bm25_rank[i]) if b_score > 0.0 else 0.0) + (
                1.0 / (rrf_k + vec_rank[i]) if v_score > 0.05 else 0.0
            )
            candidates.append(
                RetrievedChunk(
                    chunk_id=chunk_rec.id,
                    document_id=chunk_rec.document_id,
                    ticker=chunk_rec.ticker,
                    filename=filename,
                    page_start=chunk_rec.page_start,
                    page_end=chunk_rec.page_end,
                    content=chunk_rec.content,
                    bm25_score=b_score,
                    vector_score=v_score,
                    rrf_score=rrf,
                )
            )

        reranked = _rerank_candidates(clean_query, candidates)[: max(1, top_k)]
        span.update(
            output={"engine": f"{dialect_name}_bm25_cosine_rrf", "hits": len(reranked)},
            metadata={"citations": [r.citation_label for r in reranked]},
        )
        return reranked


async def _hybrid_search_postgres(
    *,
    session: Any,
    query: str,
    q_vec: list[float],
    ticker: str | None,
    top_k: int,
    rrf_k: int,
) -> list[RetrievedChunk]:
    fetch_k = max(top_k * 4, 20)
    where_clause = "WHERE rc.ticker = :ticker" if ticker else ""
    params: dict[str, Any] = {
        "qvec": vector_to_pg_literal(q_vec),
        "qtext": query,
        "fetch_k": fetch_k,
    }
    if ticker:
        params["ticker"] = ticker

    vec_sql = text(
        f"""
        SELECT rc.id, rc.document_id, rc.ticker, rd.filename, rc.page_start, rc.page_end, rc.content,
               (1.0 - (rc.embedding <=> CAST(:qvec AS vector))) AS vec_score
        FROM research_chunks rc
        JOIN research_documents rd ON rd.id = rc.document_id
        {where_clause}
        ORDER BY rc.embedding <=> CAST(:qvec AS vector)
        LIMIT :fetch_k
        """
    )
    fts_sql = text(
        f"""
        SELECT rc.id, rc.document_id, rc.ticker, rd.filename, rc.page_start, rc.page_end, rc.content,
               ts_rank_cd(rc.search_tsv, plainto_tsquery('simple', :qtext)) AS bm25_score
        FROM research_chunks rc
        JOIN research_documents rd ON rd.id = rc.document_id
        {where_clause}
        {"AND" if where_clause else "WHERE"} rc.search_tsv @@ plainto_tsquery('simple', :qtext)
        ORDER BY bm25_score DESC
        LIMIT :fetch_k
        """
    )

    vec_rows = (await session.execute(vec_sql, params)).mappings().all()
    fts_rows = (await session.execute(fts_sql, params)).mappings().all()

    by_id: dict[str, RetrievedChunk] = {}
    for rank, row in enumerate(vec_rows, start=1):
        cid = str(row["id"])
        item = by_id.setdefault(
            cid,
            RetrievedChunk(
                chunk_id=cid,
                document_id=str(row["document_id"]),
                ticker=str(row["ticker"]),
                filename=str(row["filename"]),
                page_start=int(row["page_start"]),
                page_end=int(row["page_end"]),
                content=str(row["content"]),
            ),
        )
        item.vector_score = float(row["vec_score"] or 0.0)
        item.rrf_score += 1.0 / (rrf_k + rank)

    for rank, row in enumerate(fts_rows, start=1):
        cid = str(row["id"])
        item = by_id.setdefault(
            cid,
            RetrievedChunk(
                chunk_id=cid,
                document_id=str(row["document_id"]),
                ticker=str(row["ticker"]),
                filename=str(row["filename"]),
                page_start=int(row["page_start"]),
                page_end=int(row["page_end"]),
                content=str(row["content"]),
            ),
        )
        item.bm25_score = float(row["bm25_score"] or 0.0)
        item.rrf_score += 1.0 / (rrf_k + rank)

    return _rerank_candidates(query, list(by_id.values()))[: max(1, top_k)]


def format_rag_context(chunks: list[RetrievedChunk], max_chars: int = 5500) -> str:
    """Format retrieved filing chunks into a grounded prompt block with explicit page citations."""
    if not chunks:
        return ""
    blocks: list[str] = []
    used = 0
    for idx, ch in enumerate(chunks, start=1):
        header = f"[{idx}] Source: {ch.citation_label} (Ticker: {ch.ticker}, RRF={ch.rrf_score:.4f})"
        body = ch.content.strip()
        piece = f"{header}\n{body}"
        if used + len(piece) > max_chars and blocks:
            break
        blocks.append(piece[: max_chars - used])
        used += len(piece)
    return "\n\n---\n\n".join(blocks)
