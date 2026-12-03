"""Authentication endpoints (/api/v1/auth/*)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new entrepreneur or helper account",
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Register with email or phone, capture DPDP consent, and return JWT tokens."""
    user = auth_service.register_user(db, payload)
    return auth_service.issue_tokens(db, user)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Log in with email or phone and password",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate an active user and issue access + refresh tokens."""
    user = auth_service.authenticate_user(db, payload.identifier, payload.password)
    return auth_service.issue_tokens(db, user)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate refresh token and obtain a fresh access token",
)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Validate and rotate refresh token."""
    return auth_service.refresh_session(db, payload.refresh_token)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a refresh token to end the session",
)
def logout(
    payload: LogoutRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Revoke the provided refresh token belonging to the authenticated user."""
    auth_service.revoke_refresh_token(db, payload.refresh_token, current_user.id)
