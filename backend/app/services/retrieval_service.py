"""Service integrating multilingual embeddings, vector stores, BM25 RRF, and caching."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Scheme, SchemeChunk, SchemeStatus
from app.services.cache_service import CacheService, get_cache_service
from ml.embeddings import EmbeddingProvider, build_embedder
from ml.retrieval import ChunkCandidate, SchemeRetrievalHit, hybrid_retrieve_schemes
from ml.vector_store import build_vector_store


@lru_cache
def get_default_embedder() -> tuple[EmbeddingProvider, bool]:
    """Return cached process-wide embedding provider and fallback flag."""
    settings = get_settings()
    # Prefer fast hashing fallback in test environments; SentenceTransformer in prod if installed
    prefer_st = settings.app_env == "production"
    return build_embedder(
        model_name=settings.embedding_model,
        dim=settings.embedding_dimension,
        prefer_sentence_transformer=prefer_st,
    )


def build_bm25_corpus(
    db: Session,
    *,
    state: str | None = None,
    level: str | None = None,
    status_filter: str = SchemeStatus.ACTIVE.value,
) -> list[ChunkCandidate]:
    """Load metadata-filtered chunk candidates for BM25 lexical matching."""
    stmt = (
        select(SchemeChunk, Scheme)
        .join(Scheme, Scheme.id == SchemeChunk.scheme_id)
        .where(Scheme.status == status_filter)
    )
    if level:
        stmt = stmt.where(Scheme.level == level)
    if state:
        stmt = stmt.where((Scheme.state == state) | (Scheme.state.is_(None)))

    rows = db.execute(stmt).all()
    corpus: list[ChunkCandidate] = []
    for chunk, scheme in rows:
        meta = dict(chunk.metadata_json or {})
        meta.setdefault("scheme_code", scheme.code)
        meta.setdefault("scheme_name", scheme.name)
        meta.setdefault("state", scheme.state)
        meta.setdefault("level", scheme.level)
        meta.setdefault("status", scheme.status)
        meta.setdefault("page", chunk.page_no)
        meta.setdefault("url", scheme.official_url)
        corpus.append(
            ChunkCandidate(
                chunk_id=str(chunk.id),
                scheme_id=str(chunk.scheme_id),
                content=chunk.content,
                metadata=meta,
            )
        )
    return corpus


def retrieve_schemes_semantic(
    db: Session,
    query_text: str,
    *,
    state: str | None = None,
    level: str | None = None,
    top_k_chunks: int = 30,
    enable_bm25: bool | None = None,
    embedder: EmbeddingProvider | None = None,
    cache: CacheService | None = None,
) -> tuple[dict[str, SchemeRetrievalHit], bool]:
    """Run metadata-filtered hybrid pgvector + BM25 retrieval with query caching."""
    settings = get_settings()
    use_bm25 = settings.enable_bm25 if enable_bm25 is None else enable_bm25
    active_cache = cache or get_cache_service()

    if embedder is None:
        active_embedder, _ = get_default_embedder()
    else:
        active_embedder = embedder

    filters: dict[str, Any] = {
        "status": SchemeStatus.ACTIVE.value,
        "state": state,
        "level": level,
    }

    # Wrap embedder with query embedding cache
    class _CachedQueryEmbedder(EmbeddingProvider):
        @property
        def dimension(self) -> int:
            return active_embedder.dimension

        def embed_passages(self, texts: Any) -> list[list[float]]:
            return active_embedder.embed_passages(texts)

        def embed_query(self, text: str) -> list[float]:
            cache_key = CacheService.make_key("qemb", f"{type(active_embedder).__name__}:{text}")
            cached = active_cache.get_json(cache_key)
            if isinstance(cached, list):
                return cached
            vec = active_embedder.embed_query(text)
            active_cache.set_json(cache_key, vec, ttl_seconds=3600)
            return vec

    vector_store = build_vector_store(
        settings.vector_store_backend,
        db=db,
        dim=settings.embedding_dimension,
    )
    bm25_corpus = build_bm25_corpus(db, state=state, level=level) if use_bm25 else []

    return hybrid_retrieve_schemes(
        query_text,
        embedder=_CachedQueryEmbedder(),
        vector_store=vector_store,
        bm25_corpus=bm25_corpus,
        top_k_chunks=top_k_chunks,
        filters=filters,
        enable_bm25=use_bm25,
    )
