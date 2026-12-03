"""Entrepreneur profile CRUD, helper multi-profile RBAC, and NLP extraction service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.security import decrypt_field, encrypt_field
from app.models import AuditLog, EntrepreneurProfile, User, UserRole
from app.schemas.profile import (
    ExtractedFieldSchema,
    FollowUpQuestionSchema,
    ProfileCreate,
    ProfileExtractRequest,
    ProfileExtractResponse,
    ProfileResponse,
    ProfileUpdate,
)
from ml.extractor import (
    FOLLOWUP_PROMPTS,
    MANDATORY_PROFILE_FIELDS,
    SECTOR_KEYWORDS,
    extract_profile_from_text,
)
from ml.prompt_guard import sanitize_untrusted_text


def _utc_now() -> datetime:
    return datetime.now(UTC)


def compute_missing_mandatory_fields(profile: EntrepreneurProfile) -> list[str]:
    """Return mandatory profile fields that are still unset on an EntrepreneurProfile."""
    missing: list[str] = []
    for field_name in MANDATORY_PROFILE_FIELDS:
        if getattr(profile, field_name, None) is None:
            missing.append(field_name)
    return missing


def to_profile_response(profile: EntrepreneurProfile) -> ProfileResponse:
    """Serialize EntrepreneurProfile ORM object, decrypting sensitive notes for authorized owner."""
    resp = ProfileResponse.model_validate(profile)
    if profile.encrypted_sensitive_notes:
        resp.sensitive_notes = decrypt_field(profile.encrypted_sensitive_notes)
    resp.missing_mandatory_fields = compute_missing_mandatory_fields(profile)
    return resp


def _ensure_profile_access(current_user: User, profile: EntrepreneurProfile) -> None:
    if current_user.role == UserRole.ADMIN.value:
        return
    if profile.user_id == current_user.id:
        return
    if (
        current_user.role == UserRole.HELPER.value
        and profile.created_by_helper_id == current_user.id
    ):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have access to this profile",
    )


def list_profiles(db: Session, current_user: User) -> list[EntrepreneurProfile]:
    """List profiles owned by the user or managed by a helper."""
    if current_user.role == UserRole.ADMIN.value:
        stmt = select(EntrepreneurProfile).where(EntrepreneurProfile.is_synthetic.is_(False))
    elif current_user.role == UserRole.HELPER.value:
        stmt = select(EntrepreneurProfile).where(
            or_(
                EntrepreneurProfile.user_id == current_user.id,
                EntrepreneurProfile.created_by_helper_id == current_user.id,
            )
        )
    else:
        stmt = select(EntrepreneurProfile).where(EntrepreneurProfile.user_id == current_user.id)

    stmt = stmt.order_by(EntrepreneurProfile.updated_at.desc())
    return list(db.execute(stmt).scalars().all())


def get_profile_or_404(
    db: Session,
    current_user: User,
    profile_id: uuid.UUID,
) -> EntrepreneurProfile:
    """Fetch a profile by ID and enforce owner/helper/admin RBAC."""
    profile = db.execute(
        select(EntrepreneurProfile).where(EntrepreneurProfile.id == profile_id)
    ).scalar_one_or_none()
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    _ensure_profile_access(current_user, profile)
    return profile


def create_profile(
    db: Session,
    current_user: User,
    payload: ProfileCreate,
) -> EntrepreneurProfile:
    """Create a structured entrepreneur profile with DPDP consent and encrypted notes."""
    if not payload.consent_accepted and current_user.consent_at is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit DPDP consent is required before storing a profile",
        )

    need_text = (
        sanitize_untrusted_text(payload.need_text).sanitized_text if payload.need_text else None
    )
    helper_id = (
        current_user.id
        if (current_user.role == UserRole.HELPER.value or payload.is_helper_managed)
        else None
    )

    profile = EntrepreneurProfile(
        user_id=current_user.id,
        created_by_helper_id=helper_id,
        profile_name=payload.profile_name.strip() if payload.profile_name else None,
        gender=payload.gender,
        age=payload.age,
        social_category=payload.social_category,
        is_minority=payload.is_minority,
        disability_status=payload.disability_status,
        state=payload.state,
        district=payload.district,
        area_type=payload.area_type,
        business_sector=payload.business_sector,
        business_stage=payload.business_stage,
        annual_turnover=payload.annual_turnover,
        funding_need=payload.funding_need,
        registration_status=payload.registration_status,
        documents_held=sorted(set(payload.documents_held)),
        need_text=need_text,
        preferred_language=payload.preferred_language,
        encrypted_sensitive_notes=encrypt_field(payload.sensitive_notes),
        extraction_metadata=payload.extraction_metadata,
        consent_at=_utc_now(),
        is_synthetic=False,
    )
    db.add(profile)
    db.flush()
    db.add(
        AuditLog(
            actor_user_id=current_user.id,
            action="profile_created",
            entity_type="entrepreneur_profile",
            entity_id=str(profile.id),
            details={"helper_managed": helper_id is not None},
        )
    )
    db.commit()
    db.refresh(profile)
    return profile


def update_profile(
    db: Session,
    current_user: User,
    profile_id: uuid.UUID,
    payload: ProfileUpdate,
) -> EntrepreneurProfile:
    """Update an entrepreneur profile after verifying access."""
    profile = get_profile_or_404(db, current_user, profile_id)
    updates = payload.model_dump(exclude_unset=True)

    if "sensitive_notes" in updates:
        notes = updates.pop("sensitive_notes")
        profile.encrypted_sensitive_notes = encrypt_field(notes)
    if "need_text" in updates and updates["need_text"] is not None:
        updates["need_text"] = sanitize_untrusted_text(updates["need_text"]).sanitized_text
    if "documents_held" in updates and updates["documents_held"] is not None:
        updates["documents_held"] = sorted(set(updates["documents_held"]))

    for field_name, field_value in updates.items():
        setattr(profile, field_name, field_value)

    db.commit()
    db.refresh(profile)
    return profile


def delete_profile(
    db: Session,
    current_user: User,
    profile_id: uuid.UUID,
) -> None:
    """Delete an entrepreneur profile owned or managed by the user."""
    profile = get_profile_or_404(db, current_user, profile_id)
    db.delete(profile)
    db.commit()


def extract_profile(payload: ProfileExtractRequest) -> ProfileExtractResponse:
    """Run multilingual NLP extraction and compute follow-up questions for missing fields."""
    raw = extract_profile_from_text(
        payload.text,
        preferred_language=payload.preferred_language,
    )
    merged = dict(payload.existing_profile or {})
    merged.update(raw.extracted_profile)

    lang = raw.detected_language
    prompts = FOLLOWUP_PROMPTS.get(lang, FOLLOWUP_PROMPTS["en"])
    options_map = {
        "gender": ["female", "male", "non_binary"],
        "social_category": ["SC", "ST", "OBC", "General", "EWS"],
        "business_sector": list(SECTOR_KEYWORDS.keys()),
        "business_stage": ["idea", "early_stage", "growing", "micro_existing"],
    }
    missing = [f for f in MANDATORY_PROFILE_FIELDS if merged.get(f) is None]
    follow_ups = [
        FollowUpQuestionSchema(
            field=f,
            question=prompts.get(f, f"Please provide {f}"),
            options=options_map.get(f, []),
        )
        for f in missing
    ]

    return ProfileExtractResponse(
        detected_language=lang,
        extracted_profile=raw.extracted_profile,
        field_confidences={
            k: ExtractedFieldSchema(
                field=v.field,
                value=v.value,
                confidence=v.confidence,
                evidence=v.evidence,
            )
            for k, v in raw.field_confidences.items()
        },
        follow_up_questions=follow_ups,
        missing_mandatory_fields=missing,
        needs_confirmation=raw.needs_confirmation,
        prompt_injection_detected=raw.prompt_injection_detected,
    )
