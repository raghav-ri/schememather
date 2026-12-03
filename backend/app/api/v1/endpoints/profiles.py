"""Entrepreneur profile CRUD and NLP extraction endpoints (/api/v1/profiles/*)."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import User, UserRole
from app.schemas.profile import (
    ProfileCreate,
    ProfileExtractRequest,
    ProfileExtractResponse,
    ProfileResponse,
    ProfileUpdate,
)
from app.services import bulk_import_service, profile_service

router = APIRouter(prefix="/profiles", tags=["profiles"])


@router.post(
    "/extract",
    response_model=ProfileExtractResponse,
    summary="Extract structured profile fields and follow-up questions from free text (en/hi/pa)",
)
def extract_profile_endpoint(payload: ProfileExtractRequest) -> ProfileExtractResponse:
    """Parse English, Hindi, or Punjabi free text into structured fields with confidence."""
    return profile_service.extract_profile(payload)


@router.post(
    "/bulk-csv",
    response_model=dict[str, Any],
    status_code=status.HTTP_201_CREATED,
    summary="Bulk import entrepreneur profiles from CSV for helpers (with optional batch matching)",
)
async def bulk_import_csv(
    file: UploadFile = File(...),
    run_recommendations: bool = Query(default=True),
    current_user: User = Depends(require_roles(UserRole.HELPER, UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import multiple client profiles from CSV and optionally compute top matches."""
    return await bulk_import_service.import_profiles_csv(
        db,
        current_user,
        file,
        run_recommendations=run_recommendations,
    )


@router.get(
    "",
    response_model=list[ProfileResponse],
    summary="List entrepreneur profiles owned or managed by the current user",
)
def list_my_profiles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProfileResponse]:
    """Return user's profiles (or helper's managed client profiles)."""
    profiles = profile_service.list_profiles(db, current_user)
    return [profile_service.to_profile_response(p) for p in profiles]


@router.post(
    "",
    response_model=ProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an entrepreneur profile",
)
def create_my_profile(
    payload: ProfileCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Store a structured entrepreneur profile with DPDP consent."""
    profile = profile_service.create_profile(db, current_user, payload)
    return profile_service.to_profile_response(profile)


@router.get(
    "/{profile_id}",
    response_model=ProfileResponse,
    summary="Get an entrepreneur profile by ID",
)
def get_profile(
    profile_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Fetch a single entrepreneur profile enforcing owner/helper/admin access."""
    profile = profile_service.get_profile_or_404(db, current_user, profile_id)
    return profile_service.to_profile_response(profile)


@router.put(
    "/{profile_id}",
    response_model=ProfileResponse,
    summary="Update an entrepreneur profile",
)
def update_profile(
    profile_id: uuid.UUID,
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Update profile fields after confirmation or follow-up answers."""
    profile = profile_service.update_profile(db, current_user, profile_id, payload)
    return profile_service.to_profile_response(profile)


@router.delete(
    "/{profile_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an entrepreneur profile",
)
def delete_profile(
    profile_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete a profile owned or managed by the current user."""
    profile_service.delete_profile(db, current_user, profile_id)
