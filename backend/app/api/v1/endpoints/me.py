"""Self-service user profile and DPDP privacy endpoints (/api/v1/me)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.auth import DataExportResponse, UserResponse, UserUpdateRequest
from app.services import auth_service

router = APIRouter(tags=["me"])


@router.get("/me", response_model=UserResponse, summary="Get authenticated user details")
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return the authenticated user's account profile."""
    return UserResponse.model_validate(current_user)


@router.put("/me", response_model=UserResponse, summary="Update authenticated user details")
def update_me(
    payload: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Edit email, phone, full name, preferred language, or password."""
    updated = auth_service.update_current_user(db, current_user, payload)
    return UserResponse.model_validate(updated)


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete account and cascade all personal data (DPDP Act 2023)",
)
def delete_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Permanently delete the user account and cascade all owned records."""
    auth_service.delete_user_account(db, current_user)


@router.get(
    "/me/export",
    response_model=DataExportResponse,
    summary="Export all personal data (DPDP Act 2023)",
)
def export_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DataExportResponse:
    """Return a structured JSON export of all personal data held for the user."""
    return auth_service.export_user_data(db, current_user)
