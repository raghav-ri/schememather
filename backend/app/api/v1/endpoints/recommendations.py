"""Recommendation and what-if simulation endpoints (/api/v1/recommendations/*)."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.recommendation import (
    RecommendationBatchResponse,
    RecommendationItemResponse,
    RecommendationRequest,
    WhatIfRequest,
    WhatIfResponse,
)
from app.services import recommendation_service

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.post(
    "",
    response_model=RecommendationBatchResponse,
    summary="Generate ranked scheme recommendations with deterministic eligibility + hybrid score",
)
def create_recommendations(
    payload: RecommendationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationBatchResponse:
    """Rank active schemes for a profile applying AND filters and hard eligibility ordering."""
    return recommendation_service.generate_recommendations(db, current_user, payload)


@router.post(
    "/what-if",
    response_model=WhatIfResponse,
    summary="Simulate changing profile attributes and inspect eligibility/rank changes",
)
def what_if_simulator(
    payload: WhatIfRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WhatIfResponse:
    """Non-destructive what-if eligibility & ranking simulator."""
    return recommendation_service.simulate_what_if(db, current_user, payload)


@router.get(
    "/{recommendation_id}",
    response_model=RecommendationItemResponse,
    summary="Get a persisted recommendation result by ID",
)
def get_recommendation(
    recommendation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationItemResponse:
    """Retrieve a saved recommendation result enforcing owner/helper/admin RBAC."""
    return recommendation_service.get_recommendation_or_404(db, current_user, recommendation_id)
