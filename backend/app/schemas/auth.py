"""Pydantic v2 schemas for authentication, user profile, RBAC, and DPDP data export."""

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

PHONE_REGEX = re.compile(r"^\+?[1-9]\d{7,14}$")


def normalize_phone(value: str | None) -> str | None:
    """Normalize phone number by stripping spaces, dashes, and parentheses."""
    if value is None:
        return None
    cleaned = re.sub(r"[\s\-()]+", "", value.strip())
    if not cleaned:
        return None
    if len(cleaned) == 10 and cleaned[0] in "6789" and cleaned.isdigit():
        cleaned = f"+91{cleaned}"
    if not PHONE_REGEX.match(cleaned):
        raise ValueError("Invalid phone number format")
    return cleaned


class RegisterRequest(BaseModel):
    """Payload to register an entrepreneur or helper account."""

    email: EmailStr | None = None
    phone: str | None = None
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["entrepreneur", "helper"] = "entrepreneur"
    preferred_language: Literal["en", "hi", "pa"] = "en"
    consent_accepted: bool

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().lower() if value else None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return normalize_phone(value)

    @field_validator("consent_accepted")
    @classmethod
    def require_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit privacy consent (DPDP Act 2023) is required")
        return value

    @model_validator(mode="after")
    def require_email_or_phone(self) -> "RegisterRequest":
        if not self.email and not self.phone:
            raise ValueError("Either email or phone must be provided")
        return self


class LoginRequest(BaseModel):
    """Login request accepting either email or phone as identifier."""

    identifier: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    """Refresh token rotation request."""

    refresh_token: str = Field(min_length=16)


class LogoutRequest(BaseModel):
    """Logout request revoking the given refresh token."""

    refresh_token: str = Field(min_length=16)


class UserResponse(BaseModel):
    """Public user representation (never exposes password hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str | None
    phone: str | None
    full_name: str
    role: str
    preferred_language: str
    is_active: bool
    consent_at: datetime | None
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT access + refresh token pair returned on login/register/refresh."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class UserUpdateRequest(BaseModel):
    """Fields editable on the authenticated user's own account."""

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: EmailStr | None = None
    phone: str | None = None
    preferred_language: Literal["en", "hi", "pa"] | None = None
    current_password: str | None = Field(default=None, min_length=1, max_length=128)
    new_password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().lower() if value else None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return normalize_phone(value)

    @model_validator(mode="after")
    def validate_password_change(self) -> "UserUpdateRequest":
        if self.new_password and not self.current_password:
            raise ValueError("current_password is required when setting new_password")
        return self


class DataExportResponse(BaseModel):
    """DPDP Act 2023 personal data export bundle."""

    exported_at: datetime
    user: UserResponse
    profiles: list[dict[str, Any]]
    saved_schemes: list[dict[str, Any]]
    recommendations: list[dict[str, Any]]
    feedback: list[dict[str, Any]]
