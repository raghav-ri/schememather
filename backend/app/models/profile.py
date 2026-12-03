"""Entrepreneur profile ORM model."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.user import utc_now

if TYPE_CHECKING:
    from app.models.recommendation import Recommendation
    from app.models.user import User


class EntrepreneurProfile(Base):
    """Structured entrepreneur profile supporting guided form, NLP extraction, and helper mode."""

    __tablename__ = "entrepreneur_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_helper_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    profile_name: Mapped[str | None] = mapped_column(String(150), nullable=True)

    gender: Mapped[str | None] = mapped_column(String(32), nullable=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    social_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_minority: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    disability_status: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    district: Mapped[str | None] = mapped_column(String(64), nullable=True)
    area_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    business_sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    business_stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    annual_turnover: Mapped[float | None] = mapped_column(Float, nullable=True)
    funding_need: Mapped[float | None] = mapped_column(Float, nullable=True)
    registration_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    documents_held: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    need_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    preferred_language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    encrypted_sensitive_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped["User"] = relationship(
        back_populates="profiles", foreign_keys=[user_id]
    )
    recommendations: Mapped[list["Recommendation"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
