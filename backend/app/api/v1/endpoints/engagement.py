"""Endpoints for saved schemes, comparison, PDF export, feedback, alerts, and admin metrics."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.security import decode_token
from app.db.session import get_db
from app.models import EvaluationRun, User, UserRole
from app.schemas.engagement import (
    AdminMetricsResponse,
    CompareRequest,
    FeedbackCreateRequest,
    FeedbackResponse,
    NotificationResponse,
    SavedSchemeResponse,
    SaveSchemeRequest,
)
from app.services import engagement_service
from app.services.pdf_export_service import render_schemes_pdf
from eval.harness import run_full_evaluation

router = APIRouter(tags=["engagement"])
_optional_bearer = HTTPBearer(auto_error=False)


def _get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    db: Session = Depends(get_db),
) -> User | None:
    if not credentials or not credentials.credentials:
        return None
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
        uid = uuid.UUID(payload["sub"])
        return db.get(User, uid)
    except Exception:
        return None


@router.post("/saved", response_model=SavedSchemeResponse, status_code=status.HTTP_201_CREATED)
def save_scheme(
    payload: SaveSchemeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavedSchemeResponse:
    """Shortlist an active scheme for the current user."""
    return engagement_service.save_scheme_for_user(db, current_user, payload)


@router.get("/saved", response_model=list[SavedSchemeResponse])
def get_saved_schemes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SavedSchemeResponse]:
    """List the current user's saved schemes."""
    return engagement_service.list_saved_schemes(db, current_user)


@router.delete("/saved/{scheme_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_scheme(
    scheme_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Remove a scheme from the user's saved shortlist."""
    engagement_service.remove_saved_scheme(db, current_user, scheme_id)


@router.post("/compare", response_model=dict[str, Any])
def compare_schemes_endpoint(
    payload: CompareRequest,
    current_user: User | None = Depends(_get_optional_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Compare up to 4 active schemes side-by-side."""
    return engagement_service.compare_schemes(db, payload, current_user=current_user)


@router.get("/export/pdf")
def export_schemes_pdf(
    scheme_ids: str | None = Query(default=None, description="Comma-separated scheme UUIDs"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Export shortlisted or selected schemes as a downloadable PDF report."""
    parsed_ids: list[uuid.UUID] | None = None
    if scheme_ids:
        try:
            parsed_ids = [uuid.UUID(s.strip()) for s in scheme_ids.split(",") if s.strip()]
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid scheme_ids format",
            ) from exc
        if len(parsed_ids) > 4:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Cannot export more than 4 compared schemes at once",
            )

    items = engagement_service.gather_export_items(db, current_user, scheme_ids=parsed_ids)
    pdf_bytes = render_schemes_pdf(items)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="schemematch-report.pdf"'},
    )


@router.post(
    "/recommendations/{recommendation_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_recommendation_feedback(
    recommendation_id: uuid.UUID,
    payload: FeedbackCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FeedbackResponse:
    """Submit relevance rating and optional comment for a recommendation."""
    fb = engagement_service.submit_feedback(db, current_user, recommendation_id, payload)
    return FeedbackResponse.model_validate(fb)


@router.get("/me/notifications", response_model=list[NotificationResponse])
def get_my_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NotificationResponse]:
    """List scheme update/deactivation alerts for the current user."""
    notifs = engagement_service.list_user_notifications(db, current_user)
    return [NotificationResponse.model_validate(n) for n in notifs]


@router.post(
    "/me/notifications/{notification_id}/read",
    response_model=NotificationResponse,
)
def mark_my_notification_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationResponse:
    """Mark a notification as read."""
    notif = engagement_service.mark_notification_read(db, current_user, notification_id)
    return NotificationResponse.model_validate(notif)


@router.get(
    "/admin/metrics",
    response_model=AdminMetricsResponse,
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def admin_metrics(db: Session = Depends(get_db)) -> AdminMetricsResponse:
    """Return recommendation volume, ratings, latency percentiles, flagged items, and latest eval."""
    return engagement_service.compute_admin_metrics(db)


@router.post(
    "/admin/eval/run",
    response_model=dict[str, Any],
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def admin_run_evaluation(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Run the offline evaluation & fairness harness and persist an EvaluationRun snapshot."""
    report = run_full_evaluation(profile_limit=60)
    run_row = EvaluationRun(
        run_name=report["run_name"],
        system_variant="hybrid_bm25_on",
        metrics={
            "eligibility": report["eligibility"]["hybrid"],
            "ranking": report["ranking"]["hybrid_bm25_on"],
            "rag": report["rag"],
        },
        fairness_metrics=report["fairness"],
        config={"profiles_evaluated": report["profiles_evaluated"]},
    )
    db.add(run_row)
    db.commit()
    db.refresh(run_row)
    return {"evaluation_run_id": str(run_row.id), **report}
