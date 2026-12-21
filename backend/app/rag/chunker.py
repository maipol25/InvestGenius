from __future__ import annotations

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader


@dataclass
class PageText:
    page_number: int
    text: str


@dataclass
class PageChunk:
    chunk_index: int
    page_start: int
    page_end: int
    content: str


def _clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pages_from_bytes(filename: str, raw_bytes: bytes) -> list[PageText]:
    """Extract 1-based page text from PDF, Markdown, TXT, or CSV bytes."""
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages: list[PageText] = []
        for idx, page in enumerate(reader.pages, start=1):
            extracted = _clean_text(page.extract_text() or "")
            if extracted:
                pages.append(PageText(page_number=idx, text=extracted))
        return pages

    # Plain text / Markdown / CSV
    decoded = _clean_text(raw_bytes.decode("utf-8", errors="ignore"))
    if not decoded:
        return []
    return [PageText(page_number=1, text=decoded)]


def chunk_pages(
    pages: list[PageText],
    *,
    chunk_size: int = 1600,
    chunk_overlap: int = 220,
    min_chunk_chars: int = 40,
) -> list[PageChunk]:
    """Page-aware overlapping chunker that tracks exact [page_start, page_end] spans."""
    if not pages:
        return []

    # Build a single stream with character-to-page mapping
    segments: list[tuple[int, int, int]] = []  # (char_start, char_end, page_number)
    parts: list[str] = []
    cursor = 0
    for p in pages:
        block = p.text
        if not block:
            continue
        if parts:
            parts.append("\n\n")
            cursor += 2
        start = cursor
        parts.append(block)
        cursor += len(block)
        segments.append((start, cursor, p.page_number))

    full_text = "".join(parts)
    if not full_text.strip():
        return []

    def _pages_for_span(span_start: int, span_end: int) -> tuple[int, int]:
        matched = [
            pg for (s, e, pg) in segments if e > span_start and s < span_end
        ]
        if not matched:
            return segments[0][2], segments[0][2]
        return min(matched), max(matched)

    chunks: list[PageChunk] = []
    pos = 0
    total_len = len(full_text)
    idx = 0

    while pos < total_len:
        end = min(total_len, pos + chunk_size)
        if end < total_len:
            # Try to break cleanly on paragraph or sentence boundary
            window = full_text[pos:end]
            for sep in ("\n\n", "\n", "。", ". "):
                cut = window.rfind(sep)
                if cut > int(chunk_size * 0.55):
                    end = pos + cut + len(sep)
                    break

        piece = full_text[pos:end].strip()
        if len(piece) >= min_chunk_chars or not chunks:
            p_start, p_end = _pages_for_span(pos, end)
            chunks.append(
                PageChunk(
                    chunk_index=idx,
                    page_start=p_start,
                    page_end=p_end,
                    content=piece,
                )
            )
            idx += 1

        if end >= total_len:
            break
        next_pos = max(pos + 1, end - chunk_overlap)
        pos = next_pos

    return chunks
