"""Admin CRUD, versioning, source upload, link checker, and review queue endpoints."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AuditLog, User, UserRole
from app.schemas.scheme import (
    DocumentRequiredCreate,
    DocumentRequiredResponse,
    DocumentRequiredUpdate,
    EligibilityCriterionCreate,
    EligibilityCriterionResponse,
    EligibilityCriterionUpdate,
    LinkCheckResult,
    ReviewQueueItem,
    SchemeCreate,
    SchemeDetailResponse,
    SchemeSummaryResponse,
    SchemeUpdate,
    SchemeVersionResponse,
    SourceDocumentResponse,
    SourceUrlCreate,
)
from app.services import scheme_service
from ml.rule_suggester import suggest_criteria_from_text

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)


class DeactivateRequest(BaseModel):
    """Reason for soft-deactivating a scheme."""

    reason: str = "Deactivated by admin"


class AdminCriterionCreate(EligibilityCriterionCreate):
    """Create criterion via flat /admin/criteria endpoint."""

    scheme_id: uuid.UUID


class AdminDocumentCreate(DocumentRequiredCreate):
    """Create required document via flat /admin/documents endpoint."""

    scheme_id: uuid.UUID


@router.get("/schemes", response_model=list[SchemeSummaryResponse])
def admin_list_schemes(
    status_filter: str | None = Query(default=None, alias="status"),
    state: str | None = Query(default=None),
    level: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[SchemeSummaryResponse]:
    """List all schemes across active, draft, and inactive states."""
    schemes = scheme_service.list_schemes(
        db,
        active_only=False,
        status_filter=status_filter,
        state=state,
        level=level,
        search=search,
        limit=limit,
        offset=offset,
    )
    return [scheme_service.to_scheme_summary(s) for s in schemes]


@router.post(
    "/schemes",
    response_model=SchemeDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_scheme(
    payload: SchemeCreate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SchemeDetailResponse:
    """Create a new scheme with criteria, required documents, and version v1."""
    scheme = scheme_service.create_scheme(db, payload, admin_user.id)
    return scheme_service.to_scheme_detail(scheme)


@router.get("/schemes/{scheme_id}", response_model=SchemeDetailResponse)
def admin_get_scheme(
    scheme_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> SchemeDetailResponse:
    """Fetch any scheme (including inactive or draft) for editing."""
    scheme = scheme_service.get_scheme_or_404(db, scheme_id, active_only=False)
    return scheme_service.to_scheme_detail(scheme)


@router.put("/schemes/{scheme_id}", response_model=SchemeDetailResponse)
def admin_update_scheme(
    scheme_id: uuid.UUID,
    payload: SchemeUpdate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SchemeDetailResponse:
    """Update a scheme and record an immutable version snapshot."""
    scheme = scheme_service.update_scheme(db, scheme_id, payload, admin_user.id)
    return scheme_service.to_scheme_detail(scheme)


@router.delete("/schemes/{scheme_id}", status_code=status.HTTP_405_METHOD_NOT_ALLOWED)
def admin_delete_scheme_disallowed(scheme_id: uuid.UUID) -> None:
    """Enforce soft-deactivation policy: schemes are never hard-deleted."""
    raise HTTPException(
        status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
        detail=f"Schemes cannot be deleted ({scheme_id}); use POST /admin/schemes/{scheme_id}/deactivate",
    )


@router.post("/schemes/{scheme_id}/verify", response_model=SchemeDetailResponse)
def admin_verify_scheme(
    scheme_id: uuid.UUID,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SchemeDetailResponse:
    """Mark a scheme as verified now and clear review/OCR flags."""
    scheme = scheme_service.verify_scheme(db, scheme_id, admin_user.id)
    return scheme_service.to_scheme_detail(scheme)


@router.post("/schemes/{scheme_id}/deactivate", response_model=SchemeDetailResponse)
def admin_deactivate_scheme(
    scheme_id: uuid.UUID,
    payload: DeactivateRequest | None = None,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SchemeDetailResponse:
    """Deactivate a scheme (excludes it from recommendations and public listings)."""
    reason = payload.reason if payload else "Deactivated by admin"
    scheme = scheme_service.deactivate_scheme(db, scheme_id, admin_user.id, reason=reason)
    return scheme_service.to_scheme_detail(scheme)


@router.post("/schemes/{scheme_id}/activate", response_model=SchemeDetailResponse)
def admin_activate_scheme(
    scheme_id: uuid.UUID,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SchemeDetailResponse:
    """Reactivate an inactive or draft scheme."""
    scheme = scheme_service.activate_scheme(db, scheme_id, admin_user.id)
    return scheme_service.to_scheme_detail(scheme)


@router.post("/schemes/{scheme_id}/suggest-criteria", response_model=dict[str, Any])
def admin_suggest_criteria(
    scheme_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Auto-suggest draft eligibility rules from scheme description/chunks for human approval (never auto-published)."""
    scheme = scheme_service.get_scheme_or_404(db, scheme_id)
    text_parts = [scheme.description]
    for src in scheme.source_documents:
        text_parts.append(src.title)
    suggestions = suggest_criteria_from_text("\n".join(text_parts))
    return {
        "scheme_id": str(scheme.id),
        "auto_published": False,
        "suggestions": suggestions,
    }


@router.get("/schemes/{scheme_id}/versions", response_model=list[SchemeVersionResponse])
def admin_scheme_versions(
    scheme_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> list[SchemeVersionResponse]:
    """List immutable version snapshots for a scheme."""
    versions = scheme_service.list_scheme_versions(db, scheme_id)
    return [SchemeVersionResponse.model_validate(v) for v in versions]


@router.post(
    "/schemes/{scheme_id}/criteria",
    response_model=EligibilityCriterionResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_add_scheme_criterion(
    scheme_id: uuid.UUID,
    payload: EligibilityCriterionCreate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> EligibilityCriterionResponse:
    """Add an eligibility criterion row to a scheme."""
    criterion = scheme_service.add_criterion(db, scheme_id, payload, admin_user.id)
    return EligibilityCriterionResponse.model_validate(criterion)


@router.post(
    "/criteria",
    response_model=EligibilityCriterionResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_criterion(
    payload: AdminCriterionCreate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> EligibilityCriterionResponse:
    """Add an eligibility criterion row via flat /admin/criteria endpoint."""
    criterion = scheme_service.add_criterion(db, payload.scheme_id, payload, admin_user.id)
    return EligibilityCriterionResponse.model_validate(criterion)


@router.put("/criteria/{criterion_id}", response_model=EligibilityCriterionResponse)
def admin_update_criterion(
    criterion_id: uuid.UUID,
    payload: EligibilityCriterionUpdate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> EligibilityCriterionResponse:
    """Update an existing eligibility criterion."""
    criterion = scheme_service.update_criterion(db, criterion_id, payload, admin_user.id)
    return EligibilityCriterionResponse.model_validate(criterion)


@router.delete("/criteria/{criterion_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_criterion(
    criterion_id: uuid.UUID,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    """Delete an eligibility criterion."""
    scheme_service.delete_criterion(db, criterion_id, admin_user.id)


@router.post(
    "/schemes/{scheme_id}/documents",
    response_model=DocumentRequiredResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_add_scheme_document(
    scheme_id: uuid.UUID,
    payload: DocumentRequiredCreate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentRequiredResponse:
    """Add a required document checklist item to a scheme."""
    doc = scheme_service.add_document_required(db, scheme_id, payload, admin_user.id)
    return DocumentRequiredResponse.model_validate(doc)


@router.post(
    "/documents",
    response_model=DocumentRequiredResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_document(
    payload: AdminDocumentCreate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentRequiredResponse:
    """Add a required document checklist item via flat /admin/documents endpoint."""
    doc = scheme_service.add_document_required(db, payload.scheme_id, payload, admin_user.id)
    return DocumentRequiredResponse.model_validate(doc)


@router.put("/documents/{doc_id}", response_model=DocumentRequiredResponse)
def admin_update_document(
    doc_id: uuid.UUID,
    payload: DocumentRequiredUpdate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentRequiredResponse:
    """Update a required document checklist item."""
    doc = scheme_service.update_document_required(db, doc_id, payload, admin_user.id)
    return DocumentRequiredResponse.model_validate(doc)


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_document(
    doc_id: uuid.UUID,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    """Delete a required document checklist item."""
    scheme_service.delete_document_required(db, doc_id, admin_user.id)


@router.post(
    "/sources",
    response_model=SourceDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_register_source_url(
    payload: SourceUrlCreate,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SourceDocumentResponse:
    """Register an official HTML or PDF source URL for a scheme."""
    src = scheme_service.register_source_url(db, payload, admin_user.id)
    return SourceDocumentResponse.model_validate(src)


@router.post(
    "/sources/upload",
    response_model=SourceDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def admin_upload_source_pdf(
    scheme_id: uuid.UUID = Form(...),
    title: str = Form(...),
    file: UploadFile = File(...),
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SourceDocumentResponse:
    """Upload an official PDF source document for a scheme."""
    src = await scheme_service.upload_source_pdf(db, scheme_id, title, file, admin_user.id)
    return SourceDocumentResponse.model_validate(src)


@router.get("/review-queue", response_model=list[ReviewQueueItem])
def admin_review_queue(
    stale_days: int = Query(default=90, ge=1, le=3650),
    db: Session = Depends(get_db),
) -> list[ReviewQueueItem]:
    """Return schemes with TO_VERIFY fields, stale verification, or OCR/review flags."""
    return scheme_service.get_review_queue(db, stale_days=stale_days)


@router.post("/links/check", response_model=list[LinkCheckResult])
def admin_check_links(
    scheme_id: uuid.UUID | None = Query(default=None),
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> list[LinkCheckResult]:
    """Check official URLs and source document URLs for broken links."""
    return scheme_service.check_scheme_links(db, scheme_id=scheme_id, actor_id=admin_user.id)


@router.get("/audit-log", response_model=list[dict[str, Any]])
def admin_audit_log(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Return recent PII-free administrative audit events."""
    logs = (
        db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(item.id),
            "actor_user_id": str(item.actor_user_id) if item.actor_user_id else None,
            "action": item.action,
            "entity_type": item.entity_type,
            "entity_id": item.entity_id,
            "details": item.details,
            "created_at": item.created_at.isoformat(),
        }
        for item in logs
    ]
