"""Phase 10 tests: Extras, security hardening (rate limit/SQLi/XSS), eval harness, fairness gate, and load p95."""

import math
import time
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import get_db
from app.main import create_app
from app.models import User, UserRole
from eval.metrics import fairness_report


def _login_role(
    client: TestClient,
    db_session: Session,
    *,
    email: str,
    role: UserRole,
) -> dict[str, str]:
    user = User(
        email=email,
        full_name=f"P10 {role.value}",
        password_hash=hash_password("StrongPass@123"),
        role=role.value,
        consent_at=datetime.now(UTC),
    )
    db_session.add(user)
    db_session.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "StrongPass@123"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_helper_bulk_csv_and_admin_nlp_criteria_suggest(
    client: TestClient,
    db_session: Session,
) -> None:
    admin_h = _login_role(client, db_session, email="p10_admin@example.com", role=UserRole.ADMIN)
    helper_h = _login_role(client, db_session, email="p10_helper@example.com", role=UserRole.HELPER)
    user_h = _login_role(client, db_session, email="p10_user@example.com", role=UserRole.ENTREPRENEUR)

    scheme = client.post(
        "/api/v1/admin/schemes",
        headers=admin_h,
        json={
            "code": "NLP_ASSIST_01",
            "name": "Punjab Women Rural Artisan Support",
            "description": (
                "Support for women entrepreneur applicants with age between 18 and 45, "
                "located in Punjab rural areas, belonging to SC or OBC category, with Udyam registration."
            ),
            "level": "state",
            "state": "Punjab",
        },
    ).json()

    # Admin NLP assist suggests rules without auto-publishing
    sugg = client.post(
        f"/api/v1/admin/schemes/{scheme['id']}/suggest-criteria",
        headers=admin_h,
    )
    assert sugg.status_code == 200
    s_body = sugg.json()
    assert s_body["auto_published"] is False
    attrs = {item["attribute"] for item in s_body["suggestions"]}
    assert {"age", "gender", "social_category", "state"}.issubset(attrs)
    # Confirm scheme still has 0 published criteria until admin approves
    scheme_after = client.get(f"/api/v1/admin/schemes/{scheme['id']}", headers=admin_h).json()
    assert scheme_after["criteria"] == []

    # Bulk CSV blocked for entrepreneur, allowed for helper
    csv_bytes = (
        b"profile_name,gender,age,social_category,state,business_sector,business_stage,funding_need,documents_held\n"
        b"Client One,female,27,SC,Punjab,handicrafts_artisan,early_stage,200000,aadhaar;pan\n"
        b"Client Two,male,35,OBC,Punjab,food_processing,idea,400000,aadhaar\n"
    )
    assert (
        client.post(
            "/api/v1/profiles/bulk-csv",
            headers=user_h,
            files={"file": ("clients.csv", csv_bytes, "text/csv")},
        ).status_code
        == 403
    )

    bulk_res = client.post(
        "/api/v1/profiles/bulk-csv?run_recommendations=true",
        headers=helper_h,
        files={"file": ("clients.csv", csv_bytes, "text/csv")},
    )
    assert bulk_res.status_code == 201
    assert bulk_res.json()["imported_count"] == 2
    assert len(bulk_res.json()["profiles"][0]["top_recommendations"]) >= 1


def test_security_headers_rate_limit_sqli_and_xss(
    client: TestClient,
    db_session: Session,
) -> None:
    # Security headers present
    resp = client.get("/api/v1/schemes")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in resp.headers["content-security-policy"]

    # SQL injection payload in search and login safely rejected/neutralized
    sqli = client.get("/api/v1/schemes", params={"search": "' OR '1'='1'; DROP TABLE schemes; --"})
    assert sqli.status_code == 200
    assert sqli.json() == []

    sqli_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admin@example.com' OR '1'='1", "password": "x"},
    )
    assert sqli_login.status_code == 401

    # XSS payload in extractor stays inert data
    xss = client.post(
        "/api/v1/profiles/extract",
        json={"text": "<script>alert('xss')</script> I need 2 lakh loan in Punjab"},
    )
    assert xss.status_code == 200
    assert xss.json()["extracted_profile"]["state"] == "Punjab"

    # Rate limit enforcement (low threshold app instance)
    limited_app = create_app(rate_limit_per_minute=3)
    limited_app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(limited_app) as limited_client:
        assert limited_client.get("/api/v1/schemes").status_code == 200
        assert limited_client.get("/api/v1/schemes").status_code == 200
        assert limited_client.get("/api/v1/schemes").status_code == 200
        blocked = limited_client.get("/api/v1/schemes")
        assert blocked.status_code == 429
        assert blocked.headers["retry-after"] == "60"


def test_evaluation_harness_fairness_gate_and_admin_endpoint(
    client: TestClient,
    db_session: Session,
) -> None:
    admin_h = _login_role(client, db_session, email="eval_admin@example.com", role=UserRole.ADMIN)

    res = client.post("/api/v1/admin/eval/run", headers=admin_h)
    assert res.status_code == 200
    report = res.json()

    assert report["eligibility"]["hybrid"]["accuracy"] >= 0.90
    assert report["ranking"]["hybrid_bm25_on"]["precision@5"] >= 0.75
    assert report["rag"]["citation_correctness"] == 1.0
    assert report["rag"]["hallucination_rate"] == 0.0
    assert report["fairness"]["passed_fairness_gate"] is True
    assert report["targets_met"]["eligibility_accuracy_ge_90"] is True
    assert report["targets_met"]["precision_at_5_ge_075"] is True
    assert report["targets_met"]["fairness_gate_passed"] is True

    for chart_path in report["charts"]:
        assert Path(chart_path).exists()

    # Verify fairness gate catches >5% accuracy drop for a group
    skewed = [
        {"y_true": "Eligible", "y_pred": "Eligible", "gender": "male", "social_category": "General", "region": "Punjab", "language": "en"}
        for _ in range(10)
    ] + [
        {"y_true": "Eligible", "y_pred": "Not Eligible", "gender": "female", "social_category": "SC", "region": "Punjab", "language": "pa"}
        for _ in range(4)
    ]
    f_res = fairness_report(skewed, max_gap=0.05)
    assert f_res["passed_fairness_gate"] is False
    assert any(v["axis"] == "gender" and v["group"] == "female" for v in f_res["violations"])


def test_recommendation_p95_latency_under_load(
    client: TestClient,
    db_session: Session,
) -> None:
    admin_h = _login_role(client, db_session, email="load_admin@example.com", role=UserRole.ADMIN)
    user_h = _login_role(client, db_session, email="load_user@example.com", role=UserRole.ENTREPRENEUR)

    for i in range(10):
        client.post(
            "/api/v1/admin/schemes",
            headers=admin_h,
            json={
                "code": f"LOAD_{i}",
                "name": f"Load Test Scheme {i}",
                "level": "central",
                "benefit_type": "loan",
                "benefit_amount_min": 50000,
                "benefit_amount_max": 500000,
                "criteria": [
                    {"attribute": "age", "operator": ">=", "value": 18, "is_mandatory": True}
                ],
            },
        )

    prof = client.post(
        "/api/v1/profiles",
        headers=user_h,
        json={"age": 30, "state": "Punjab", "business_sector": "manufacturing", "funding_need": 250000},
    ).json()

    hybrid_latencies = []
    rules_latencies = []
    for _ in range(15):
        t0 = time.perf_counter()
        r_hyb = client.post(
            "/api/v1/recommendations",
            headers=user_h,
            json={"profile_id": prof["id"], "mode": "hybrid"},
        )
        assert r_hyb.status_code == 200
        hybrid_latencies.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        r_rul = client.post(
            "/api/v1/recommendations",
            headers=user_h,
            json={"profile_id": prof["id"], "mode": "rules_only"},
        )
        assert r_rul.status_code == 200
        rules_latencies.append((time.perf_counter() - t1) * 1000.0)

    hybrid_latencies.sort()
    rules_latencies.sort()
    p95_idx = math.ceil(0.95 * len(hybrid_latencies)) - 1
    assert hybrid_latencies[p95_idx] < 5000.0
    assert rules_latencies[p95_idx] < 1000.0
