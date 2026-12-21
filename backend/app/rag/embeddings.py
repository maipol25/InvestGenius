from __future__ import annotations

import hashlib
import math
import re
from typing import Sequence

EMBEDDING_DIM = 384

_TOKEN_RE = re.compile(
    r"[A-Za-z0-9]+(?:[.\-/_][A-Za-z0-9]+)*|[\u4e00-\u9fff]+",
    flags=re.UNICODE,
)


def tokenize_bilingual(text: str) -> list[str]:
    """Tokenize English financial terms (e.g. Non-IFRS, 0700.HK, 10-K, P/E) and CJK bigrams."""
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text or ""):
        if re.match(r"^[\u4e00-\u9fff]+$", raw):
            # Emit both unigrams and bigrams for accurate Chinese financial term matching
            for ch in raw:
                tokens.append(ch)
            for i in range(len(raw) - 1):
                tokens.append(raw[i : i + 2])
        else:
            low = raw.lower()
            tokens.append(low)
            # Also split hyphen/dot/slash compounds so "non-ifrs" matches both "non-ifrs" and "ifrs"
            parts = re.split(r"[.\-/_]", low)
            if len(parts) > 1:
                tokens.extend(p for p in parts if len(p) >= 2)
    return tokens


def _hash_feature(feature: str, dim: int = EMBEDDING_DIM) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(digest, "little")
    idx = val % dim
    sign = 1.0 if ((val >> 32) & 1) == 0 else -1.0
    return idx, sign


def embed_text(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Zero-cost, low-memory 384-dim unit-normalized bilingual semantic+subword embedding.

    Combines word/CJK-bigram features with character 3-grams so morphologically similar
    English and Chinese financial terms map close in cosine space without PyTorch RAM overhead.
    """
    vec = [0.0] * dim
    tokens = tokenize_bilingual(text)
    if not tokens:
        return vec

    for tok in tokens:
        idx, sign = _hash_feature(f"w:{tok}", dim)
        vec[idx] += sign * 1.5
        if len(tok) >= 4 and tok.isascii():
            padded = f"<{tok}>"
            for i in range(len(padded) - 2):
                g_idx, g_sign = _hash_feature(f"c:{padded[i:i+3]}", dim)
                vec[g_idx] += g_sign * 0.45

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        inv = 1.0 / norm
        vec = [round(v * inv, 6) for v in vec]
    return vec


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def vector_to_pg_literal(vec: Sequence[float]) -> str:
    """Serialize float vector into PostgreSQL pgvector literal format '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{float(v):.6f}" for v in vec) + "]"
