"""Integration tests for Phase 9: Saved schemes, compare, PDF export, feedback, alerts, and metrics."""

import io
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import EvaluationRun, User, UserRole


def _login(
    client: TestClient,
    db_session: Session,
    *,
    email: str,
    role: UserRole,
) -> tuple[User, dict[str, str]]:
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
    token = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "StrongPass@123"},
    ).json()["access_token"]
    return user, {"Authorization": f"Bearer {token}"}


def test_saved_compare_pdf_feedback_notifications_and_admin_metrics(
    client: TestClient,
    db_session: Session,
) -> None:
    _, admin_headers = _login(client, db_session, email="eng_admin@example.com", role=UserRole.ADMIN)
    _, user_headers = _login(client, db_session, email="eng_user@example.com", role=UserRole.ENTREPRENEUR)
    _, other_headers = _login(client, db_session, email="eng_other@example.com", role=UserRole.ENTREPRENEUR)

    scheme_ids = []
    for i in range(5):
        res = client.post(
            "/api/v1/admin/schemes",
            headers=admin_headers,
            json={
                "code": f"CMP_{i}",
                "name": f"Comparison Scheme {i}",
                "ministry": "MSME",
                "level": "central",
                "benefit_type": "loan",
                "benefit_amount": f"Up to Rs {i + 1} lakh",
                "application_mode": "online",
                "official_url": f"https://msme.gov.in/scheme-{i}",
                "last_verified": datetime.now(UTC).isoformat(),
                "criteria": [
                    {"attribute": "age", "operator": ">=", "value": 18, "is_mandatory": True}
                ],
                "documents_required": [
                    {"document_name": "Aadhaar Card", "document_code": "aadhaar", "is_mandatory": True}
                ],
            },
        )
        assert res.status_code == 201
        scheme_ids.append(res.json()["id"])

    # Profile + recommendation
    prof = client.post(
        "/api/v1/profiles",
        headers=user_headers,
        json={"age": 26, "state": "Punjab", "documents_held": ["aadhaar"]},
    ).json()
    rec_batch = client.post(
        "/api/v1/recommendations",
        headers=user_headers,
        json={"profile_id": prof["id"], "mode": "rules_only"},
    ).json()
    first_rec_id = rec_batch["results"][0]["recommendation_id"]

    # Save scheme idempotently
    save1 = client.post(
        "/api/v1/saved",
        headers=user_headers,
        json={"scheme_id": scheme_ids[0], "notes": "First pick"},
    )
    assert save1.status_code == 201
    save_dup = client.post(
        "/api/v1/saved",
        headers=user_headers,
        json={"scheme_id": scheme_ids[0], "notes": "Updated note"},
    )
    assert save_dup.status_code == 201
    assert save_dup.json()["notes"] == "Updated note"

    saved_list = client.get("/api/v1/saved", headers=user_headers).json()
    assert len(saved_list) == 1

    # Updating saved scheme creates notification alert, user marks read
    client.put(
        f"/api/v1/admin/schemes/{scheme_ids[0]}",
        headers=admin_headers,
        json={"benefit_amount": "Up to Rs 2 lakh"},
    )
    notifs = client.get("/api/v1/me/notifications", headers=user_headers).json()
    assert len(notifs) == 1
    assert notifs[0]["is_read"] is False
    read_res = client.post(
        f"/api/v1/me/notifications/{notifs[0]['id']}/read",
        headers=user_headers,
    )
    assert read_res.status_code == 200
    assert read_res.json()["is_read"] is True

    # Compare up to 4 succeeds; 5 fails with 422
    cmp_ok = client.post(
        "/api/v1/compare",
        headers=user_headers,
        json={"scheme_ids": scheme_ids[:4], "profile_id": prof["id"]},
    )
    assert cmp_ok.status_code == 200
    assert len(cmp_ok.json()["schemes"]) == 4
    assert cmp_ok.json()["schemes"][0]["eligibility_label"] == "Eligible"

    cmp_too_many = client.post(
        "/api/v1/compare",
        headers=user_headers,
        json={"scheme_ids": scheme_ids},
    )
    assert cmp_too_many.status_code == 422

    # Export PDF and parse content using pypdf
    pdf_res = client.get("/api/v1/export/pdf", headers=user_headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-1.4")

    reader = PdfReader(io.BytesIO(pdf_res.content))
    pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Comparison Scheme 0" in pdf_text
    assert "Eligible" in pdf_text
    assert "Aadhaar Card" in pdf_text
    assert "https://msme.gov.in/scheme-0" in pdf_text
    assert "issuing authority" in pdf_text

    # Feedback submission + RBAC + auto-flag on rating <= 2
    fb_forbidden = client.post(
        f"/api/v1/recommendations/{first_rec_id}/feedback",
        headers=other_headers,
        json={"rating": 5},
    )
    assert fb_forbidden.status_code == 403

    fb_low = client.post(
        f"/api/v1/recommendations/{first_rec_id}/feedback",
        headers=user_headers,
        json={"rating": 2, "comment": "Benefit amount outdated"},
    )
    assert fb_low.status_code == 201
    assert fb_low.json()["is_flagged"] is True

    # Seed latest evaluation run & inspect /admin/metrics
    db_session.add(
        EvaluationRun(
            run_name="pilot-eval-v1",
            system_variant="hybrid",
            metrics={"eligibility_accuracy": 0.94, "precision_at_5": 0.82},
            fairness_metrics={"max_gap": 0.02},
            config={"bm25": True},
        )
    )
    db_session.commit()

    assert client.get("/api/v1/admin/metrics", headers=user_headers).status_code == 403
    metrics_res = client.get("/api/v1/admin/metrics", headers=admin_headers)
    assert metrics_res.status_code == 200
    m = metrics_res.json()
    assert m["total_recommendations"] == 5
    assert m["total_feedback"] == 1
    assert m["flagged_count"] == 1
    assert m["average_rating"] == 2.0
    assert m["p95_latency_ms"] is not None
    assert m["latest_evaluation_run"]["run_name"] == "pilot-eval-v1"

    # Unsave scheme
    assert client.delete(f"/api/v1/saved/{scheme_ids[0]}", headers=user_headers).status_code == 204
    assert client.get("/api/v1/saved", headers=user_headers).json() == []
