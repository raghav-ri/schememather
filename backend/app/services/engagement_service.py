"""Services for saved schemes, comparison, PDF export, feedback, and admin metrics (FR13-FR15)."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    EvaluationRun,
    Feedback,
    Notification,
    Recommendation,
    SavedScheme,
    Scheme,
    SchemeStatus,
    User,
    UserRole,
)
from app.schemas.engagement import (
    AdminMetricsResponse,
    CompareRequest,
    FeedbackCreateRequest,
    SavedSchemeResponse,
    SaveSchemeRequest,
)
from app.schemas.scheme import OFFICIAL_DISCLAIMER
from app.services import profile_service, rule_service, scheme_service


def save_scheme_for_user(
    db: Session,
    current_user: User,
    payload: SaveSchemeRequest,
) -> SavedSchemeResponse:
    """Idempotently shortlist an active scheme for the current user."""
    scheme = scheme_service.get_scheme_or_404(db, payload.scheme_id, active_only=True)
    existing = db.execute(
        select(SavedScheme).where(
            SavedScheme.user_id == current_user.id,
            SavedScheme.scheme_id == scheme.id,
        )
    ).scalar_one_or_none()

    if existing is None:
        existing = SavedScheme(
            user_id=current_user.id,
            scheme_id=scheme.id,
            notes=payload.notes,
        )
        db.add(existing)
    elif payload.notes is not None:
        existing.notes = payload.notes

    db.commit()
    db.refresh(existing)
    return _to_saved_response(existing, scheme)


def _to_saved_response(saved: SavedScheme, scheme: Scheme) -> SavedSchemeResponse:
    return SavedSchemeResponse(
        id=saved.id,
        scheme_id=scheme.id,
        code=scheme.code,
        name=scheme.name,
        ministry=scheme.ministry,
        level=scheme.level,
        state=scheme.state,
        benefit_type=scheme.benefit_type,
        benefit_amount=scheme.benefit_amount,
        official_url=scheme.official_url,
        status=scheme.status,
        last_verified=scheme.last_verified,
        notes=saved.notes,
        created_at=saved.created_at,
    )


def list_saved_schemes(db: Session, current_user: User) -> list[SavedSchemeResponse]:
    """List user's saved schemes ordered most recently added first."""
    rows = db.execute(
        select(SavedScheme, Scheme)
        .join(Scheme, Scheme.id == SavedScheme.scheme_id)
        .where(SavedScheme.user_id == current_user.id)
        .order_by(SavedScheme.created_at.desc())
    ).all()
    return [_to_saved_response(saved, scheme) for saved, scheme in rows]


def remove_saved_scheme(db: Session, current_user: User, scheme_id: uuid.UUID) -> None:
    """Remove a scheme from the user's saved shortlist."""
    existing = db.execute(
        select(SavedScheme).where(
            SavedScheme.user_id == current_user.id,
            SavedScheme.scheme_id == scheme_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Saved scheme not found"
        )
    db.delete(existing)
    db.commit()


def compare_schemes(
    db: Session,
    payload: CompareRequest,
    current_user: User | None = None,
) -> dict[str, Any]:
    """Build a side-by-side comparison table for up to 4 active schemes."""
    unique_ids = list(dict.fromkeys(payload.scheme_ids))
    if len(unique_ids) > 4:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="You can compare up to 4 schemes at a time",
        )

    stmt = (
        select(Scheme)
        .where(Scheme.id.in_(unique_ids), Scheme.status == SchemeStatus.ACTIVE.value)
        .options(
            selectinload(Scheme.criteria),
            selectinload(Scheme.documents_required),
        )
    )
    found_map = {s.id: s for s in db.execute(stmt).scalars().all()}

    profile = None
    if payload.profile_id and current_user is not None:
        profile = profile_service.get_profile_or_404(db, current_user, payload.profile_id)

    compared: list[dict[str, Any]] = []
    for sid in unique_ids:
        scheme = found_map.get(sid)
        if scheme is None:
            continue
        entry: dict[str, Any] = {
            "id": str(scheme.id),
            "code": scheme.code,
            "name": scheme.name,
            "ministry": scheme.ministry,
            "level": scheme.level,
            "state": scheme.state,
            "benefit_type": scheme.benefit_type,
            "benefit_amount": scheme.benefit_amount,
            "application_mode": scheme.application_mode,
            "official_url": scheme.official_url,
            "last_verified": scheme.last_verified.isoformat() if scheme.last_verified else None,
            "documents_required": [
                {
                    "document_code": d.document_code,
                    "document_name": d.document_name,
                    "is_mandatory": d.is_mandatory,
                }
                for d in scheme.documents_required
            ],
            "criteria": [
                {
                    "attribute": c.attribute,
                    "operator": c.operator,
                    "value": c.value,
                    "is_mandatory": c.is_mandatory,
                }
                for c in scheme.criteria
            ],
        }
        if profile is not None:
            eval_res = rule_service.evaluate_profile_for_scheme(profile, scheme)
            entry["eligibility_label"] = eval_res.eligibility_label
            entry["rule_score"] = eval_res.rule_score
            entry["application_readiness_score"] = eval_res.application_readiness_score
        compared.append(entry)

    return {"schemes": compared, "disclaimer": OFFICIAL_DISCLAIMER}


def gather_export_items(
    db: Session,
    current_user: User,
    scheme_ids: list[uuid.UUID] | None = None,
) -> list[dict[str, Any]]:
    """Collect shortlisted or specified active schemes + latest evaluation reasons for PDF export."""
    if scheme_ids:
        target_ids = scheme_ids[:4]
    else:
        target_ids = list(
            db.execute(
                select(SavedScheme.scheme_id)
                .where(SavedScheme.user_id == current_user.id)
                .order_by(SavedScheme.created_at.desc())
            )
            .scalars()
            .all()
        )

    if not target_ids:
        return []

    schemes = (
        db.execute(
            select(Scheme)
            .where(Scheme.id.in_(target_ids))
            .options(selectinload(Scheme.documents_required))
        )
        .scalars()
        .all()
    )
    scheme_map = {s.id: s for s in schemes}

    latest_recs = (
        db.execute(
            select(Recommendation)
            .where(
                Recommendation.user_id == current_user.id,
                Recommendation.scheme_id.in_(target_ids),
            )
            .order_by(Recommendation.created_at.desc())
        )
        .scalars()
        .all()
    )
    rec_map: dict[uuid.UUID, Recommendation] = {}
    for rec in latest_recs:
        if rec.scheme_id not in rec_map:
            rec_map[rec.scheme_id] = rec

    export_items: list[dict[str, Any]] = []
    for sid in target_ids:
        scheme = scheme_map.get(sid)
        if scheme is None:
            continue
        rec = rec_map.get(sid)
        reasons = [c.get("reason", "") for c in (rec.criteria_results or [])] if rec else []
        export_items.append(
            {
                "code": scheme.code,
                "name": scheme.name,
                "ministry": scheme.ministry,
                "level": scheme.level,
                "state": scheme.state,
                "benefit_type": scheme.benefit_type,
                "benefit_amount": scheme.benefit_amount,
                "official_url": scheme.official_url,
                "last_verified": scheme.last_verified.strftime("%Y-%m-%d")
                if scheme.last_verified
                else None,
                "eligibility_label": rec.eligibility_label if rec else None,
                "reasons": reasons,
                "documents": [d.document_name for d in scheme.documents_required],
            }
        )
    return export_items


def submit_feedback(
    db: Session,
    current_user: User,
    recommendation_id: uuid.UUID,
    payload: FeedbackCreateRequest,
) -> Feedback:
    """Store user feedback and flag low-rated or explicitly flagged answers for admin review."""
    rec = db.execute(
        select(Recommendation).where(Recommendation.id == recommendation_id)
    ).scalar_one_or_none()
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found"
        )
    if current_user.role != UserRole.ADMIN.value and rec.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot submit feedback for another user's recommendation",
        )

    flagged = payload.is_flagged or payload.rating <= 2
    fb = Feedback(
        recommendation_id=rec.id,
        user_id=current_user.id,
        rating=payload.rating,
        comment=payload.comment.strip() if payload.comment else None,
        is_flagged=flagged,
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return fb


def list_user_notifications(db: Session, current_user: User) -> list[Notification]:
    """Return scheme update/deactivation notifications for the current user."""
    stmt = (
        select(Notification)
        .where(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
    )
    return list(db.execute(stmt).scalars().all())


def mark_notification_read(
    db: Session,
    current_user: User,
    notification_id: uuid.UUID,
) -> Notification:
    """Mark a notification as read."""
    notif = db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return notif


def compute_admin_metrics(db: Session) -> AdminMetricsResponse:
    """Aggregate recommendation volume, ratings, p95 latency, flagged items, and latest eval."""
    recs = db.execute(select(Recommendation)).scalars().all()
    by_label: dict[str, int] = {}
    latencies: list[float] = []
    for r in recs:
        by_label[r.eligibility_label] = by_label.get(r.eligibility_label, 0) + 1
        if r.latency_ms is not None:
            latencies.append(float(r.latency_ms))

    avg_lat = round(sum(latencies) / len(latencies), 2) if latencies else None
    p95_lat: float | None = None
    if latencies:
        sorted_lat = sorted(latencies)
        idx = min(len(sorted_lat) - 1, max(0, math.ceil(0.95 * len(sorted_lat)) - 1))
        p95_lat = round(sorted_lat[idx], 2)

    feedback_rows = (
        db.execute(select(Feedback).order_by(Feedback.created_at.desc())).scalars().all()
    )
    avg_rating = (
        round(sum(f.rating for f in feedback_rows) / len(feedback_rows), 2)
        if feedback_rows
        else None
    )
    flagged = [f for f in feedback_rows if f.is_flagged]
    flagged_answers = [
        {
            "feedback_id": str(f.id),
            "recommendation_id": str(f.recommendation_id),
            "rating": f.rating,
            "comment": f.comment,
            "created_at": f.created_at.isoformat(),
        }
        for f in flagged[:20]
    ]

    review_count = len(scheme_service.get_review_queue(db))

    latest_eval = db.execute(
        select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(1)
    ).scalar_one_or_none()
    latest_eval_dict = (
        {
            "id": str(latest_eval.id),
            "run_name": latest_eval.run_name,
            "system_variant": latest_eval.system_variant,
            "metrics": latest_eval.metrics,
            "fairness_metrics": latest_eval.fairness_metrics,
            "created_at": latest_eval.created_at.isoformat(),
        }
        if latest_eval
        else None
    )

    return AdminMetricsResponse(
        total_recommendations=len(recs),
        recommendations_by_label=by_label,
        total_feedback=len(feedback_rows),
        average_rating=avg_rating,
        flagged_count=len(flagged),
        avg_latency_ms=avg_lat,
        p95_latency_ms=p95_lat,
        pending_review_count=review_count,
        flagged_answers=flagged_answers,
        latest_evaluation_run=latest_eval_dict,
    )
