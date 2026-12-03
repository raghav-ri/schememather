"""Hybrid retrieval engine combining vector search and BM25 with Reciprocal Rank Fusion (RRF)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from rank_bm25 import BM25Okapi

from ml.embeddings import EmbeddingProvider
from ml.vector_store import VectorMatch, VectorStore

TOKEN_REGEX = re.compile(r"[\w\u0900-\u097F\u0A00-\u0A7F]+", re.UNICODE)


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenize English, Hindi, and Punjabi text for BM25 lexical matching."""
    return TOKEN_REGEX.findall(text.lower())


@dataclass(slots=True)
class ChunkCandidate:
    """Chunk candidate with metadata for BM25 and hybrid scoring."""

    chunk_id: str
    scheme_id: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SchemeRetrievalHit:
    """Aggregated scheme-level semantic retrieval score and top supporting chunks."""

    scheme_id: str
    semantic_score: float
    vector_score: float
    bm25_score: float
    top_chunks: list[VectorMatch] = field(default_factory=list)


def _passes_filters(metadata: dict[str, Any], filters: dict[str, Any] | None) -> bool:
    if not filters:
        return True
    if filters.get("status") is not None and metadata.get("status") != filters["status"]:
        return False
    if filters.get("level") is not None and metadata.get("level") != filters["level"]:
        return False
    if filters.get("state") is not None:
        m_state = metadata.get("state")
        if m_state is not None and m_state != filters["state"]:
            return False
    return True


def bm25_search_chunks(
    query: str,
    corpus: list[ChunkCandidate],
    *,
    top_k: int = 20,
    filters: dict[str, Any] | None = None,
) -> list[tuple[ChunkCandidate, float]]:
    """Run BM25 lexical search over metadata-filtered chunk candidates."""
    filtered = [c for c in corpus if _passes_filters(c.metadata, filters)]
    if not filtered:
        return []

    query_tokens = tokenize_for_bm25(query)
    if not query_tokens:
        return []

    tokenized_docs = [tokenize_for_bm25(c.content) for c in filtered]
    bm25 = BM25Okapi(tokenized_docs)
    raw_scores = bm25.get_scores(query_tokens)
    max_score = max(float(s) for s in raw_scores) if len(raw_scores) > 0 else 0.0

    scored: list[tuple[ChunkCandidate, float]] = []
    if max_score > 0.0:
        for cand, score in zip(filtered, raw_scores, strict=False):
            s_val = float(score)
            if s_val > 0.0:
                scored.append((cand, s_val / max_score))
    else:
        # On tiny corpora (N <= 2), standard BM25 IDF can be 0.0 when df == N/2.
        q_terms = set(query_tokens)
        for cand, doc_tokens in zip(filtered, tokenized_docs, strict=False):
            overlap = len(q_terms & set(doc_tokens))
            if overlap > 0:
                scored.append((cand, overlap / len(q_terms)))

    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]


def reciprocal_rank_fusion(
    vector_matches: list[VectorMatch],
    bm25_matches: list[tuple[ChunkCandidate, float]],
    *,
    rrf_k: int = 60,
    enable_bm25: bool = True,
) -> list[tuple[VectorMatch, float, float]]:
    """Fuse vector and BM25 chunk rankings via Reciprocal Rank Fusion.

    Returns list of (VectorMatch, normalized_rrf_score, bm25_norm_score).
    """
    chunk_map: dict[str, VectorMatch] = {}
    vec_scores: dict[str, float] = {}
    bm25_scores: dict[str, float] = {}
    rrf_scores: dict[str, float] = defaultdict(float)

    for rank, match in enumerate(vector_matches, start=1):
        chunk_map[match.chunk_id] = match
        vec_scores[match.chunk_id] = match.score
        rrf_scores[match.chunk_id] += 1.0 / (rrf_k + rank)

    if enable_bm25:
        for rank, (cand, b_score) in enumerate(bm25_matches, start=1):
            bm25_scores[cand.chunk_id] = b_score
            if cand.chunk_id not in chunk_map:
                chunk_map[cand.chunk_id] = VectorMatch(
                    chunk_id=cand.chunk_id,
                    scheme_id=cand.scheme_id,
                    content=cand.content,
                    score=0.0,
                    metadata=cand.metadata,
                )
            rrf_scores[cand.chunk_id] += 1.0 / (rrf_k + rank)

    if not rrf_scores:
        return []

    # Normalize RRF scores against theoretical max (2/(rrf_k+1) if hybrid, else 1/(rrf_k+1))
    max_possible = (2.0 if enable_bm25 and bm25_matches else 1.0) / (rrf_k + 1)
    fused: list[tuple[VectorMatch, float, float]] = []
    for cid, rrf_val in rrf_scores.items():
        base_match = chunk_map[cid]
        norm_rrf = min(1.0, rrf_val / max_possible) if max_possible > 0 else 0.0
        # Blend normalized RRF rank with raw vector similarity so absolute similarity signal stays meaningful
        v_score = vec_scores.get(cid, 0.0)
        b_score = bm25_scores.get(cid, 0.0)
        combined = 0.5 * norm_rrf + 0.5 * max(v_score, b_score * 0.85)
        enriched = VectorMatch(
            chunk_id=base_match.chunk_id,
            scheme_id=base_match.scheme_id,
            content=base_match.content,
            score=round(min(1.0, combined), 6),
            metadata=base_match.metadata,
        )
        fused.append((enriched, v_score, b_score))

    fused.sort(key=lambda item: item[0].score, reverse=True)
    return fused


def aggregate_chunk_scores_to_schemes(
    fused_chunks: list[tuple[VectorMatch, float, float]],
    *,
    max_chunks_per_scheme: int = 3,
) -> dict[str, SchemeRetrievalHit]:
    """Aggregate chunk-level retrieval hits into scheme-level scores in [0, 1]."""
    grouped: dict[str, list[tuple[VectorMatch, float, float]]] = defaultdict(list)
    for item in fused_chunks:
        grouped[item[0].scheme_id].append(item)

    results: dict[str, SchemeRetrievalHit] = {}
    for scheme_id, items in grouped.items():
        items.sort(key=lambda x: x[0].score, reverse=True)
        top_items = items[:max_chunks_per_scheme]
        top_scores = [x[0].score for x in top_items]
        # Primary max chunk score + small supporting chunk bonus (capped at 1.0)
        base = top_scores[0]
        bonus = 0.1 * (sum(top_scores[1:]) / max(1, len(top_scores) - 1)) if len(top_scores) > 1 else 0.0
        agg_score = round(min(1.0, 0.9 * base + bonus), 6)

        results[scheme_id] = SchemeRetrievalHit(
            scheme_id=scheme_id,
            semantic_score=agg_score,
            vector_score=round(max(x[1] for x in top_items), 6),
            bm25_score=round(max(x[2] for x in top_items), 6),
            top_chunks=[x[0] for x in top_items],
        )

    return results


def hybrid_retrieve_schemes(
    query_text: str,
    *,
    embedder: EmbeddingProvider | None,
    vector_store: VectorStore | None,
    bm25_corpus: list[ChunkCandidate],
    top_k_chunks: int = 30,
    filters: dict[str, Any] | None = None,
    enable_bm25: bool = True,
) -> tuple[dict[str, SchemeRetrievalHit], bool]:
    """Retrieve and aggregate scheme hits using vector search + optional BM25 RRF.

    Returns (scheme_hits_by_id, degraded_mode_flag).
    """
    vector_matches: list[VectorMatch] = []
    degraded = False

    if embedder is not None and vector_store is not None:
        try:
            q_vec = embedder.embed_query(query_text)
            vector_matches = vector_store.search(q_vec, top_k=top_k_chunks, filters=filters)
        except Exception:
            degraded = True
    else:
        degraded = True

    bm25_matches: list[tuple[ChunkCandidate, float]] = []
    if enable_bm25 and bm25_corpus:
        bm25_matches = bm25_search_chunks(
            query_text,
            bm25_corpus,
            top_k=top_k_chunks,
            filters=filters,
        )

    fused = reciprocal_rank_fusion(
        vector_matches,
        bm25_matches,
        enable_bm25=enable_bm25,
    )
    return aggregate_chunk_scores_to_schemes(fused), degraded
