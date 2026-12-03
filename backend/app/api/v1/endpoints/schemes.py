"""Public scheme repository and semantic search endpoints (/api/v1/schemes/*)."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.scheme import SchemeDetailResponse, SchemeSummaryResponse
from app.services import retrieval_service, scheme_service

router = APIRouter(prefix="/schemes", tags=["schemes"])


class SemanticSearchRequest(BaseModel):
    """Semantic + BM25 hybrid retrieval request."""

    query: str = Field(min_length=2, max_length=1000)
    state: str | None = None
    level: str | None = None
    top_k: int = Field(default=10, ge=1, le=50)
    enable_bm25: bool = True


@router.get(
    "",
    response_model=list[SchemeSummaryResponse],
    summary="List active schemes with optional AND filters",
)
def list_public_schemes(
    state: str | None = Query(default=None),
    level: str | None = Query(default=None),
    sector: str | None = Query(default=None),
    benefit_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[SchemeSummaryResponse]:
    """Return active schemes matching all specified filters."""
    schemes = scheme_service.list_schemes(
        db,
        active_only=True,
        state=state,
        level=level,
        sector=sector,
        benefit_type=benefit_type,
        search=search,
        limit=limit,
        offset=offset,
    )
    return [scheme_service.to_scheme_summary(s) for s in schemes]


@router.post(
    "/search",
    response_model=dict[str, Any],
    summary="Hybrid semantic + BM25 search across active scheme source chunks",
)
def semantic_search_schemes(
    payload: SemanticSearchRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve active schemes ranked by hybrid vector similarity + BM25 RRF."""
    hits, degraded = retrieval_service.retrieve_schemes_semantic(
        db,
        payload.query,
        state=payload.state,
        level=payload.level,
        enable_bm25=payload.enable_bm25,
    )
    ranked = sorted(hits.values(), key=lambda h: h.semantic_score, reverse=True)[: payload.top_k]
    return {
        "degraded": degraded,
        "results": [
            {
                "scheme_id": hit.scheme_id,
                "semantic_score": hit.semantic_score,
                "vector_score": hit.vector_score,
                "bm25_score": hit.bm25_score,
                "matched_chunks": [
                    {
                        "chunk_id": chunk.chunk_id,
                        "score": chunk.score,
                        "page": chunk.metadata.get("page"),
                        "doc_title": chunk.metadata.get("doc_title"),
                        "url": chunk.metadata.get("url"),
                        "excerpt": chunk.content[:300],
                    }
                    for chunk in hit.top_chunks
                ],
            }
            for hit in ranked
        ],
    }


@router.get(
    "/{scheme_id}",
    response_model=SchemeDetailResponse,
    summary="Get active scheme details, criteria, required documents, and sources",
)
def get_public_scheme(
    scheme_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> SchemeDetailResponse:
    """Return full detail for an active scheme (deactivated schemes return 404)."""
    scheme = scheme_service.get_scheme_or_404(db, scheme_id, active_only=True)
    return scheme_service.to_scheme_detail(scheme)
