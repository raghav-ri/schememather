"""Admin ingestion and reindexing endpoints (/api/v1/admin/reindex, /admin/sources/{id}/ingest)."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.config import get_settings
from app.db.session import get_db
from app.models import AuditLog, SourceDocument, User, UserRole
from app.services.retrieval_service import get_default_embedder
from ingestion.pipeline import ingest_source_document, reindex_schemes
from ingestion.worker import enqueue_reindex_job
from ml.vector_store import build_vector_store

router = APIRouter(
    prefix="/admin",
    tags=["admin-ingestion"],
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)


@router.post("/reindex", response_model=dict[str, Any])
def admin_reindex(
    scheme_id: uuid.UUID | None = Query(default=None),
    force: bool = Query(default=False),
    async_job: bool = Query(default=False),
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Ingest pending source documents and rebuild chunk embeddings."""
    if async_job:
        job_info = enqueue_reindex_job(
            scheme_id=str(scheme_id) if scheme_id else None,
            force=force,
        )
        if job_info["queued"]:
            return {"mode": "queued", **job_info}

    settings = get_settings()
    embedder, fallback = get_default_embedder()
    vector_store = build_vector_store(
        settings.vector_store_backend,
        db=db,
        dim=settings.embedding_dimension,
    )
    summary = reindex_schemes(
        db,
        embedder=embedder,
        vector_store=vector_store,
        scheme_id=scheme_id,
        force=force,
    )
    db.add(
        AuditLog(
            actor_user_id=admin_user.id,
            action="schemes_reindexed",
            entity_type="scheme_chunks",
            entity_id=str(scheme_id) if scheme_id else "all",
            details={
                "processed": summary["processed"],
                "indexed": summary["indexed"],
                "failed": summary["failed"],
                "chunks_created": summary["chunks_created"],
            },
        )
    )
    db.commit()
    return {"mode": "inline", "embedding_fallback": fallback, **summary}


@router.post("/sources/{source_id}/ingest", response_model=dict[str, Any])
def admin_ingest_single_source(
    source_id: uuid.UUID,
    force: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Ingest or re-ingest a single source document into chunks and embeddings."""
    src = db.execute(
        select(SourceDocument).where(SourceDocument.id == source_id)
    ).scalar_one_or_none()
    if src is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source document not found",
        )

    settings = get_settings()
    embedder, _ = get_default_embedder()
    vector_store = build_vector_store(
        settings.vector_store_backend,
        db=db,
        dim=settings.embedding_dimension,
    )
    result = ingest_source_document(
        db,
        src,
        embedder=embedder,
        vector_store=vector_store,
        force=force,
    )
    return {
        "source_document_id": result.source_document_id,
        "status": result.status,
        "chunks_created": result.chunks_created,
        "ocr_confidence": result.ocr_confidence,
        "error": result.error,
    }
