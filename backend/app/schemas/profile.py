"""Pydantic v2 schemas for entrepreneur profiles and multilingual NLP extraction."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ProfileBase(BaseModel):
    """Structured entrepreneur profile fields (guided form + extracted fields)."""

    profile_name: str | None = Field(default=None, max_length=150)
    gender: Literal["female", "male", "non_binary"] | None = None
    age: int | None = Field(default=None, ge=14, le=100)
    social_category: Literal["SC", "ST", "OBC", "General", "EWS"] | None = None
    is_minority: bool | None = None
    disability_status: bool | None = None
    state: str | None = Field(default=None, max_length=64)
    district: str | None = Field(default=None, max_length=64)
    area_type: Literal["rural", "urban", "semi_urban"] | None = None
    business_sector: str | None = Field(default=None, max_length=64)
    business_stage: Literal["idea", "early_stage", "growing", "micro_existing"] | None = None
    annual_turnover: float | None = Field(default=None, ge=0)
    funding_need: float | None = Field(default=None, ge=0)
    registration_status: str | None = Field(default=None, max_length=64)
    documents_held: list[str] = Field(default_factory=list)
    need_text: str | None = Field(default=None, max_length=1000)
    preferred_language: Literal["en", "hi", "pa"] = "en"


class ProfileCreate(ProfileBase):
    """Create an entrepreneur profile (supports helper-managed profiles and DPDP consent)."""

    sensitive_notes: str | None = Field(default=None, max_length=1000)
    extraction_metadata: dict[str, Any] | None = None
    consent_accepted: bool = True
    is_helper_managed: bool = False


class ProfileUpdate(BaseModel):
    """Update an existing entrepreneur profile."""

    profile_name: str | None = Field(default=None, max_length=150)
    gender: Literal["female", "male", "non_binary"] | None = None
    age: int | None = Field(default=None, ge=14, le=100)
    social_category: Literal["SC", "ST", "OBC", "General", "EWS"] | None = None
    is_minority: bool | None = None
    disability_status: bool | None = None
    state: str | None = Field(default=None, max_length=64)
    district: str | None = Field(default=None, max_length=64)
    area_type: Literal["rural", "urban", "semi_urban"] | None = None
    business_sector: str | None = Field(default=None, max_length=64)
    business_stage: Literal["idea", "early_stage", "growing", "micro_existing"] | None = None
    annual_turnover: float | None = Field(default=None, ge=0)
    funding_need: float | None = Field(default=None, ge=0)
    registration_status: str | None = Field(default=None, max_length=64)
    documents_held: list[str] | None = None
    need_text: str | None = Field(default=None, max_length=1000)
    preferred_language: Literal["en", "hi", "pa"] | None = None
    sensitive_notes: str | None = Field(default=None, max_length=1000)
    extraction_metadata: dict[str, Any] | None = None


class ProfileResponse(ProfileBase):
    """Serialized entrepreneur profile with follow-up completeness info."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    created_by_helper_id: uuid.UUID | None
    sensitive_notes: str | None = None
    extraction_metadata: dict[str, Any] | None = None
    consent_at: datetime | None
    is_synthetic: bool
    missing_mandatory_fields: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ProfileExtractRequest(BaseModel):
    """Free-text profile extraction request (max 1000 chars per FR2)."""

    text: str = Field(min_length=3, max_length=1000)
    preferred_language: Literal["en", "hi", "pa"] | None = None
    existing_profile: dict[str, Any] | None = None


class ExtractedFieldSchema(BaseModel):
    """Extracted attribute with confidence score and supporting text evidence."""

    field: str
    value: Any
    confidence: float
    evidence: str


class FollowUpQuestionSchema(BaseModel):
    """Follow-up question for a missing mandatory field."""

    field: str
    question: str
    options: list[str] = Field(default_factory=list)


class ProfileExtractResponse(BaseModel):
    """Response returned for user confirmation before saving/recommending."""

    detected_language: str
    extracted_profile: dict[str, Any]
    field_confidences: dict[str, ExtractedFieldSchema]
    follow_up_questions: list[FollowUpQuestionSchema]
    missing_mandatory_fields: list[str]
    needs_confirmation: bool
    prompt_injection_detected: bool
