"""Pydantic v2 schemas for schemes, eligibility criteria, documents, sources, and admin ops."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_OPERATORS = {
    "==",
    "!=",
    "in",
    "not_in",
    ">=",
    "<=",
    "between",
    "exists",
    "contains",
}

OFFICIAL_DISCLAIMER = (
    "Final eligibility is decided by the issuing authority. "
    "Always verify current guidelines on the official scheme portal."
)


class EligibilityCriterionBase(BaseModel):
    """Data-driven eligibility criterion schema."""

    attribute: str = Field(min_length=1, max_length=64)
    operator: str = Field(min_length=1, max_length=32)
    value: Any
    is_mandatory: bool = True
    description: str | None = None

    @field_validator("operator")
    @classmethod
    def validate_operator(cls, value: str) -> str:
        if value not in ALLOWED_OPERATORS:
            raise ValueError(f"Unsupported operator '{value}'. Allowed: {sorted(ALLOWED_OPERATORS)}")
        return value


class EligibilityCriterionCreate(EligibilityCriterionBase):
    """Create payload for an eligibility criterion."""


class EligibilityCriterionUpdate(BaseModel):
    """Partial update payload for an eligibility criterion."""

    attribute: str | None = Field(default=None, min_length=1, max_length=64)
    operator: str | None = Field(default=None, min_length=1, max_length=32)
    value: Any = None
    is_mandatory: bool | None = None
    description: str | None = None

    @field_validator("operator")
    @classmethod
    def validate_operator(cls, value: str | None) -> str | None:
        if value is not None and value not in ALLOWED_OPERATORS:
            raise ValueError(f"Unsupported operator '{value}'. Allowed: {sorted(ALLOWED_OPERATORS)}")
        return value


class EligibilityCriterionResponse(EligibilityCriterionBase):
    """Serialized eligibility criterion."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_id: uuid.UUID
    created_at: datetime


class DocumentRequiredBase(BaseModel):
    """Required document schema."""

    document_name: str = Field(min_length=1, max_length=255)
    document_code: str = Field(min_length=1, max_length=64)
    is_mandatory: bool = True
    notes: str | None = None


class DocumentRequiredCreate(DocumentRequiredBase):
    """Create payload for a required document."""


class DocumentRequiredUpdate(BaseModel):
    """Partial update payload for a required document."""

    document_name: str | None = Field(default=None, min_length=1, max_length=255)
    document_code: str | None = Field(default=None, min_length=1, max_length=64)
    is_mandatory: bool | None = None
    notes: str | None = None


class DocumentRequiredResponse(DocumentRequiredBase):
    """Serialized required document."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_id: uuid.UUID


class SourceDocumentResponse(BaseModel):
    """Serialized official source document record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_id: uuid.UUID
    title: str
    source_type: str
    source_url: str | None
    file_path: str | None
    content_hash: str | None
    ocr_confidence: float | None
    fetched_at: datetime | None
    last_checked_at: datetime | None
    link_status_code: int | None
    ingestion_status: str
    ingestion_error: str | None


class SourceUrlCreate(BaseModel):
    """Register a source URL for a scheme."""

    scheme_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    source_url: str = Field(min_length=8, max_length=500)
    source_type: Literal["html", "pdf"] = "html"


class SchemeBase(BaseModel):
    """Core scheme fields shared across create/response."""

    code: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=255)
    ministry: str = Field(default="TO_VERIFY", min_length=1, max_length=255)
    level: Literal["central", "state", "district"] = "central"
    state: str | None = Field(default=None, max_length=64)
    district: str | None = Field(default=None, max_length=64)
    sector_tags: list[str] = Field(default_factory=list)
    stage_tags: list[str] = Field(default_factory=list)
    description: str = Field(default="TO_VERIFY", min_length=1)
    benefit_type: str = Field(default="TO_VERIFY", min_length=1, max_length=64)
    benefit_amount: str = Field(default="TO_VERIFY", min_length=1, max_length=255)
    benefit_amount_min: float | None = Field(default=None, ge=0)
    benefit_amount_max: float | None = Field(default=None, ge=0)
    application_mode: str = Field(default="TO_VERIFY", min_length=1, max_length=64)
    application_steps: list[str] = Field(default_factory=list)
    official_url: str = Field(default="TO_VERIFY", min_length=1, max_length=500)
    last_verified: datetime | None = None
    status: Literal["active", "inactive", "draft"] = "active"
    needs_review: bool = False
    low_confidence_ocr: bool = False


class SchemeCreate(SchemeBase):
    """Create a scheme with optional nested criteria and required documents."""

    criteria: list[EligibilityCriterionCreate] = Field(default_factory=list)
    documents_required: list[DocumentRequiredCreate] = Field(default_factory=list)
    change_summary: str | None = "Initial scheme creation"


class SchemeUpdate(BaseModel):
    """Update mutable scheme fields (creates a new immutable SchemeVersion)."""

    name: str | None = Field(default=None, min_length=2, max_length=255)
    ministry: str | None = Field(default=None, min_length=1, max_length=255)
    level: Literal["central", "state", "district"] | None = None
    state: str | None = Field(default=None, max_length=64)
    district: str | None = Field(default=None, max_length=64)
    sector_tags: list[str] | None = None
    stage_tags: list[str] | None = None
    description: str | None = Field(default=None, min_length=1)
    benefit_type: str | None = Field(default=None, min_length=1, max_length=64)
    benefit_amount: str | None = Field(default=None, min_length=1, max_length=255)
    benefit_amount_min: float | None = Field(default=None, ge=0)
    benefit_amount_max: float | None = Field(default=None, ge=0)
    application_mode: str | None = Field(default=None, min_length=1, max_length=64)
    application_steps: list[str] | None = None
    official_url: str | None = Field(default=None, min_length=1, max_length=500)
    last_verified: datetime | None = None
    status: Literal["active", "inactive", "draft"] | None = None
    needs_review: bool | None = None
    low_confidence_ocr: bool | None = None
    change_summary: str | None = "Admin update"


class SchemeSummaryResponse(BaseModel):
    """Lightweight scheme listing response with TO_VERIFY highlight indicators."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    ministry: str
    level: str
    state: str | None
    district: str | None
    sector_tags: list[str]
    stage_tags: list[str]
    description: str
    benefit_type: str
    benefit_amount: str
    benefit_amount_min: float | None
    benefit_amount_max: float | None
    application_mode: str
    official_url: str
    last_verified: datetime | None
    status: str
    version: int
    needs_review: bool
    low_confidence_ocr: bool
    to_verify_fields: list[str] = Field(default_factory=list)
    disclaimer: str = OFFICIAL_DISCLAIMER


class SchemeDetailResponse(SchemeSummaryResponse):
    """Full scheme detail including criteria, required documents, steps, and sources."""

    application_steps: list[str] = Field(default_factory=list)
    criteria: list[EligibilityCriterionResponse] = Field(default_factory=list)
    documents_required: list[DocumentRequiredResponse] = Field(default_factory=list)
    source_documents: list[SourceDocumentResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class SchemeVersionResponse(BaseModel):
    """Serialized historical version snapshot of a scheme."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_id: uuid.UUID
    version: int
    snapshot: dict[str, Any]
    changed_by: uuid.UUID | None
    change_summary: str | None
    created_at: datetime


class ReviewQueueItem(BaseModel):
    """Scheme flagged for admin verification due to TO_VERIFY fields, stale date, or OCR."""

    scheme_id: uuid.UUID
    code: str
    name: str
    status: str
    last_verified: datetime | None
    needs_review: bool
    low_confidence_ocr: bool
    to_verify_fields: list[str]
    reasons: list[str]


class LinkCheckResult(BaseModel):
    """Result of checking an official or source document URL."""

    target_type: Literal["scheme", "source_document"]
    target_id: uuid.UUID
    url: str
    status_code: int | None
    ok: bool
    error: str | None = None
