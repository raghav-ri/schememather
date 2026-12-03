"""Unit tests for password hashing, JWT tokens, field encryption, and PII masking."""

import logging
import uuid
from datetime import timedelta

import jwt
import pytest

from app.core.logging import PiiRedactingFilter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    decrypt_field,
    encrypt_field,
    hash_password,
    hash_token,
    mask_identifier,
    verify_password,
)


def test_argon2_password_hashing() -> None:
    hashed = hash_password("StrongPass@123")
    assert hashed.startswith("$argon2")
    assert verify_password("StrongPass@123", hashed) is True
    assert verify_password("WrongPass@123", hashed) is False


def test_jwt_access_and_refresh_tokens() -> None:
    user_id = str(uuid.uuid4())
    access, expires_in = create_access_token(user_id, "entrepreneur")
    assert expires_in > 0

    payload = decode_token(access, expected_type="access")
    assert payload["sub"] == user_id
    assert payload["role"] == "entrepreneur"

    with pytest.raises(jwt.InvalidTokenError):
        decode_token(access, expected_type="refresh")

    refresh, _ = create_refresh_token(user_id, "entrepreneur", str(uuid.uuid4()))
    refresh_payload = decode_token(refresh, expected_type="refresh")
    assert refresh_payload["sub"] == user_id


def test_expired_jwt_rejected() -> None:
    expired, _ = create_access_token(
        str(uuid.uuid4()),
        "entrepreneur",
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(expired, expected_type="access")


def test_field_encryption_at_rest() -> None:
    secret_note = "Applicant has verbal loan inquiry from local bank."
    encrypted = encrypt_field(secret_note)
    assert encrypted is not None
    assert encrypted != secret_note
    assert decrypt_field(encrypted) == secret_note
    assert encrypt_field(None) is None
    assert decrypt_field(None) is None


def test_token_hash_and_pii_redaction() -> None:
    digest = hash_token("sample-refresh-token")
    assert len(digest) == 64
    assert mask_identifier("simran@example.com") == "s***@example.com"
    assert mask_identifier("+919876543210") == "***3210"

    flt = PiiRedactingFilter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="User simran@example.com phone 9876543210 logged in",
        args=(),
        exc_info=None,
    )
    assert flt.filter(record)
    assert "simran@example.com" not in record.msg
    assert "9876543210" not in record.msg
    assert "[REDACTED_EMAIL]" in record.msg
    assert "[REDACTED_PHONE]" in record.msg
