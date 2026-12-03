"""Token-aware document chunker preserving page numbers and token overlap."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ingestion.extractors import ExtractedPage

WORD_TOKEN_PATTERN = re.compile(r"\S+")


@dataclass(slots=True)
class TextChunk:
    """Chunk produced from extracted document pages."""

    chunk_index: int
    content: str
    page_no: int
    page_end: int
    token_count: int


def count_tokens(text: str) -> int:
    """Count whitespace-delimited tokens (multilingual-safe approximation)."""
    return len(WORD_TOKEN_PATTERN.findall(text))


def chunk_pages(
    pages: list[ExtractedPage],
    *,
    target_tokens: int = 400,
    min_tokens: int = 300,
    max_tokens: int = 500,
    overlap_tokens: int = 50,
) -> list[TextChunk]:
    """Split extracted pages into overlapping chunks of 300-500 tokens preserving page numbers.

    Short documents (< min_tokens total) are emitted as a single chunk so no source is dropped.
    """
    if target_tokens < min_tokens or target_tokens > max_tokens:
        target_tokens = min(max_tokens, max(min_tokens, target_tokens))
    if overlap_tokens >= target_tokens:
        raise ValueError("overlap_tokens must be smaller than target_tokens")

    token_stream: list[tuple[str, int]] = []
    for page in pages:
        for tok in WORD_TOKEN_PATTERN.findall(page.text):
            token_stream.append((tok, page.page_no))

    if not token_stream:
        return []

    total = len(token_stream)
    if total <= max_tokens:
        return [
            TextChunk(
                chunk_index=0,
                content=" ".join(tok for tok, _ in token_stream),
                page_no=token_stream[0][1],
                page_end=token_stream[-1][1],
                token_count=total,
            )
        ]

    chunks: list[TextChunk] = []
    start = 0
    chunk_idx = 0
    step = target_tokens - overlap_tokens

    while start < total:
        end = min(total, start + target_tokens)
        remaining = total - end
        # If the tail fragment would be smaller than min_tokens and fits within max_tokens, merge it
        if 0 < remaining < min_tokens and (end - start + remaining) <= max_tokens:
            end = total

        window = token_stream[start:end]
        chunks.append(
            TextChunk(
                chunk_index=chunk_idx,
                content=" ".join(tok for tok, _ in window),
                page_no=window[0][1],
                page_end=window[-1][1],
                token_count=len(window),
            )
        )
        if end >= total:
            break
        start += step
        chunk_idx += 1

    return chunks
