"""Scheme repository, eligibility criteria, documents, source chunks, and versioning models."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, PortableVector
from app.models.user import utc_now


class SchemeLevel(str, enum.Enum):
    """Administrative level of a government scheme."""

    CENTRAL = "central"
    STATE = "state"
    DISTRICT = "district"


class SchemeStatus(str, enum.Enum):
    """Lifecycle status of a scheme record."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    DRAFT = "draft"


class Scheme(Base):
    """Government scheme master record."""

    __tablename__ = "schemes"
    __table_args__ = (
        Index("ix_schemes_state_level_status", "state", "level", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    ministry: Mapped[str] = mapped_column(String(255), nullable=False, default="TO_VERIFY")
    level: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SchemeLevel.CENTRAL.value
    )
    state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    district: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sector_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    stage_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="TO_VERIFY")
    benefit_type: Mapped[str] = mapped_column(String(64), nullable=False, default="TO_VERIFY")
    benefit_amount: Mapped[str] = mapped_column(String(255), nullable=False, default="TO_VERIFY")
    benefit_amount_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    benefit_amount_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    application_mode: Mapped[str] = mapped_column(String(64), nullable=False, default="TO_VERIFY")
    application_steps: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    official_url: Mapped[str] = mapped_column(String(500), nullable=False, default="TO_VERIFY")
    last_verified: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SchemeStatus.ACTIVE.value
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    low_confidence_ocr: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    criteria: Mapped[list["EligibilityCriterion"]] = relationship(
        back_populates="scheme",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    documents_required: Mapped[list["DocumentRequired"]] = relationship(
        back_populates="scheme",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    source_documents: Mapped[list["SourceDocument"]] = relationship(
        back_populates="scheme",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    chunks: Mapped[list["SchemeChunk"]] = relationship(
        back_populates="scheme",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    versions: Mapped[list["SchemeVersion"]] = relationship(
        back_populates="scheme",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class EligibilityCriterion(Base):
    """Data-driven eligibility rule row evaluated deterministically by the rule engine."""

    __tablename__ = "eligibility_criteria"
    __table_args__ = (Index("ix_eligibility_criteria_scheme_id", "scheme_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scheme_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("schemes.id", ondelete="CASCADE"),
        nullable=False,
    )
    attribute: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    scheme: Mapped["Scheme"] = relationship(back_populates="criteria")


class DocumentRequired(Base):
    """Document checklist item required for a scheme."""

    __tablename__ = "documents_required"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scheme_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("schemes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_name: Mapped[str] = mapped_column(String(255), nullable=False)
    document_code: Mapped[str] = mapped_column(String(64), nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    scheme: Mapped["Scheme"] = relationship(back_populates="documents_required")


class SourceDocument(Base):
    """Official PDF, HTML page, or manual source attached to a scheme."""

    __tablename__ = "source_documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scheme_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("schemes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="pdf")
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    link_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ingestion_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    ingestion_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    scheme: Mapped["Scheme"] = relationship(back_populates="source_documents")
    chunks: Mapped[list["SchemeChunk"]] = relationship(
        back_populates="source_document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class SchemeChunk(Base):
    """Chunked official source text with vector embedding and citation metadata."""

    __tablename__ = "scheme_chunks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scheme_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("schemes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("source_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    page_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    embedding: Mapped[list[float] | None] = mapped_column(PortableVector(384), nullable=True)

    scheme: Mapped["Scheme"] = relationship(back_populates="chunks")
    source_document: Mapped["SourceDocument"] = relationship(back_populates="chunks")


class SchemeVersion(Base):
    """Immutable version snapshot recorded whenever a scheme is created or modified."""

    __tablename__ = "scheme_versions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scheme_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("schemes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    change_summary: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    scheme: Mapped["Scheme"] = relationship(back_populates="versions")
