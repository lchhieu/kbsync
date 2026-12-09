"""Chunk accounting for OpenAI's static chunking strategy.

OpenAI does not report chunk counts per file, so we compute them locally
with the same window/overlap the vector store is told to use.
"""

from __future__ import annotations

import math
from functools import lru_cache

import tiktoken


@lru_cache(maxsize=1)
def _encoder():
    return tiktoken.get_encoding("o200k_base")


def count_tokens(text: str) -> int:
    return len(_encoder().encode(text))


def chunks_for_tokens(n_tokens: int, max_tokens: int, overlap: int) -> int:
    """Windows of `max_tokens`, each starting `max_tokens - overlap` after the last."""
    if n_tokens <= 0:
        return 0
    if n_tokens <= max_tokens:
        return 1
    stride = max_tokens - overlap
    return 1 + math.ceil((n_tokens - max_tokens) / stride)


def estimate_chunks(text: str, max_tokens: int, overlap: int) -> int:
    return chunks_for_tokens(count_tokens(text), max_tokens, overlap)


def static_strategy(max_tokens: int, overlap: int) -> dict:
    if not 100 <= max_tokens <= 4096:
        raise ValueError("CHUNK_MAX_TOKENS must be between 100 and 4096")
    if not 0 <= overlap <= max_tokens // 2:
        raise ValueError("CHUNK_OVERLAP_TOKENS must be between 0 and half of CHUNK_MAX_TOKENS")
    return {"type": "static", "static": {"max_chunk_size_tokens": max_tokens, "chunk_overlap_tokens": overlap}}
