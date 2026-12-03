"""Scheme repository, versioning, audit trail, review queue, and link checker service."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AuditLog,
    DocumentRequired,
    EligibilityCriterion,
    Notification,
    SavedScheme,
    Scheme,
    SchemeStatus,
    SchemeVersion,
    SourceDocument,
)
from app.schemas.scheme import (
    DocumentRequiredCreate,
    DocumentRequiredUpdate,
    EligibilityCriterionCreate,
    EligibilityCriterionUpdate,
    LinkCheckResult,
    ReviewQueueItem,
    SchemeCreate,
    SchemeDetailResponse,
    SchemeSummaryResponse,
    SchemeUpdate,
    SourceUrlCreate,
)

TO_VERIFY_SENTINEL = "TO_VERIFY"
TO_VERIFY_CHECK_FIELDS = (
    "ministry",
    "description",
    "benefit_type",
    "benefit_amount",
    "application_mode",
    "official_url",
)
MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB
UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "data" / "uploads"


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def compute_to_verify_fields(scheme: Scheme) -> list[str]:
    """Return field names still marked as TO_VERIFY on the scheme."""
    fields: list[str] = []
    for field_name in TO_VERIFY_CHECK_FIELDS:
        val = getattr(scheme, field_name, None)
        if isinstance(val, str) and val.strip().upper() == TO_VERIFY_SENTINEL:
            fields.append(field_name)
    if scheme.last_verified is None:
        fields.append("last_verified")
    return fields


def to_scheme_summary(scheme: Scheme) -> SchemeSummaryResponse:
    """Convert Scheme ORM object into SchemeSummaryResponse with TO_VERIFY markers."""
    resp = SchemeSummaryResponse.model_validate(scheme)
    resp.to_verify_fields = compute_to_verify_fields(scheme)
    return resp


def to_scheme_detail(scheme: Scheme) -> SchemeDetailResponse:
    """Convert Scheme ORM object into SchemeDetailResponse with TO_VERIFY markers."""
    resp = SchemeDetailResponse.model_validate(scheme)
    resp.to_verify_fields = compute_to_verify_fields(scheme)
    return resp


def build_scheme_snapshot(scheme: Scheme) -> dict[str, Any]:
    """Create a JSON-serializable snapshot of a scheme and its rules/documents."""
    return {
        "code": scheme.code,
        "name": scheme.name,
        "ministry": scheme.ministry,
        "level": scheme.level,
        "state": scheme.state,
        "district": scheme.district,
        "sector_tags": scheme.sector_tags,
        "stage_tags": scheme.stage_tags,
        "description": scheme.description,
        "benefit_type": scheme.benefit_type,
        "benefit_amount": scheme.benefit_amount,
        "benefit_amount_min": scheme.benefit_amount_min,
        "benefit_amount_max": scheme.benefit_amount_max,
        "application_mode": scheme.application_mode,
        "application_steps": scheme.application_steps,
        "official_url": scheme.official_url,
        "last_verified": scheme.last_verified.isoformat() if scheme.last_verified else None,
        "status": scheme.status,
        "version": scheme.version,
        "needs_review": scheme.needs_review,
        "low_confidence_ocr": scheme.low_confidence_ocr,
        "criteria": [
            {
                "id": str(c.id),
                "attribute": c.attribute,
                "operator": c.operator,
                "value": c.value,
                "is_mandatory": c.is_mandatory,
                "description": c.description,
            }
            for c in scheme.criteria
        ],
        "documents_required": [
            {
                "id": str(d.id),
                "document_name": d.document_name,
                "document_code": d.document_code,
                "is_mandatory": d.is_mandatory,
                "notes": d.notes,
            }
            for d in scheme.documents_required
        ],
    }


def _record_version_and_audit(
    db: Session,
    scheme: Scheme,
    actor_id: uuid.UUID | None,
    action: str,
    summary: str,
    *,
    increment_version: bool = True,
    details: dict[str, Any] | None = None,
) -> None:
    if increment_version:
        scheme.version += 1
    db.flush()
    db.add(
        SchemeVersion(
            scheme_id=scheme.id,
            version=scheme.version,
            snapshot=build_scheme_snapshot(scheme),
            changed_by=actor_id,
            change_summary=summary,
        )
    )
    db.add(
        AuditLog(
            actor_user_id=actor_id,
            action=action,
            entity_type="scheme",
            entity_id=str(scheme.id),
            details=details or {"version": scheme.version, "summary": summary},
        )
    )


def _notify_saved_scheme_users(
    db: Session,
    scheme: Scheme,
    title: str,
    message: str,
) -> None:
    """Create change alerts for users who have shortlisted this scheme."""
    saved_user_ids = (
        db.execute(select(SavedScheme.user_id).where(SavedScheme.scheme_id == scheme.id))
        .scalars()
        .all()
    )
    for uid in saved_user_ids:
        db.add(
            Notification(
                user_id=uid,
                scheme_id=scheme.id,
                title=title,
                message=message,
            )
        )


def list_schemes(
    db: Session,
    *,
    active_only: bool = True,
    state: str | None = None,
    level: str | None = None,
    sector: str | None = None,
    benefit_type: str | None = None,
    status_filter: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Scheme]:
    """List schemes with optional AND filters across state, level, sector, and benefit type."""
    stmt = select(Scheme).order_by(Scheme.name.asc())
    if active_only:
        stmt = stmt.where(Scheme.status == SchemeStatus.ACTIVE.value)
    elif status_filter:
        stmt = stmt.where(Scheme.status == status_filter)

    if state:
        # Include central schemes (state is None) or exact state match when filtering by state
        stmt = stmt.where((Scheme.state == state) | (Scheme.state.is_(None)))
    if level:
        stmt = stmt.where(Scheme.level == level)
    if benefit_type:
        stmt = stmt.where(Scheme.benefit_type == benefit_type)

    schemes = list(db.execute(stmt).scalars().all())

    if sector:
        sector_lower = sector.strip().lower()
        schemes = [
            s
            for s in schemes
            if any(tag.lower() == sector_lower for tag in (s.sector_tags or []))
        ]

    if search:
        q = search.strip().lower()
        schemes = [
            s
            for s in schemes
            if q in s.name.lower() or q in s.code.lower() or q in s.description.lower()
        ]

    return schemes[offset : offset + limit]


def get_scheme_or_404(
    db: Session,
    scheme_id: uuid.UUID,
    *,
    active_only: bool = False,
) -> Scheme:
    """Fetch a scheme with eager-loaded criteria, documents, and sources."""
    stmt = (
        select(Scheme)
        .where(Scheme.id == scheme_id)
        .options(
            selectinload(Scheme.criteria),
            selectinload(Scheme.documents_required),
            selectinload(Scheme.source_documents),
        )
    )
    if active_only:
        stmt = stmt.where(Scheme.status == SchemeStatus.ACTIVE.value)

    scheme = db.execute(stmt).scalar_one_or_none()
    if scheme is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Scheme not found",
        )
    return scheme


def create_scheme(db: Session, payload: SchemeCreate, actor_id: uuid.UUID | None) -> Scheme:
    """Create a new scheme with criteria, required documents, and initial version v1."""
    existing = db.execute(select(Scheme).where(Scheme.code == payload.code)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Scheme with code '{payload.code}' already exists",
        )

    scheme = Scheme(
        code=payload.code.strip(),
        name=payload.name.strip(),
        ministry=payload.ministry.strip(),
        level=payload.level,
        state=payload.state,
        district=payload.district,
        sector_tags=payload.sector_tags,
        stage_tags=payload.stage_tags,
        description=payload.description.strip(),
        benefit_type=payload.benefit_type.strip(),
        benefit_amount=payload.benefit_amount.strip(),
        benefit_amount_min=payload.benefit_amount_min,
        benefit_amount_max=payload.benefit_amount_max,
        application_mode=payload.application_mode.strip(),
        application_steps=payload.application_steps,
        official_url=payload.official_url.strip(),
        last_verified=payload.last_verified,
        status=payload.status,
        version=1,
        needs_review=payload.needs_review,
        low_confidence_ocr=payload.low_confidence_ocr,
    )
    for c in payload.criteria:
        scheme.criteria.append(
            EligibilityCriterion(
                attribute=c.attribute,
                operator=c.operator,
                value=c.value,
                is_mandatory=c.is_mandatory,
                description=c.description,
            )
        )
    for d in payload.documents_required:
        scheme.documents_required.append(
            DocumentRequired(
                document_name=d.document_name,
                document_code=d.document_code,
                is_mandatory=d.is_mandatory,
                notes=d.notes,
            )
        )

    db.add(scheme)
    db.flush()
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "scheme_created",
        payload.change_summary or "Initial scheme creation",
        increment_version=False,
    )
    db.commit()
    return get_scheme_or_404(db, scheme.id)


def update_scheme(
    db: Session,
    scheme_id: uuid.UUID,
    payload: SchemeUpdate,
    actor_id: uuid.UUID | None,
) -> Scheme:
    """Update a scheme, record an immutable SchemeVersion, and notify saved users."""
    scheme = get_scheme_or_404(db, scheme_id)
    updates = payload.model_dump(exclude_unset=True, exclude={"change_summary"})
    for field_name, field_value in updates.items():
        setattr(scheme, field_name, field_value)

    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "scheme_updated",
        payload.change_summary or "Admin scheme update",
        increment_version=True,
        details={"updated_fields": list(updates.keys()), "version": scheme.version + 1},
    )
    _notify_saved_scheme_users(
        db,
        scheme,
        title=f"Saved scheme updated: {scheme.name}",
        message=f"{scheme.name} was updated (v{scheme.version}). Please review latest criteria.",
    )
    db.commit()
    return get_scheme_or_404(db, scheme.id)


def verify_scheme(
    db: Session,
    scheme_id: uuid.UUID,
    actor_id: uuid.UUID | None,
) -> Scheme:
    """Mark a scheme as verified now and clear review/OCR flags."""
    scheme = get_scheme_or_404(db, scheme_id)
    scheme.last_verified = _utc_now()
    scheme.needs_review = False
    scheme.low_confidence_ocr = False
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "scheme_verified",
        "Admin verified scheme facts and official URL",
        increment_version=True,
    )
    db.commit()
    return get_scheme_or_404(db, scheme.id)


def deactivate_scheme(
    db: Session,
    scheme_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    reason: str = "Deactivated by admin",
) -> Scheme:
    """Soft-deactivate a scheme (never hard-delete) and alert saved users."""
    scheme = get_scheme_or_404(db, scheme_id)
    scheme.status = SchemeStatus.INACTIVE.value
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "scheme_deactivated",
        reason,
        increment_version=True,
    )
    _notify_saved_scheme_users(
        db,
        scheme,
        title=f"Saved scheme deactivated: {scheme.name}",
        message=f"{scheme.name} has been marked inactive ({reason}).",
    )
    db.commit()
    return get_scheme_or_404(db, scheme.id)


def activate_scheme(
    db: Session,
    scheme_id: uuid.UUID,
    actor_id: uuid.UUID | None,
) -> Scheme:
    """Reactivate an inactive or draft scheme."""
    scheme = get_scheme_or_404(db, scheme_id)
    scheme.status = SchemeStatus.ACTIVE.value
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "scheme_activated",
        "Scheme activated by admin",
        increment_version=True,
    )
    db.commit()
    return get_scheme_or_404(db, scheme.id)


def add_criterion(
    db: Session,
    scheme_id: uuid.UUID,
    payload: EligibilityCriterionCreate,
    actor_id: uuid.UUID | None,
) -> EligibilityCriterion:
    """Add an eligibility rule row to a scheme and create a new scheme version."""
    scheme = get_scheme_or_404(db, scheme_id)
    criterion = EligibilityCriterion(
        scheme_id=scheme.id,
        attribute=payload.attribute,
        operator=payload.operator,
        value=payload.value,
        is_mandatory=payload.is_mandatory,
        description=payload.description,
    )
    db.add(criterion)
    db.flush()
    scheme.criteria.append(criterion)
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "criterion_added",
        f"Added criterion {payload.attribute} {payload.operator}",
        increment_version=True,
    )
    db.commit()
    db.refresh(criterion)
    return criterion


def update_criterion(
    db: Session,
    criterion_id: uuid.UUID,
    payload: EligibilityCriterionUpdate,
    actor_id: uuid.UUID | None,
) -> EligibilityCriterion:
    """Update an existing eligibility rule row."""
    criterion = db.execute(
        select(EligibilityCriterion).where(EligibilityCriterion.id == criterion_id)
    ).scalar_one_or_none()
    if criterion is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Criterion not found")

    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(criterion, k, v)

    scheme = get_scheme_or_404(db, criterion.scheme_id)
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "criterion_updated",
        f"Updated criterion {criterion.attribute}",
        increment_version=True,
    )
    db.commit()
    db.refresh(criterion)
    return criterion


def delete_criterion(
    db: Session,
    criterion_id: uuid.UUID,
    actor_id: uuid.UUID | None,
) -> None:
    """Remove an eligibility rule row and record a new scheme version."""
    criterion = db.execute(
        select(EligibilityCriterion).where(EligibilityCriterion.id == criterion_id)
    ).scalar_one_or_none()
    if criterion is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Criterion not found")
    scheme_id = criterion.scheme_id
    attr = criterion.attribute
    db.delete(criterion)
    db.flush()

    scheme = get_scheme_or_404(db, scheme_id)
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "criterion_deleted",
        f"Removed criterion {attr}",
        increment_version=True,
    )
    db.commit()


def add_document_required(
    db: Session,
    scheme_id: uuid.UUID,
    payload: DocumentRequiredCreate,
    actor_id: uuid.UUID | None,
) -> DocumentRequired:
    """Add a required document item to a scheme."""
    scheme = get_scheme_or_404(db, scheme_id)
    doc = DocumentRequired(
        scheme_id=scheme.id,
        document_name=payload.document_name,
        document_code=payload.document_code,
        is_mandatory=payload.is_mandatory,
        notes=payload.notes,
    )
    db.add(doc)
    db.flush()
    scheme.documents_required.append(doc)
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "document_added",
        f"Added required document {payload.document_code}",
        increment_version=True,
    )
    db.commit()
    db.refresh(doc)
    return doc


def update_document_required(
    db: Session,
    doc_id: uuid.UUID,
    payload: DocumentRequiredUpdate,
    actor_id: uuid.UUID | None,
) -> DocumentRequired:
    """Update a required document item."""
    doc = db.execute(
        select(DocumentRequired).where(DocumentRequired.id == doc_id)
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Required document not found"
        )
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(doc, k, v)

    scheme = get_scheme_or_404(db, doc.scheme_id)
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "document_updated",
        f"Updated required document {doc.document_code}",
        increment_version=True,
    )
    db.commit()
    db.refresh(doc)
    return doc


def delete_document_required(
    db: Session,
    doc_id: uuid.UUID,
    actor_id: uuid.UUID | None,
) -> None:
    """Delete a required document item from a scheme."""
    doc = db.execute(
        select(DocumentRequired).where(DocumentRequired.id == doc_id)
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Required document not found"
        )
    scheme_id = doc.scheme_id
    doc_code = doc.document_code
    db.delete(doc)
    db.flush()

    scheme = get_scheme_or_404(db, scheme_id)
    _record_version_and_audit(
        db,
        scheme,
        actor_id,
        "document_deleted",
        f"Removed required document {doc_code}",
        increment_version=True,
    )
    db.commit()


def register_source_url(
    db: Session,
    payload: SourceUrlCreate,
    actor_id: uuid.UUID | None,
) -> SourceDocument:
    """Attach an official HTML or PDF URL source to a scheme."""
    scheme = get_scheme_or_404(db, payload.scheme_id)
    if not payload.source_url.startswith(("http://", "https://")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="source_url must start with http:// or https://",
        )
    src = SourceDocument(
        scheme_id=scheme.id,
        title=payload.title.strip(),
        source_type=payload.source_type,
        source_url=payload.source_url.strip(),
        ingestion_status="pending",
    )
    db.add(src)
    db.flush()
    db.add(
        AuditLog(
            actor_user_id=actor_id,
            action="source_url_added",
            entity_type="source_document",
            entity_id=str(src.id),
            details={"scheme_id": str(scheme.id), "source_type": payload.source_type},
        )
    )
    db.commit()
    db.refresh(src)
    return src


async def upload_source_pdf(
    db: Session,
    scheme_id: uuid.UUID,
    title: str,
    file: UploadFile,
    actor_id: uuid.UUID | None,
    upload_dir: Path | None = None,
) -> SourceDocument:
    """Store an uploaded official PDF safely on disk and create a SourceDocument record."""
    scheme = get_scheme_or_404(db, scheme_id)
    filename = Path(file.filename or "source.pdf").name
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF file uploads are supported",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploaded PDF exceeds 15 MB limit",
        )

    target_root = (upload_dir or UPLOAD_ROOT) / str(scheme.id)
    target_root.mkdir(parents=True, exist_ok=True)
    content_hash = hashlib.sha256(content).hexdigest()
    safe_name = f"{content_hash[:12]}_{filename}"
    dest = (target_root / safe_name).resolve()
    if target_root.resolve() not in dest.parents:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename")
    dest.write_bytes(content)

    src = SourceDocument(
        scheme_id=scheme.id,
        title=title.strip() or filename,
        source_type="pdf",
        file_path=str(dest),
        content_hash=content_hash,
        fetched_at=_utc_now(),
        ingestion_status="pending",
    )
    db.add(src)
    db.flush()
    db.add(
        AuditLog(
            actor_user_id=actor_id,
            action="source_pdf_uploaded",
            entity_type="source_document",
            entity_id=str(src.id),
            details={"scheme_id": str(scheme.id), "content_hash": content_hash},
        )
    )
    db.commit()
    db.refresh(src)
    return src


def list_scheme_versions(db: Session, scheme_id: uuid.UUID) -> list[SchemeVersion]:
    """Return version history for a scheme ordered newest first."""
    get_scheme_or_404(db, scheme_id)
    stmt = (
        select(SchemeVersion)
        .where(SchemeVersion.scheme_id == scheme_id)
        .order_by(SchemeVersion.version.desc())
    )
    return list(db.execute(stmt).scalars().all())


def get_review_queue(db: Session, stale_days: int = 90) -> list[ReviewQueueItem]:
    """Return schemes requiring admin review (TO_VERIFY fields, stale date, OCR/review flags)."""
    cutoff = _utc_now() - timedelta(days=stale_days)
    schemes = db.execute(select(Scheme).order_by(Scheme.name.asc())).scalars().all()
    queue: list[ReviewQueueItem] = []

    for s in schemes:
        to_verify = compute_to_verify_fields(s)
        reasons: list[str] = []
        if to_verify:
            reasons.append(f"Unverified fields: {', '.join(to_verify)}")
        if s.last_verified is None:
            reasons.append("Never verified")
        elif _ensure_utc(s.last_verified) < cutoff:
            reasons.append(f"Stale verification (> {stale_days} days old)")
        if s.needs_review:
            reasons.append("Flagged for review")
        if s.low_confidence_ocr:
            reasons.append("Low-confidence OCR extraction")

        if reasons:
            queue.append(
                ReviewQueueItem(
                    scheme_id=s.id,
                    code=s.code,
                    name=s.name,
                    status=s.status,
                    last_verified=s.last_verified,
                    needs_review=s.needs_review,
                    low_confidence_ocr=s.low_confidence_ocr,
                    to_verify_fields=to_verify,
                    reasons=reasons,
                )
            )
    return queue


def _probe_url(client: httpx.Client, url: str) -> tuple[int | None, bool, str | None]:
    try:
        resp = client.head(url, follow_redirects=True)
        if resp.status_code == 405:
            resp = client.get(url, follow_redirects=True)
        ok = 200 <= resp.status_code < 400
        return resp.status_code, ok, None if ok else f"HTTP {resp.status_code}"
    except Exception as exc:
        return None, False, str(exc)


def check_scheme_links(
    db: Session,
    *,
    scheme_id: uuid.UUID | None = None,
    http_client: httpx.Client | None = None,
    actor_id: uuid.UUID | None = None,
) -> list[LinkCheckResult]:
    """Verify official scheme URLs and source document URLs, flagging broken links for review."""
    stmt = select(Scheme).options(selectinload(Scheme.source_documents))
    if scheme_id is not None:
        stmt = stmt.where(Scheme.id == scheme_id)
    schemes = list(db.execute(stmt).scalars().all())

    results: list[LinkCheckResult] = []
    now = _utc_now()
    own_client = http_client is None
    client = http_client or httpx.Client(timeout=5.0)
    try:
        for scheme in schemes:
            if scheme.official_url.startswith(("http://", "https://")):
                code, ok, err = _probe_url(client, scheme.official_url)
                if not ok:
                    scheme.needs_review = True
                results.append(
                    LinkCheckResult(
                        target_type="scheme",
                        target_id=scheme.id,
                        url=scheme.official_url,
                        status_code=code,
                        ok=ok,
                        error=err,
                    )
                )

            for src in scheme.source_documents:
                if src.source_url and src.source_url.startswith(("http://", "https://")):
                    code, ok, err = _probe_url(client, src.source_url)
                    src.last_checked_at = now
                    src.link_status_code = code
                    if not ok:
                        scheme.needs_review = True
                    results.append(
                        LinkCheckResult(
                            target_type="source_document",
                            target_id=src.id,
                            url=src.source_url,
                            status_code=code,
                            ok=ok,
                            error=err,
                        )
                    )
    finally:
        if own_client:
            client.close()

    db.add(
        AuditLog(
            actor_user_id=actor_id,
            action="links_checked",
            entity_type="scheme",
            entity_id=str(scheme_id) if scheme_id else None,
            details={"checked_count": len(results), "broken_count": sum(1 for r in results if not r.ok)},
        )
    )
    db.commit()
    return results
