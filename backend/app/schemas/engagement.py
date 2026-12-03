"""Pydantic v2 schemas for saved schemes, comparison, feedback, notifications, and admin metrics."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SaveSchemeRequest(BaseModel):
    """Shortlist a scheme with optional user notes."""

    scheme_id: uuid.UUID
    notes: str | None = Field(default=None, max_length=500)


class SavedSchemeResponse(BaseModel):
    """Saved scheme item enriched with master scheme metadata."""

    id: uuid.UUID
    scheme_id: uuid.UUID
    code: str
    name: str
    ministry: str
    level: str
    state: str | None
    benefit_type: str
    benefit_amount: str
    official_url: str
    status: str
    last_verified: datetime | None
    notes: str | None
    created_at: datetime


class CompareRequest(BaseModel):
    """Compare 1 to 4 schemes side-by-side (FR13)."""

    scheme_ids: list[uuid.UUID] = Field(min_length=1, max_length=4)
    profile_id: uuid.UUID | None = None


class FeedbackCreateRequest(BaseModel):
    """One-tap relevance rating and optional comment for a recommendation (FR14)."""

    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)
    is_flagged: bool = False


class FeedbackResponse(BaseModel):
    """Serialized feedback record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    recommendation_id: uuid.UUID
    user_id: uuid.UUID
    rating: int
    comment: str | None
    is_flagged: bool
    created_at: datetime


class NotificationResponse(BaseModel):
    """Serialized scheme change alert notification."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_id: uuid.UUID | None
    title: str
    message: str
    is_read: bool
    created_at: datetime


class AdminMetricsResponse(BaseModel):
    """Aggregated recommendation, feedback, latency, and evaluation metrics (FR15)."""

    total_recommendations: int
    recommendations_by_label: dict[str, int]
    total_feedback: int
    average_rating: float | None
    flagged_count: int
    avg_latency_ms: float | None
    p95_latency_ms: float | None
    pending_review_count: int
    flagged_answers: list[dict[str, Any]]
    latest_evaluation_run: dict[str, Any] | None
