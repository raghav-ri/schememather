"""Integration and unit tests for Phase 2: Scheme repository, admin CRUD, review queue, link checker, and seed loader."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import AuditLog, Notification, SavedScheme, Scheme, User, UserRole
from app.scripts.seed import (
    DEFAULT_SYNTHETIC_PATH,
    DEFAULT_TEMPLATE_PATH,
    load_pilot_schemes,
    load_synthetic_profiles,
)
from app.services.scheme_service import check_scheme_links


def _create_user_and_login(
    client: TestClient,
    db_session: Session,
    *,
    email: str,
    role: UserRole,
) -> tuple[User, str]:
    user = User(
        email=email,
        full_name=f"Test {role.value}",
        password_hash=hash_password("StrongPass@123"),
        role=role.value,
        consent_at=datetime.now(UTC),
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    res = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "StrongPass@123"},
    )
    assert res.status_code == 200
    return user, res.json()["access_token"]


def test_admin_scheme_crud_versioning_deactivate_and_alerts(
    client: TestClient,
    db_session: Session,
) -> None:
    entrepreneur, user_token = _create_user_and_login(
        client, db_session, email="ent@example.com", role=UserRole.ENTREPRENEUR
    )
    _, admin_token = _create_user_and_login(
        client, db_session, email="admin@example.com", role=UserRole.ADMIN
    )

    # Entrepreneur blocked from creating schemes
    forbidden = client.post(
        "/api/v1/admin/schemes",
        headers={"Authorization": f"Bearer {user_token}"},
        json={"code": "BLOCKED", "name": "Blocked Scheme"},
    )
    assert forbidden.status_code == 403

    # Admin creates scheme with nested criterion and required document
    create_res = client.post(
        "/api/v1/admin/schemes",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "code": "PUNJAB_TEST_01",
            "name": "Punjab Micro Enterprise Support",
            "ministry": "Department of Industries & Commerce, Punjab",
            "level": "state",
            "state": "Punjab",
            "sector_tags": ["manufacturing", "food_processing"],
            "stage_tags": ["early_stage"],
            "description": "Capital subsidy support for micro units in Punjab.",
            "benefit_type": "subsidy",
            "benefit_amount": "Up to Rs 5,00,000",
            "benefit_amount_min": 50000,
            "benefit_amount_max": 500000,
            "application_mode": "online",
            "application_steps": ["Register on portal", "Upload DPR"],
            "official_url": "https://investpunjab.gov.in",
            "last_verified": datetime.now(UTC).isoformat(),
            "criteria": [
                {
                    "attribute": "state",
                    "operator": "==",
                    "value": "Punjab",
                    "is_mandatory": True,
                    "description": "Enterprise must be in Punjab",
                }
            ],
            "documents_required": [
                {
                    "document_name": "Aadhaar Card",
                    "document_code": "aadhaar",
                    "is_mandatory": True,
                }
            ],
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    scheme_id = created["id"]
    assert created["version"] == 1
    assert created["to_verify_fields"] == []

    # User shortlists the scheme
    db_session.add(SavedScheme(user_id=entrepreneur.id, scheme_id=Scheme.__table__.c.id.type.python_type(scheme_id)))
    db_session.commit()

    # Update scheme -> bumps version and notifies saved user
    upd_res = client.put(
        f"/api/v1/admin/schemes/{scheme_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"benefit_amount": "Up to Rs 6,00,000", "change_summary": "Updated cap"},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["version"] == 2

    alerts = db_session.execute(
        select(Notification).where(Notification.user_id == entrepreneur.id)
    ).scalars().all()
    assert len(alerts) == 1
    assert "updated" in alerts[0].title.lower()

    # Delete is disallowed (405)
    del_res = client.delete(
        f"/api/v1/admin/schemes/{scheme_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert del_res.status_code == 405

    # Deactivate scheme -> excluded from public endpoints + notifies saved user
    deact_res = client.post(
        f"/api/v1/admin/schemes/{scheme_id}/deactivate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"reason": "Closed for FY"},
    )
    assert deact_res.status_code == 200
    assert deact_res.json()["status"] == "inactive"
    assert deact_res.json()["version"] == 3

    assert client.get(f"/api/v1/schemes/{scheme_id}").status_code == 404
    assert client.get("/api/v1/schemes").json() == []

    # Reactivate -> visible publicly again
    act_res = client.post(
        f"/api/v1/admin/schemes/{scheme_id}/activate",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert act_res.status_code == 200
    assert client.get(f"/api/v1/schemes/{scheme_id}").status_code == 200

    # Check version history
    versions_res = client.get(
        f"/api/v1/admin/schemes/{scheme_id}/versions",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert versions_res.status_code == 200
    assert [v["version"] for v in versions_res.json()] == [4, 3, 2, 1]


def test_criteria_documents_sources_and_public_filters(
    client: TestClient,
    db_session: Session,
) -> None:
    _, admin_token = _create_user_and_login(
        client, db_session, email="admin2@example.com", role=UserRole.ADMIN
    )
    headers = {"Authorization": f"Bearer {admin_token}"}

    s1 = client.post(
        "/api/v1/admin/schemes",
        headers=headers,
        json={
            "code": "CENT_01",
            "name": "Central Artisan Credit",
            "level": "central",
            "sector_tags": ["handicrafts_artisan"],
            "benefit_type": "loan",
        },
    ).json()
    s2 = client.post(
        "/api/v1/admin/schemes",
        headers=headers,
        json={
            "code": "PB_01",
            "name": "Punjab Dairy Grant",
            "level": "state",
            "state": "Punjab",
            "sector_tags": ["agri_allied"],
            "benefit_type": "grant",
        },
    ).json()

    # Add, update, delete criterion via flat and nested endpoints
    crit = client.post(
        "/api/v1/admin/criteria",
        headers=headers,
        json={
            "scheme_id": s1["id"],
            "attribute": "age",
            "operator": ">=",
            "value": 18,
            "is_mandatory": True,
        },
    )
    assert crit.status_code == 201
    crit_id = crit.json()["id"]

    crit_upd = client.put(
        f"/api/v1/admin/criteria/{crit_id}",
        headers=headers,
        json={"value": 21},
    )
    assert crit_upd.status_code == 200
    assert crit_upd.json()["value"] == 21

    # Add & update document
    doc = client.post(
        f"/api/v1/admin/schemes/{s1['id']}/documents",
        headers=headers,
        json={
            "document_name": "PAN Card",
            "document_code": "pan",
            "is_mandatory": True,
        },
    )
    assert doc.status_code == 201
    doc_id = doc.json()["id"]
    assert (
        client.put(
            f"/api/v1/admin/documents/{doc_id}",
            headers=headers,
            json={"is_mandatory": False},
        ).json()["is_mandatory"]
        is False
    )

    # Source URL + PDF upload
    src_url = client.post(
        "/api/v1/admin/sources",
        headers=headers,
        json={
            "scheme_id": s1["id"],
            "title": "Official Guidelines",
            "source_url": "https://example.gov.in/guidelines",
            "source_type": "html",
        },
    )
    assert src_url.status_code == 201

    bad_upload = client.post(
        "/api/v1/admin/sources/upload",
        headers=headers,
        data={"scheme_id": s1["id"], "title": "Bad"},
        files={"file": ("notes.txt", b"not a pdf", "text/plain")},
    )
    assert bad_upload.status_code == 400

    pdf_upload = client.post(
        "/api/v1/admin/sources/upload",
        headers=headers,
        data={"scheme_id": s1["id"], "title": "Scheme Circular PDF"},
        files={"file": ("circular.pdf", b"%PDF-1.4\n%test content", "application/pdf")},
    )
    assert pdf_upload.status_code == 201
    uploaded_path = Path(pdf_upload.json()["file_path"])
    assert uploaded_path.exists()
    uploaded_path.unlink(missing_ok=True)

    # Public AND filters
    res_pb_grant = client.get("/api/v1/schemes?state=Punjab&benefit_type=grant")
    assert res_pb_grant.status_code == 200
    assert [x["code"] for x in res_pb_grant.json()] == ["PB_01"]

    res_sector = client.get("/api/v1/schemes?sector=handicrafts_artisan&level=central")
    assert res_sector.status_code == 200
    assert [x["code"] for x in res_sector.json()] == ["CENT_01"]

    # Clean up criterion & document
    assert client.delete(f"/api/v1/admin/criteria/{crit_id}", headers=headers).status_code == 204
    assert client.delete(f"/api/v1/admin/documents/{doc_id}", headers=headers).status_code == 204

    audit_res = client.get("/api/v1/admin/audit-log", headers=headers)
    assert audit_res.status_code == 200
    assert len(audit_res.json()) >= 5


def test_review_queue_verify_and_link_checker(
    client: TestClient,
    db_session: Session,
) -> None:
    _, admin_token = _create_user_and_login(
        client, db_session, email="admin3@example.com", role=UserRole.ADMIN
    )
    headers = {"Authorization": f"Bearer {admin_token}"}

    stale_date = (datetime.now(UTC) - timedelta(days=120)).isoformat()
    stale = client.post(
        "/api/v1/admin/schemes",
        headers=headers,
        json={
            "code": "STALE_01",
            "name": "Stale Scheme",
            "ministry": "MSME",
            "description": "Verified earlier",
            "benefit_type": "loan",
            "benefit_amount": "Rs 10 lakh",
            "application_mode": "online",
            "official_url": "https://ok.example.gov.in",
            "last_verified": stale_date,
            "low_confidence_ocr": True,
        },
    ).json()

    queue = client.get("/api/v1/admin/review-queue", headers=headers).json()
    assert len(queue) == 1
    assert queue[0]["code"] == "STALE_01"
    assert any("Stale verification" in r for r in queue[0]["reasons"])
    assert any("OCR" in r for r in queue[0]["reasons"])

    # Verify clears review queue item
    verified = client.post(f"/api/v1/admin/schemes/{stale['id']}/verify", headers=headers)
    assert verified.status_code == 200
    assert verified.json()["low_confidence_ocr"] is False
    assert client.get("/api/v1/admin/review-queue", headers=headers).json() == []

    # Link checker with mock transport flags broken official_url for review
    broken = client.post(
        "/api/v1/admin/schemes",
        headers=headers,
        json={
            "code": "BROKEN_LINK",
            "name": "Broken Link Scheme",
            "ministry": "MSME",
            "description": "Desc",
            "benefit_type": "loan",
            "benefit_amount": "Rs 1 lakh",
            "application_mode": "online",
            "official_url": "https://broken.example.gov.in/missing",
            "last_verified": datetime.now(UTC).isoformat(),
        },
    ).json()

    def _handler(request: httpx.Request) -> httpx.Response:
        if "broken" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(_handler)) as mock_client:
        results = check_scheme_links(db_session, http_client=mock_client)

    assert len(results) == 2
    broken_res = next(r for r in results if str(r.target_id) == broken["id"])
    assert broken_res.ok is False
    assert broken_res.status_code == 404

    updated_broken = client.get(
        f"/api/v1/admin/schemes/{broken['id']}", headers=headers
    ).json()
    assert updated_broken["needs_review"] is True


def test_pilot_seed_loader_to_verify_and_150_synthetic_profiles(
    client: TestClient,
    db_session: Session,
) -> None:
    admin, admin_token = _create_user_and_login(
        client, db_session, email="seedadmin@example.com", role=UserRole.ADMIN
    )

    first_run = load_pilot_schemes(db_session, DEFAULT_TEMPLATE_PATH, actor_id=admin.id)
    assert first_run["created"] == 18
    assert first_run["skipped"] == 0

    second_run = load_pilot_schemes(db_session, DEFAULT_TEMPLATE_PATH, actor_id=admin.id)
    assert second_run["created"] == 0
    assert second_run["skipped"] == 18

    # Verify TO_VERIFY fields are preserved & flagged in review queue (no invented facts)
    queue = client.get(
        "/api/v1/admin/review-queue",
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    assert len(queue) == 18
    assert "ministry" in queue[0]["to_verify_fields"]
    assert "official_url" in queue[0]["to_verify_fields"]

    # Verify 150 diverse synthetic profiles
    raw_profiles = json.loads(DEFAULT_SYNTHETIC_PATH.read_text(encoding="utf-8"))["profiles"]
    assert len(raw_profiles) == 150
    assert all(p["is_synthetic"] is True for p in raw_profiles)
    assert {"en", "hi", "pa"}.issubset({p["preferred_language"] for p in raw_profiles})
    assert "Punjab" in {p["state"] for p in raw_profiles}

    loaded_profiles = load_synthetic_profiles(db_session, admin, DEFAULT_SYNTHETIC_PATH)
    assert loaded_profiles["created"] == 150
    assert load_synthetic_profiles(db_session, admin, DEFAULT_SYNTHETIC_PATH)["skipped"] == 150

    assert db_session.execute(select(AuditLog)).scalars().all()
