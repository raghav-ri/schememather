"""Authentication, RBAC, token rotation, and DPDP privacy service logic."""

import logging
import uuid
from datetime import UTC, datetime

import jwt
from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decrypt_field,
    hash_password,
    hash_token,
    mask_identifier,
    verify_password,
)
from app.models import AuditLog, RefreshToken, User
from app.schemas.auth import (
    DataExportResponse,
    RegisterRequest,
    TokenResponse,
    UserResponse,
    UserUpdateRequest,
    normalize_phone,
)

logger = logging.getLogger("schemematch.auth")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _ensure_utc(dt: datetime) -> datetime:
    """Attach UTC tzinfo when reading naive datetimes from SQLite."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def register_user(db: Session, payload: RegisterRequest) -> User:
    """Create a new user account with Argon2id password hash and explicit DPDP consent."""
    conditions = []
    if payload.email:
        conditions.append(User.email == payload.email)
    if payload.phone:
        conditions.append(User.phone == payload.phone)

    existing = db.execute(select(User).where(or_(*conditions))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email or phone already exists",
        )

    now = _utc_now()
    user = User(
        email=payload.email,
        phone=payload.phone,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        preferred_language=payload.preferred_language,
        is_active=True,
        consent_at=now,
    )
    db.add(user)
    db.flush()

    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user_registered",
            entity_type="user",
            entity_id=str(user.id),
            details={"role": user.role},
        )
    )
    db.commit()
    db.refresh(user)
    logger.info("Registered user %s with role=%s", mask_identifier(user.email or user.phone), user.role)
    return user


def authenticate_user(db: Session, identifier: str, password: str) -> User:
    """Verify user credentials via email or phone."""
    cleaned = identifier.strip()
    if "@" in cleaned:
        lookup = cleaned.lower()
        user = db.execute(select(User).where(User.email == lookup)).scalar_one_or_none()
    else:
        try:
            normalized_phone = normalize_phone(cleaned)
        except ValueError:
            normalized_phone = cleaned
        user = db.execute(select(User).where(User.phone == normalized_phone)).scalar_one_or_none()

    if user is None or not verify_password(password, user.password_hash):
        logger.warning("Failed login attempt for %s", mask_identifier(cleaned))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )
    return user


def issue_tokens(db: Session, user: User) -> TokenResponse:
    """Issue a new JWT access token and persisted refresh token."""
    token_id = uuid.uuid4()
    access_token, expires_in = create_access_token(subject=str(user.id), role=user.role)
    refresh_token, refresh_expires_at = create_refresh_token(
        subject=str(user.id),
        role=user.role,
        token_id=str(token_id),
    )

    db_token = RefreshToken(
        id=token_id,
        user_id=user.id,
        token_hash=hash_token(refresh_token),
        expires_at=refresh_expires_at,
    )
    db.add(db_token)
    db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


def refresh_session(db: Session, refresh_token: str) -> TokenResponse:
    """Validate and rotate a refresh token, defending against token replay."""
    try:
        payload = jwt.decode(
            refresh_token,
            options={"verify_signature": False},
        )
        _ = payload
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        ) from exc

    from app.core.security import decode_token

    try:
        verified = decode_token(refresh_token, expected_type="refresh")
        user_id = uuid.UUID(verified["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        ) from exc

    token_digest = hash_token(refresh_token)
    stored = db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_digest)
    ).scalar_one_or_none()

    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token not recognized",
        )

    now = _utc_now()
    if stored.revoked_at is not None:
        # Possible token reuse attack: revoke all active sessions for this user.
        active_tokens = db.execute(
            select(RefreshToken).where(
                RefreshToken.user_id == stored.user_id,
                RefreshToken.revoked_at.is_(None),
            )
        ).scalars()
        for active in active_tokens:
            active.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has already been used or revoked",
        )

    if _ensure_utc(stored.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired",
        )

    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )

    stored.revoked_at = now
    db.flush()
    return issue_tokens(db, user)


def revoke_refresh_token(db: Session, refresh_token: str, user_id: uuid.UUID) -> None:
    """Revoke a user's refresh token on logout."""
    token_digest = hash_token(refresh_token)
    stored = db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_digest,
            RefreshToken.user_id == user_id,
        )
    ).scalar_one_or_none()
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = _utc_now()
        db.commit()


def update_current_user(db: Session, user: User, payload: UserUpdateRequest) -> User:
    """Update authenticated user's profile fields or password."""
    if payload.email is not None and payload.email != user.email:
        conflict = db.execute(
            select(User).where(User.email == payload.email, User.id != user.id)
        ).scalar_one_or_none()
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email is already in use",
            )
        user.email = payload.email

    if payload.phone is not None and payload.phone != user.phone:
        conflict = db.execute(
            select(User).where(User.phone == payload.phone, User.id != user.id)
        ).scalar_one_or_none()
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Phone number is already in use",
            )
        user.phone = payload.phone

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()

    if payload.preferred_language is not None:
        user.preferred_language = payload.preferred_language

    if payload.new_password is not None:
        if not payload.current_password or not verify_password(
            payload.current_password, user.password_hash
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect",
            )
        user.password_hash = hash_password(payload.new_password)

    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user_updated",
            entity_type="user",
            entity_id=str(user.id),
            details={"fields_updated": list(payload.model_dump(exclude_unset=True).keys())},
        )
    )
    db.commit()
    db.refresh(user)
    return user


def delete_user_account(db: Session, user: User) -> None:
    """Cascade-delete user account and all personal records (DPDP right to erasure)."""
    user_id_str = str(user.id)
    db.delete(user)
    db.flush()
    db.add(
        AuditLog(
            actor_user_id=None,
            action="user_deleted_cascade",
            entity_type="user",
            entity_id=user_id_str,
            details={"reason": "user_requested_erasure"},
        )
    )
    db.commit()


def export_user_data(db: Session, user: User) -> DataExportResponse:
    """Export all personal data belonging to the user (DPDP portability/access right)."""
    profiles_data = []
    for profile in user.profiles:
        sensitive_notes = None
        if profile.encrypted_sensitive_notes:
            sensitive_notes = decrypt_field(profile.encrypted_sensitive_notes)
        profiles_data.append(
            {
                "id": str(profile.id),
                "profile_name": profile.profile_name,
                "gender": profile.gender,
                "age": profile.age,
                "social_category": profile.social_category,
                "is_minority": profile.is_minority,
                "disability_status": profile.disability_status,
                "state": profile.state,
                "district": profile.district,
                "area_type": profile.area_type,
                "business_sector": profile.business_sector,
                "business_stage": profile.business_stage,
                "annual_turnover": profile.annual_turnover,
                "funding_need": profile.funding_need,
                "registration_status": profile.registration_status,
                "documents_held": profile.documents_held,
                "need_text": profile.need_text,
                "sensitive_notes": sensitive_notes,
                "consent_at": profile.consent_at.isoformat() if profile.consent_at else None,
                "created_at": profile.created_at.isoformat(),
            }
        )

    saved_data = [
        {
            "id": str(item.id),
            "scheme_id": str(item.scheme_id),
            "notes": item.notes,
            "created_at": item.created_at.isoformat(),
        }
        for item in user.saved_schemes
    ]

    recommendations_data = [
        {
            "id": str(rec.id),
            "scheme_id": str(rec.scheme_id),
            "eligibility_label": rec.eligibility_label,
            "rule_score": rec.rule_score,
            "final_score": rec.final_score,
            "created_at": rec.created_at.isoformat(),
        }
        for rec in user.recommendations
    ]

    feedback_data = [
        {
            "id": str(fb.id),
            "recommendation_id": str(fb.recommendation_id),
            "rating": fb.rating,
            "comment": fb.comment,
            "created_at": fb.created_at.isoformat(),
        }
        for fb in user.feedback_items
    ]

    return DataExportResponse(
        exported_at=_utc_now(),
        user=UserResponse.model_validate(user),
        profiles=profiles_data,
        saved_schemes=saved_data,
        recommendations=recommendations_data,
        feedback=feedback_data,
    )
