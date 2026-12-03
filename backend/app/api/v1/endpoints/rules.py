"""Deterministic rule evaluation preview endpoint (/api/v1/rules/evaluate)."""

import uuid
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import rule_service, scheme_service

router = APIRouter(prefix="/rules", tags=["rules"])


class RuleEvaluateRequest(BaseModel):
    """Evaluate an ad-hoc profile dict against an active scheme's DB rules."""

    scheme_id: uuid.UUID
    profile: dict[str, Any] = Field(default_factory=dict)
    documents_held_stated: bool = True


@router.post(
    "/evaluate",
    response_model=dict[str, Any],
    summary="Evaluate deterministic eligibility criteria and document readiness for a scheme",
)
def preview_rule_evaluation(
    payload: RuleEvaluateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run deterministic rule engine and FR10 checklist for an active scheme."""
    scheme = scheme_service.get_scheme_or_404(db, payload.scheme_id, active_only=True)
    result = rule_service.evaluate_profile_for_scheme(
        payload.profile,
        scheme,
        documents_held_stated=payload.documents_held_stated,
    )
    return {
        "scheme_id": str(scheme.id),
        "scheme_code": scheme.code,
        "scheme_name": scheme.name,
        **asdict(result),
    }
