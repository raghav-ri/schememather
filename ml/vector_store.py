"""Swappable vector store interface with pgvector, FAISS, and Chroma adapters."""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session


@dataclass(slots=True)
class VectorRecord:
    """Chunk vector and associated filtering/citation metadata."""

    chunk_id: str
    scheme_id: str
    content: str
    embedding: list[float]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class VectorMatch:
    """Retrieved chunk match with normalized cosine similarity score in [0, 1]."""

    chunk_id: str
    scheme_id: str
    content: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity clamped into [0.0, 1.0]."""
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na == 0.0 or nb == 0.0:
        return 0.0
    sim = float(np.dot(va, vb) / (na * nb))
    # Map [-1, 1] -> [0, 1] or clamp [0, 1] for normalized embeddings
    return max(0.0, min(1.0, sim))


def _matches_filters(metadata: dict[str, Any], filters: dict[str, Any] | None) -> bool:
    """Check metadata filters (status, state allowing central schemes, level)."""
    if not filters:
        return True
    if "status" in filters and filters["status"] is not None:
        if metadata.get("status") != filters["status"]:
            return False
    if "level" in filters and filters["level"] is not None:
        if metadata.get("level") != filters["level"]:
            return False
    if "state" in filters and filters["state"] is not None:
        chunk_state = metadata.get("state")
        if chunk_state is not None and chunk_state != filters["state"]:
            return False
    return True


class VectorStore(ABC):
    """Abstract interface for vector storage and metadata-filtered similarity search."""

    @abstractmethod
    def upsert(self, records: list[VectorRecord]) -> None:
        """Insert or update chunk embeddings."""

    @abstractmethod
    def delete_by_scheme(self, scheme_id: str) -> None:
        """Delete all vectors belonging to a scheme."""

    @abstractmethod
    def search(
        self,
        query_embedding: list[float],
        top_k: int = 20,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorMatch]:
        """Return top-k matching chunks satisfying metadata filters."""


class PgVectorStore(VectorStore):
    """SQLAlchemy + pgvector adapter (uses native <=> on PostgreSQL, cosine fallback on SQLite)."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def upsert(self, records: list[VectorRecord]) -> None:
        from app.models import SchemeChunk

        for rec in records:
            chunk = self._db.execute(
                select(SchemeChunk).where(SchemeChunk.id == uuid.UUID(rec.chunk_id))
            ).scalar_one_or_none()
            if chunk is not None:
                chunk.embedding = rec.embedding
                chunk.metadata_json = rec.metadata
        self._db.flush()

    def delete_by_scheme(self, scheme_id: str) -> None:
        from app.models import SchemeChunk

        chunks = (
            self._db.execute(
                select(SchemeChunk).where(SchemeChunk.scheme_id == uuid.UUID(scheme_id))
            )
            .scalars()
            .all()
        )
        for chunk in chunks:
            self._db.delete(chunk)
        self._db.flush()

    def search(
        self,
        query_embedding: list[float],
        top_k: int = 20,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorMatch]:
        from app.models import Scheme, SchemeChunk, SchemeStatus

        filters = dict(filters or {})
        target_status = filters.get("status", SchemeStatus.ACTIVE.value)

        dialect = self._db.bind.dialect.name if self._db.bind is not None else "sqlite"
        if dialect == "postgresql":
            distance_expr = SchemeChunk.embedding.cosine_distance(query_embedding)
            stmt = (
                select(SchemeChunk, Scheme, (1.0 - distance_expr).label("similarity"))
                .join(Scheme, Scheme.id == SchemeChunk.scheme_id)
                .where(SchemeChunk.embedding.is_not(None))
                .where(Scheme.status == target_status)
            )
            if filters.get("level"):
                stmt = stmt.where(Scheme.level == filters["level"])
            if filters.get("state"):
                stmt = stmt.where((Scheme.state == filters["state"]) | (Scheme.state.is_(None)))
            stmt = stmt.order_by(distance_expr.asc()).limit(top_k)

            rows = self._db.execute(stmt).all()
            return [
                VectorMatch(
                    chunk_id=str(chunk.id),
                    scheme_id=str(chunk.scheme_id),
                    content=chunk.content,
                    score=max(0.0, min(1.0, float(sim))),
                    metadata=chunk.metadata_json or {},
                )
                for chunk, _scheme, sim in rows
            ]

        # SQLite / portable fallback using exact cosine similarity in Python
        stmt = (
            select(SchemeChunk, Scheme)
            .join(Scheme, Scheme.id == SchemeChunk.scheme_id)
            .where(SchemeChunk.embedding.is_not(None))
            .where(Scheme.status == target_status)
        )
        if filters.get("level"):
            stmt = stmt.where(Scheme.level == filters["level"])
        if filters.get("state"):
            stmt = stmt.where((Scheme.state == filters["state"]) | (Scheme.state.is_(None)))

        rows = self._db.execute(stmt).all()
        scored: list[VectorMatch] = []
        for chunk, scheme in rows:
            if not chunk.embedding:
                continue
            sim = cosine_similarity(query_embedding, list(chunk.embedding))
            meta = dict(chunk.metadata_json or {})
            meta.setdefault("state", scheme.state)
            meta.setdefault("level", scheme.level)
            meta.setdefault("status", scheme.status)
            scored.append(
                VectorMatch(
                    chunk_id=str(chunk.id),
                    scheme_id=str(chunk.scheme_id),
                    content=chunk.content,
                    score=sim,
                    metadata=meta,
                )
            )
        scored.sort(key=lambda m: m.score, reverse=True)
        return scored[:top_k]


class FAISSVectorStore(VectorStore):
    """Swappable FAISS adapter (uses faiss.IndexFlatIP when installed, NumPy fallback otherwise)."""

    def __init__(self, dim: int = 384) -> None:
        self._dim = dim
        self._records: dict[str, VectorRecord] = {}
        try:
            import faiss  # type: ignore[import-not-found]

            self._faiss = faiss
        except ImportError:
            self._faiss = None

    def upsert(self, records: list[VectorRecord]) -> None:
        for rec in records:
            self._records[rec.chunk_id] = rec

    def delete_by_scheme(self, scheme_id: str) -> None:
        to_delete = [cid for cid, r in self._records.items() if r.scheme_id == scheme_id]
        for cid in to_delete:
            del self._records[cid]

    def search(
        self,
        query_embedding: list[float],
        top_k: int = 20,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorMatch]:
        candidates = [
            rec for rec in self._records.values() if _matches_filters(rec.metadata, filters)
        ]
        if not candidates:
            return []

        if self._faiss is not None:
            matrix = np.asarray([c.embedding for c in candidates], dtype=np.float32)
            self._faiss.normalize_L2(matrix)
            index = self._faiss.IndexFlatIP(self._dim)
            index.add(matrix)
            q = np.asarray([query_embedding], dtype=np.float32)
            self._faiss.normalize_L2(q)
            k = min(top_k, len(candidates))
            scores, indices = index.search(q, k)
            return [
                VectorMatch(
                    chunk_id=candidates[idx].chunk_id,
                    scheme_id=candidates[idx].scheme_id,
                    content=candidates[idx].content,
                    score=max(0.0, min(1.0, float(score))),
                    metadata=candidates[idx].metadata,
                )
                for score, idx in zip(scores[0], indices[0], strict=False)
                if idx >= 0
            ]

        scored = [
            VectorMatch(
                chunk_id=rec.chunk_id,
                scheme_id=rec.scheme_id,
                content=rec.content,
                score=cosine_similarity(query_embedding, rec.embedding),
                metadata=rec.metadata,
            )
            for rec in candidates
        ]
        scored.sort(key=lambda m: m.score, reverse=True)
        return scored[:top_k]


class ChromaVectorStore(VectorStore):
    """Swappable Chroma adapter (uses chromadb EphemeralClient/PersistentClient if installed)."""

    def __init__(self, collection_name: str = "scheme_chunks") -> None:
        self._records: dict[str, VectorRecord] = {}
        try:
            import chromadb  # type: ignore[import-not-found]

            self._client = chromadb.EphemeralClient()
            self._collection = self._client.get_or_create_collection(
                name=collection_name,
                metadata={"hnsw:space": "cosine"},
            )
        except ImportError:
            self._client = None
            self._collection = None

    def upsert(self, records: list[VectorRecord]) -> None:
        for rec in records:
            self._records[rec.chunk_id] = rec
        if self._collection is not None and records:
            self._collection.upsert(
                ids=[r.chunk_id for r in records],
                embeddings=[r.embedding for r in records],
                documents=[r.content for r in records],
                metadatas=[
                    {k: (v if isinstance(v, str | int | float | bool) else str(v)) for k, v in r.metadata.items()}
                    | {"scheme_id": r.scheme_id}
                    for r in records
                ],
            )

    def delete_by_scheme(self, scheme_id: str) -> None:
        to_delete = [cid for cid, r in self._records.items() if r.scheme_id == scheme_id]
        for cid in to_delete:
            del self._records[cid]
        if self._collection is not None and to_delete:
            self._collection.delete(ids=to_delete)

    def search(
        self,
        query_embedding: list[float],
        top_k: int = 20,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorMatch]:
        candidates = [
            rec for rec in self._records.values() if _matches_filters(rec.metadata, filters)
        ]
        if not candidates:
            return []

        if self._collection is not None:
            candidate_ids = {c.chunk_id for c in candidates}
            res = self._collection.query(
                query_embeddings=[query_embedding],
                n_results=min(len(self._records), max(top_k * 3, top_k)),
            )
            matches: list[VectorMatch] = []
            ids = res.get("ids", [[]])[0]
            distances = res.get("distances", [[]])[0]
            for cid, dist in zip(ids, distances, strict=False):
                if cid not in candidate_ids:
                    continue
                rec = self._records[cid]
                matches.append(
                    VectorMatch(
                        chunk_id=rec.chunk_id,
                        scheme_id=rec.scheme_id,
                        content=rec.content,
                        score=max(0.0, min(1.0, 1.0 - float(dist))),
                        metadata=rec.metadata,
                    )
                )
            return matches[:top_k]

        scored = [
            VectorMatch(
                chunk_id=rec.chunk_id,
                scheme_id=rec.scheme_id,
                content=rec.content,
                score=cosine_similarity(query_embedding, rec.embedding),
                metadata=rec.metadata,
            )
            for rec in candidates
        ]
        scored.sort(key=lambda m: m.score, reverse=True)
        return scored[:top_k]


def build_vector_store(backend: str, db: Session | None = None, dim: int = 384) -> VectorStore:
    """Factory returning the configured VectorStore implementation."""
    name = backend.strip().lower()
    if name == "faiss":
        return FAISSVectorStore(dim=dim)
    if name == "chroma":
        return ChromaVectorStore()
    if db is None:
        raise ValueError("Database session is required for pgvector store")
    return PgVectorStore(db=db)
