"""Security utilities: password hashing, JWT tokens, field-level encryption, and PII masking."""

import base64
import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def hash_token(token: str) -> str:
    """Compute a deterministic SHA-256 hex digest for storing refresh tokens safely."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(
    subject: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token and return (token, expires_in_seconds)."""
    settings = get_settings()
    delta = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    now = datetime.now(UTC)
    expire = now + delta
    payload = {
        "sub": subject,
        "role": role,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, int(delta.total_seconds())


def create_refresh_token(
    subject: str,
    role: str,
    token_id: str,
    expires_delta: timedelta | None = None,
) -> tuple[str, datetime]:
    """Create a signed JWT refresh token and return (token, expires_at)."""
    settings = get_settings()
    delta = expires_delta or timedelta(days=settings.refresh_token_expire_days)
    now = datetime.now(UTC)
    expire = now + delta
    payload = {
        "sub": subject,
        "role": role,
        "type": "refresh",
        "jti": token_id,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, expire


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    """Decode and validate a JWT token, optionally enforcing its token type."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    if expected_type and payload.get("type") != expected_type:
        raise jwt.InvalidTokenError(f"Expected token type '{expected_type}'")
    return payload


def _get_fernet() -> Fernet:
    """Return a Fernet instance configured from FIELD_ENCRYPTION_KEY or derived from JWT secret."""
    settings = get_settings()
    if settings.field_encryption_key:
        key_bytes = settings.field_encryption_key.encode("utf-8")
    else:
        digest = hashlib.sha256(settings.jwt_secret_key.encode("utf-8")).digest()
        key_bytes = base64.urlsafe_b64encode(digest)
    return Fernet(key_bytes)


def encrypt_field(plaintext: str | None) -> str | None:
    """Encrypt a sensitive field value at rest using Fernet."""
    if plaintext is None or plaintext == "":
        return None
    token = _get_fernet().encrypt(plaintext.encode("utf-8"))
    return token.decode("utf-8")


def decrypt_field(ciphertext: str | None) -> str | None:
    """Decrypt a sensitive field value stored at rest."""
    if ciphertext is None or ciphertext == "":
        return None
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored field") from exc


def mask_identifier(value: str | None) -> str:
    """Mask email or phone identifiers so no PII is written to logs."""
    if not value:
        return "<none>"
    if "@" in value:
        local, domain = value.split("@", 1)
        prefix = local[:1] if local else "*"
        return f"{prefix}***@{domain}"
    if len(value) >= 4:
        return f"***{value[-4:]}"
    return "***"
