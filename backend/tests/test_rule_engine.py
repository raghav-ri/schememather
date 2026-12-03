"""Unit and integration tests for Phase 4: Deterministic rule engine, labels, and FR10 checklist."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import User, UserRole
from ml.rule_engine import (
    LABEL_ELIGIBLE,
    LABEL_NOT_ELIGIBLE,
    LABEL_PARTIAL,
    OUTCOME_FAIL,
    OUTCOME_PASS,
    OUTCOME_UNKNOWN,
    RequiredDocInput,
    RuleInput,
    evaluate_criterion,
    evaluate_scheme_rules,
)


def test_all_nine_operators_pass_fail_and_unknown() -> None:
    profile = {
        "state": "Punjab",
        "business_stage": "early_stage",
        "social_category": "SC",
        "age": 28,
        "annual_turnover": 450000,
        "funding_need": 300000,
        "registration_status": "udyam_registered",
        "documents_held": ["aadhaar", "pan", "caste_certificate"],
        "need_text": "dairy milk processing unit",
    }

    cases = [
        (RuleInput("1", "state", "==", "punjab"), OUTCOME_PASS),
        (RuleInput("2", "state", "==", "Haryana"), OUTCOME_FAIL),
        (RuleInput("3", "business_stage", "!=", "closed"), OUTCOME_PASS),
        (RuleInput("4", "business_stage", "!=", "early_stage"), OUTCOME_FAIL),
        (RuleInput("5", "social_category", "in", ["SC", "ST"]), OUTCOME_PASS),
        (RuleInput("6", "social_category", "not_in", ["SC", "ST"]), OUTCOME_FAIL),
        (RuleInput("7", "age", ">=", 18), OUTCOME_PASS),
        (RuleInput("8", "age", ">=", 35), OUTCOME_FAIL),
        (RuleInput("9", "annual_turnover", "<=", 1000000), OUTCOME_PASS),
        (RuleInput("10", "annual_turnover", "<=", 200000), OUTCOME_FAIL),
        (RuleInput("11", "funding_need", "between", [100000, 500000]), OUTCOME_PASS),
        (RuleInput("12", "funding_need", "between", {"min": 500000, "max": 1000000}), OUTCOME_FAIL),
        (RuleInput("13", "registration_status", "exists", True), OUTCOME_PASS),
        (RuleInput("14", "registration_status", "exists", False), OUTCOME_FAIL),
        (RuleInput("15", "documents_held", "contains", "PAN"), OUTCOME_PASS),
        (RuleInput("16", "need_text", "contains", "dairy"), OUTCOME_PASS),
        (RuleInput("17", "documents_held", "contains", "passport"), OUTCOME_FAIL),
        (RuleInput("18", "disability_status", "==", True), OUTCOME_UNKNOWN),
    ]

    for rule, expected_outcome in cases:
        res = evaluate_criterion(rule, profile)
        assert res.outcome == expected_outcome, f"Failed on {rule.operator}: {res.reason}"


def test_operator_edge_cases_return_unknown_gracefully() -> None:
    profile = {"age": "not-a-number", "funding_need": 200000}
    assert evaluate_criterion(RuleInput("a", "age", ">=", 18), profile).outcome == OUTCOME_UNKNOWN
    assert evaluate_criterion(RuleInput("b", "age", "<=", 60), profile).outcome == OUTCOME_UNKNOWN
    assert (
        evaluate_criterion(RuleInput("c", "funding_need", "between", [100]), profile).outcome
        == OUTCOME_UNKNOWN
    )
    assert (
        evaluate_criterion(RuleInput("d", "funding_need", "regex_bad", "x"), profile).outcome
        == OUTCOME_UNKNOWN
    )


def test_eligibility_labels_score_bounds_and_missing_info_impact() -> None:
    rules = [
        RuleInput("m1", "age", ">=", 18, is_mandatory=True, description="Minimum age 18"),
        RuleInput("m2", "state", "==", "Punjab", is_mandatory=True, description="Punjab resident"),
        RuleInput("o1", "area_type", "==", "rural", is_mandatory=False, description="Rural priority"),
    ]
    docs = [
        RequiredDocInput("aadhaar", "Aadhaar Card", is_mandatory=True),
        RequiredDocInput("pan", "PAN Card", is_mandatory=True),
        RequiredDocInput("dpr", "Project Report", is_mandatory=False),
    ]

    # 1. All mandatory + optional pass -> Eligible, high rule_score
    eligible_eval = evaluate_scheme_rules(
        {"age": 25, "state": "Punjab", "area_type": "rural", "documents_held": ["aadhaar", "pan", "dpr"]},
        rules,
        docs,
    )
    assert eligible_eval.eligibility_label == LABEL_ELIGIBLE
    assert 0.85 <= eligible_eval.rule_score <= 1.0
    assert eligible_eval.missing_info == []
    assert eligible_eval.application_readiness_score == 100.0
    assert all(d.status == "have" for d in eligible_eval.documents_checklist)

    # 2. All mandatory pass, optional fails -> Partially Eligible
    opt_fail_eval = evaluate_scheme_rules(
        {"age": 25, "state": "Punjab", "area_type": "urban", "documents_held": ["aadhaar"]},
        rules,
        docs,
    )
    assert opt_fail_eval.eligibility_label == LABEL_PARTIAL
    assert 0.35 <= opt_fail_eval.rule_score <= 0.85
    assert opt_fail_eval.application_readiness_score == 33.33
    assert [d.status for d in opt_fail_eval.documents_checklist] == ["have", "lack", "lack"]

    # 3. Mandatory unknown -> Partially Eligible + counterfactual upgrade to Eligible
    unknown_eval = evaluate_scheme_rules(
        {"age": 25, "area_type": "rural"},
        rules,
        docs,
        documents_held_stated=False,
    )
    assert unknown_eval.eligibility_label == LABEL_PARTIAL
    assert len(unknown_eval.missing_info) == 1
    assert unknown_eval.missing_info[0].attribute == "state"
    assert unknown_eval.missing_info[0].would_change_label_if_pass == LABEL_ELIGIBLE
    assert unknown_eval.missing_info[0].would_change_label_if_fail == LABEL_NOT_ELIGIBLE
    assert all(d.status == "not_stated" for d in unknown_eval.documents_checklist)

    # 4. Mandatory fails -> Not Eligible, rule_score <= 0.30
    not_elig_eval = evaluate_scheme_rules(
        {"age": 16, "state": "Punjab", "area_type": "rural"},
        rules,
        docs,
    )
    assert not_elig_eval.eligibility_label == LABEL_NOT_ELIGIBLE
    assert 0.0 <= not_elig_eval.rule_score <= 0.30


def test_data_driven_db_rule_update_changes_evaluation_without_code_change(
    client: TestClient,
    db_session: Session,
) -> None:
    admin = User(
        email="rule_admin@example.com",
        full_name="Rule Admin",
        password_hash=hash_password("StrongPass@123"),
        role=UserRole.ADMIN.value,
        consent_at=datetime.now(UTC),
    )
    db_session.add(admin)
    db_session.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"identifier": "rule_admin@example.com", "password": "StrongPass@123"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/v1/admin/schemes",
        headers=headers,
        json={
            "code": "RULE_SCHEME",
            "name": "Rule Engine Test Scheme",
            "criteria": [
                {
                    "attribute": "age",
                    "operator": "between",
                    "value": [18, 45],
                    "is_mandatory": True,
                }
            ],
            "documents_required": [
                {"document_name": "Aadhaar Card", "document_code": "aadhaar", "is_mandatory": True}
            ],
        },
    ).json()
    scheme_id = created["id"]
    criterion_id = created["criteria"][0]["id"]

    # Age 50 fails [18, 45]
    eval1 = client.post(
        "/api/v1/rules/evaluate",
        json={
            "scheme_id": scheme_id,
            "profile": {"age": 50, "documents_held": ["aadhaar"]},
        },
    )
    assert eval1.status_code == 200
    assert eval1.json()["eligibility_label"] == LABEL_NOT_ELIGIBLE

    # Admin updates criterion in DB to [18, 55] -> now Eligible immediately
    upd = client.put(
        f"/api/v1/admin/criteria/{criterion_id}",
        headers=headers,
        json={"value": [18, 55]},
    )
    assert upd.status_code == 200

    eval2 = client.post(
        "/api/v1/rules/evaluate",
        json={
            "scheme_id": scheme_id,
            "profile": {"age": 50, "documents_held": ["aadhaar"]},
        },
    )
    assert eval2.status_code == 200
    assert eval2.json()["eligibility_label"] == LABEL_ELIGIBLE
    assert eval2.json()["application_readiness_score"] == 100.0
