"""Unit and integration tests for Phase 6: Hybrid ranker invariants, weight tuning, filters, and recommendation API."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import EntrepreneurProfile, SchemeChunk, SourceDocument, User, UserRole
from app.schemas.recommendation import RecommendationFilter, RecommendationRequest
from app.services.recommendation_service import generate_recommendations
from ml.embeddings import EmbeddingUnavailableError, HashingMultilingualEmbedder
from ml.ranker import RankCandidate, RankWeights, compute_need_fit, rank_candidates
from ml.rule_engine import LABEL_ELIGIBLE, LABEL_NOT_ELIGIBLE, LABEL_PARTIAL
from ml.tune_weights import ValidationQuery, tune_ranker_weights


class _FailingEmbedder(HashingMultilingualEmbedder):
    def embed_query(self, text: str) -> list[float]:
        raise EmbeddingUnavailableError("Simulated embedder down")


def test_ranker_hard_invariant_not_eligible_never_above_eligible_or_partial() -> None:
    candidates = [
        RankCandidate(
            scheme_id="s_not",
            scheme_code="NOT_ELIG",
            scheme_name="Not Eligible High Semantic",
            eligibility_label=LABEL_NOT_ELIGIBLE,
            rule_score=0.25,
            semantic_score=1.0,
            need_fit_score=1.0,
        ),
        RankCandidate(
            scheme_id="s_part",
            scheme_code="PARTIAL",
            scheme_name="Partially Eligible Low Semantic",
            eligibility_label=LABEL_PARTIAL,
            rule_score=0.50,
            semantic_score=0.05,
            need_fit_score=0.20,
        ),
        RankCandidate(
            scheme_id="s_elig",
            scheme_code="ELIGIBLE",
            scheme_name="Eligible Zero Semantic",
            eligibility_label=LABEL_ELIGIBLE,
            rule_score=0.95,
            semantic_score=0.0,
            need_fit_score=0.50,
        ),
    ]
    ranked = rank_candidates(candidates, weights=RankWeights(0.2, 0.6, 0.2))
    assert [r.scheme_code for r in ranked] == ["ELIGIBLE", "PARTIAL", "NOT_ELIG"]
    assert ranked[-1].eligibility_label == LABEL_NOT_ELIGIBLE

    # Rules-only mode sets semantic_score to 0.0
    rules_ranked = rank_candidates(candidates, rules_only=True)
    assert all(r.semantic_score == 0.0 for r in rules_ranked)
    assert rules_ranked[-1].scheme_code == "NOT_ELIG"


def test_need_fit_and_weight_tuning() -> None:
    perfect = compute_need_fit(
        {"funding_need": 300_000, "business_sector": "food_processing", "business_stage": "early_stage"},
        benefit_amount_min=100_000,
        benefit_amount_max=500_000,
        sector_tags=["food_processing"],
        stage_tags=["early_stage"],
    )
    mismatch = compute_need_fit(
        {"funding_need": 2_000_000, "business_sector": "it_digital", "business_stage": "idea"},
        benefit_amount_min=50_000,
        benefit_amount_max=200_000,
        sector_tags=["handicrafts_artisan"],
        stage_tags=["growing"],
    )
    assert perfect == 1.0
    assert mismatch < 0.3

    queries = [
        ValidationQuery(
            query_id="q1",
            candidates=[
                RankCandidate("s1", "S1", "Scheme 1", LABEL_ELIGIBLE, 0.95, 0.90, 0.90),
                RankCandidate("s2", "S2", "Scheme 2", LABEL_ELIGIBLE, 0.90, 0.20, 0.20),
                RankCandidate("s3", "S3", "Scheme 3", LABEL_NOT_ELIGIBLE, 0.20, 0.99, 0.99),
            ],
            relevance_by_scheme_id={"s1": 2.0, "s2": 1.0, "s3": 0.0},
        )
    ]
    tuned = tune_ranker_weights(queries, step=0.2, k=3)
    assert tuned["mean_ndcg@3"] == 1.0
    assert abs(sum(tuned["best_weights"].values()) - 1.0) < 1e-6


def test_recommendation_api_filters_degradation_and_what_if(
    client: TestClient,
    db_session: Session,
) -> None:
    admin = User(
        email="rec_admin@example.com",
        full_name="Rec Admin",
        password_hash=hash_password("StrongPass@123"),
        role=UserRole.ADMIN.value,
        consent_at=datetime.now(UTC),
    )
    ent = User(
        email="rec_user@example.com",
        full_name="Simran Kaur",
        password_hash=hash_password("StrongPass@123"),
        role=UserRole.ENTREPRENEUR.value,
        consent_at=datetime.now(UTC),
    )
    other = User(
        email="other_rec@example.com",
        full_name="Other User",
        password_hash=hash_password("StrongPass@123"),
        role=UserRole.ENTREPRENEUR.value,
        consent_at=datetime.now(UTC),
    )
    db_session.add_all([admin, ent, other])
    db_session.commit()

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"identifier": "rec_admin@example.com", "password": "StrongPass@123"},
    ).json()["access_token"]
    user_token = client.post(
        "/api/v1/auth/login",
        json={"identifier": "rec_user@example.com", "password": "StrongPass@123"},
    ).json()["access_token"]
    other_token = client.post(
        "/api/v1/auth/login",
        json={"identifier": "other_rec@example.com", "password": "StrongPass@123"},
    ).json()["access_token"]

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # 1. Eligible Punjab subsidy scheme
    s_elig = client.post(
        "/api/v1/admin/schemes",
        headers=admin_headers,
        json={
            "code": "PB_FOOD_SUBSIDY",
            "name": "Punjab Food Processing Subsidy",
            "ministry": "Punjab Industries",
            "level": "state",
            "state": "Punjab",
            "sector_tags": ["food_processing"],
            "stage_tags": ["idea", "early_stage"],
            "description": "Capital subsidy for food processing units in Punjab.",
            "benefit_type": "subsidy",
            "benefit_amount": "Up to Rs 5,00,000",
            "benefit_amount_min": 100000,
            "benefit_amount_max": 500000,
            "application_mode": "online",
            "official_url": "https://investpunjab.gov.in",
            "last_verified": datetime.now(UTC).isoformat(),
            "criteria": [
                {"attribute": "state", "operator": "==", "value": "Punjab", "is_mandatory": True},
                {"attribute": "age", "operator": ">=", "value": 18, "is_mandatory": True},
            ],
            "documents_required": [
                {"document_name": "Aadhaar Card", "document_code": "aadhaar", "is_mandatory": True}
            ],
        },
    ).json()

    # 2. Not Eligible central loan scheme (requires SC/ST, user is OBC)
    s_not = client.post(
        "/api/v1/admin/schemes",
        headers=admin_headers,
        json={
            "code": "CENTRAL_SC_ONLY",
            "name": "Central SC/ST Artisan Loan",
            "ministry": "MSME",
            "level": "central",
            "sector_tags": ["food_processing", "handicrafts_artisan"],
            "benefit_type": "loan",
            "benefit_amount": "Up to Rs 10,00,000",
            "benefit_amount_min": 100000,
            "benefit_amount_max": 1000000,
            "official_url": "https://msme.gov.in",
            "criteria": [
                {
                    "attribute": "social_category",
                    "operator": "in",
                    "value": ["SC", "ST"],
                    "is_mandatory": True,
                }
            ],
        },
    ).json()

    # 3. Inactive scheme (must never appear)
    client.post(
        "/api/v1/admin/schemes",
        headers=admin_headers,
        json={"code": "INACTIVE_REC", "name": "Closed Scheme", "status": "inactive"},
    )

    # Index a chunk for both active schemes so semantic search activates
    embedder = HashingMultilingualEmbedder(dim=384)
    src = SourceDocument(
        scheme_id=SchemeChunk.__table__.c.scheme_id.type.python_type(s_elig["id"]),
        title="Punjab Food PDF",
        source_type="html",
        source_url="https://investpunjab.gov.in",
        ingestion_status="indexed",
    )
    db_session.add(src)
    db_session.flush()
    chunk_text = "Punjab food processing bakery capital subsidy for women entrepreneurs."
    db_session.add(
        SchemeChunk(
            scheme_id=src.scheme_id,
            source_document_id=src.id,
            chunk_index=0,
            content=chunk_text,
            page_no=1,
            token_count=10,
            metadata_json={"page": 1, "doc_title": "Punjab Food PDF", "url": "https://investpunjab.gov.in", "state": "Punjab", "level": "state", "status": "active"},
            embedding=embedder.embed_passages([chunk_text])[0],
        )
    )
    db_session.commit()

    # Create entrepreneur profile
    prof = client.post(
        "/api/v1/profiles",
        headers=user_headers,
        json={
            "gender": "female",
            "age": 29,
            "social_category": "OBC",
            "state": "Punjab",
            "business_sector": "food_processing",
            "business_stage": "early_stage",
            "funding_need": 300000,
            "documents_held": ["aadhaar"],
            "need_text": "bakery food processing unit in Punjab",
        },
    ).json()

    # Hybrid recommendations
    rec_res = client.post(
        "/api/v1/recommendations",
        headers=user_headers,
        json={"profile_id": prof["id"]},
    )
    assert rec_res.status_code == 200
    body = rec_res.json()
    assert body["mode_used"] == "hybrid"
    assert len(body["results"]) == 2
    assert body["results"][0]["scheme_code"] == "PB_FOOD_SUBSIDY"
    assert body["results"][0]["eligibility_label"] == LABEL_ELIGIBLE
    assert body["results"][1]["scheme_code"] == "CENTRAL_SC_ONLY"
    assert body["results"][1]["eligibility_label"] == LABEL_NOT_ELIGIBLE

    # Fetch persisted recommendation by ID + RBAC check
    rec_id = body["results"][0]["recommendation_id"]
    assert client.get(f"/api/v1/recommendations/{rec_id}", headers=user_headers).status_code == 200
    assert (
        client.get(
            f"/api/v1/recommendations/{rec_id}",
            headers={"Authorization": f"Bearer {other_token}"},
        ).status_code
        == 403
    )

    # FR16 AND filters: state=Punjab + benefit_type=subsidy -> only PB_FOOD_SUBSIDY
    filtered = client.post(
        "/api/v1/recommendations",
        headers=user_headers,
        json={
            "profile_id": prof["id"],
            "filters": {"state": "Punjab", "sector": "food_processing", "benefit_type": "subsidy", "level": "state"},
        },
    ).json()
    assert [r["scheme_code"] for r in filtered["results"]] == ["PB_FOOD_SUBSIDY"]

    # Rules-only path latency < 1 s (1000 ms)
    rules_only = client.post(
        "/api/v1/recommendations",
        headers=user_headers,
        json={"profile_id": prof["id"], "mode": "rules_only"},
    ).json()
    assert rules_only["mode_used"] == "rules_only"
    assert rules_only["latency_ms"] < 1000.0

    # Fault injection: embedder down triggers degraded notice cleanly
    degraded_batch = generate_recommendations(
        db_session,
        ent,
        RecommendationRequest(
            profile_id=EntrepreneurProfile.__table__.c.id.type.python_type(prof["id"]),
            need_text="unique uncached query for fault injection test",
        ),
        embedder=_FailingEmbedder(dim=384),
    )
    assert degraded_batch.degraded_notice is not None

    # What-if simulator: changing social_category -> SC upgrades CENTRAL_SC_ONLY to Eligible
    what_if = client.post(
        "/api/v1/recommendations/what-if",
        headers=user_headers,
        json={"profile_id": prof["id"], "overrides": {"social_category": "SC"}},
    )
    assert what_if.status_code == 200
    deltas = {d["scheme_code"]: d for d in what_if.json()["deltas"]}
    assert deltas["CENTRAL_SC_ONLY"]["before_label"] == LABEL_NOT_ELIGIBLE
    assert deltas["CENTRAL_SC_ONLY"]["after_label"] == LABEL_ELIGIBLE
    assert deltas["CENTRAL_SC_ONLY"]["changed"] is True
