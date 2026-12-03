"""Integration tests for FR1 Auth, RBAC, session expiry/rotation, and DPDP privacy controls."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import encrypt_field, hash_password
from app.models import EntrepreneurProfile, RefreshToken, SavedScheme, Scheme, User, UserRole


def test_health_endpoints(client: TestClient) -> None:
    root_res = client.get("/health")
    assert root_res.status_code == 200
    assert root_res.json() == {"status": "ok"}

    api_res = client.get("/api/v1/health")
    assert api_res.status_code == 200
    assert api_res.json() == {"status": "ok", "database": "connected"}


def test_register_requires_dpdp_consent_and_blocks_admin_role(client: TestClient) -> None:
    no_consent = client.post(
        "/api/v1/auth/register",
        json={
            "email": "asha@example.com",
            "full_name": "Asha Devi",
            "password": "Password@123",
            "consent_accepted": False,
        },
    )
    assert no_consent.status_code == 422

    admin_attempt = client.post(
        "/api/v1/auth/register",
        json={
            "email": "attacker@example.com",
            "full_name": "Not Allowed",
            "password": "Password@123",
            "role": "admin",
            "consent_accepted": True,
        },
    )
    assert admin_attempt.status_code == 422


def test_register_login_email_and_phone_and_profile_edit(client: TestClient) -> None:
    reg_email = client.post(
        "/api/v1/auth/register",
        json={
            "email": "harpreet@example.com",
            "full_name": "Harpreet Kaur",
            "password": "Password@123",
            "role": "entrepreneur",
            "preferred_language": "pa",
            "consent_accepted": True,
        },
    )
    assert reg_email.status_code == 201
    data = reg_email.json()
    assert data["user"]["email"] == "harpreet@example.com"
    assert data["user"]["role"] == "entrepreneur"
    assert data["user"]["consent_at"] is not None
    assert "password_hash" not in data["user"]

    # Duplicate email blocked
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "email": "harpreet@example.com",
            "full_name": "Harpreet Kaur",
            "password": "Password@123",
            "consent_accepted": True,
        },
    )
    assert dup.status_code == 409

    # Register via 10-digit Indian phone number (normalized to +91...)
    reg_phone = client.post(
        "/api/v1/auth/register",
        json={
            "phone": "9876543210",
            "full_name": "Ramesh Kumar",
            "password": "Password@123",
            "role": "helper",
            "preferred_language": "hi",
            "consent_accepted": True,
        },
    )
    assert reg_phone.status_code == 201
    assert reg_phone.json()["user"]["phone"] == "+919876543210"

    # Login via phone
    login_res = client.post(
        "/api/v1/auth/login",
        json={"identifier": "9876543210", "password": "Password@123"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    # Update /me
    upd = client.put(
        "/api/v1/me",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "full_name": "Ramesh Kumar Sharma",
            "preferred_language": "en",
            "current_password": "Password@123",
            "new_password": "NewPassword@456",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Ramesh Kumar Sharma"

    # Old password fails, new password succeeds
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "+919876543210", "password": "Password@123"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "+919876543210", "password": "NewPassword@456"},
    )
    assert good_login.status_code == 200


def test_refresh_rotation_replay_protection_and_logout(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "meera@example.com",
            "full_name": "Meera",
            "password": "Password@123",
            "consent_accepted": True,
        },
    )
    assert reg.status_code == 201
    first_refresh = reg.json()["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert rotated.status_code == 200
    second_refresh = rotated.json()["refresh_token"]
    second_access = rotated.json()["access_token"]
    assert second_refresh != first_refresh

    # Replaying first_refresh fails AND revokes second_refresh as security measure
    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert replay.status_code == 401

    revoked_second = client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert revoked_second.status_code == 401

    # Fresh login + logout revokes refresh token
    login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "meera@example.com", "password": "Password@123"},
    )
    assert login.status_code == 200
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {second_access}"},
        json={"refresh_token": login.json()["refresh_token"]},
    )
    assert logout.status_code == 204
    after_logout = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login.json()["refresh_token"]},
    )
    assert after_logout.status_code == 401


def test_rbac_enforcement(client: TestClient, db_session: Session) -> None:
    # Unauthenticated
    assert client.get("/api/v1/admin/status").status_code == 401

    # Entrepreneur blocked from admin endpoint
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "user@example.com",
            "full_name": "Entrepreneur User",
            "password": "Password@123",
            "consent_accepted": True,
        },
    )
    user_token = reg.json()["access_token"]
    assert (
        client.get(
            "/api/v1/admin/status",
            headers={"Authorization": f"Bearer {user_token}"},
        ).status_code
        == 403
    )

    # Seeded admin allowed
    admin_user = User(
        email="admin@schemematch.local",
        full_name="System Admin",
        password_hash=hash_password("AdminPass@123"),
        role=UserRole.ADMIN.value,
        consent_at=datetime.now(UTC),
    )
    db_session.add(admin_user)
    db_session.commit()

    admin_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admin@schemematch.local", "password": "AdminPass@123"},
    )
    assert admin_login.status_code == 200
    admin_token = admin_login.json()["access_token"]
    admin_res = client.get(
        "/api/v1/admin/status",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_res.status_code == 200
    assert admin_res.json()["role"] == "admin"


def test_dpdp_export_and_cascade_delete(client: TestClient, db_session: Session) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "privacy@example.com",
            "full_name": "Priya Singh",
            "password": "Password@123",
            "consent_accepted": True,
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    user_id = reg.json()["user"]["id"]

    user = db_session.execute(select(User).where(User.email == "privacy@example.com")).scalar_one()
    scheme = Scheme(code="TEST-PMEGP", name="Test Scheme")
    db_session.add(scheme)
    db_session.flush()

    profile = EntrepreneurProfile(
        user_id=user.id,
        gender="female",
        state="Punjab",
        encrypted_sensitive_notes=encrypt_field("Sensitive household note"),
        consent_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    saved = SavedScheme(user_id=user.id, scheme_id=scheme.id, notes="Compare later")
    db_session.add_all([profile, saved])
    db_session.commit()

    # Export personal data
    export_res = client.get(
        "/api/v1/me/export",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert export_res.status_code == 200
    exported = export_res.json()
    assert exported["user"]["id"] == user_id
    assert len(exported["profiles"]) == 1
    assert exported["profiles"][0]["sensitive_notes"] == "Sensitive household note"
    assert len(exported["saved_schemes"]) == 1

    # Cascade delete /me
    del_res = client.delete("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert del_res.status_code == 204

    assert client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert db_session.execute(select(EntrepreneurProfile)).scalars().all() == []
    assert db_session.execute(select(SavedScheme)).scalars().all() == []
    assert db_session.execute(select(RefreshToken)).scalars().all() == []
