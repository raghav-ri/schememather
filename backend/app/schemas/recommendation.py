"""Pydantic v2 schemas for recommendations, filters, score breakdowns, and what-if simulation."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.scheme import OFFICIAL_DISCLAIMER


class RecommendationFilter(BaseModel):
    """AND filters for recommendations (FR16)."""

    state: str | None = None
    sector: str | None = None
    benefit_type: str | None = None
    level: Literal["central", "state", "district"] | None = None


class RecommendationRequest(BaseModel):
    """Request to compute ranked scheme recommendations for a stored profile."""

    profile_id: uuid.UUID
    need_text: str | None = Field(default=None, max_length=1000)
    filters: RecommendationFilter = Field(default_factory=RecommendationFilter)
    top_k: int = Field(default=20, ge=1, le=50)
    mode: Literal["hybrid", "rules_only"] = "hybrid"


class WhatIfRequest(BaseModel):
    """Simulate changing one or more profile attributes without mutating the stored profile."""

    profile_id: uuid.UUID
    overrides: dict[str, Any] = Field(default_factory=dict)
    filters: RecommendationFilter = Field(default_factory=RecommendationFilter)
    top_k: int = Field(default=20, ge=1, le=50)


class RecommendationItemResponse(BaseModel):
    """Single ranked scheme recommendation with explainability breakdown."""

    recommendation_id: uuid.UUID | None = None
    rank: int
    scheme_id: uuid.UUID
    scheme_code: str
    scheme_name: str
    ministry: str
    level: str
    state: str | None
    benefit_type: str
    benefit_amount: str
    application_mode: str
    official_url: str
    last_verified: datetime | None
    eligibility_label: str
    rule_score: float
    semantic_score: float
    need_fit_score: float
    final_score: float
    application_readiness_score: float
    criteria_results: list[dict[str, Any]] = Field(default_factory=list)
    missing_info: list[dict[str, Any]] = Field(default_factory=list)
    documents_checklist: list[dict[str, Any]] = Field(default_factory=list)
    matched_chunks: list[dict[str, Any]] = Field(default_factory=list)
    explanation: dict[str, Any] = Field(default_factory=dict)
    disclaimer: str = OFFICIAL_DISCLAIMER


class RecommendationBatchResponse(BaseModel):
    """Ranked list of scheme recommendations with latency and degradation notice."""

    request_id: uuid.UUID
    profile_id: uuid.UUID
    mode_used: str
    degraded_notice: str | None = None
    latency_ms: float
    weights: dict[str, float]
    disclaimer: str = OFFICIAL_DISCLAIMER
    results: list[RecommendationItemResponse]


class WhatIfDeltaItem(BaseModel):
    """Comparison of a scheme's eligibility and rank before vs after profile override."""

    scheme_id: uuid.UUID
    scheme_code: str
    scheme_name: str
    before_label: str | None
    after_label: str
    before_rank: int | None
    after_rank: int
    changed: bool


class WhatIfResponse(BaseModel):
    """Result of simulating profile attribute changes."""

    profile_id: uuid.UUID
    applied_overrides: dict[str, Any]
    deltas: list[WhatIfDeltaItem]
    recommendations: RecommendationBatchResponse
