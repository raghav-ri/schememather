"""Backend service wrapping the deterministic rule engine with DB scheme records."""

from __future__ import annotations

from typing import Any

from app.models import EntrepreneurProfile, Scheme
from ml.rule_engine import (
    RequiredDocInput,
    RuleInput,
    SchemeRuleEvaluation,
    evaluate_scheme_rules,
)


def profile_orm_to_dict(profile: EntrepreneurProfile) -> dict[str, Any]:
    """Convert an EntrepreneurProfile ORM instance to a rule-engine attribute dict."""
    return {
        "gender": profile.gender,
        "age": profile.age,
        "social_category": profile.social_category,
        "is_minority": profile.is_minority,
        "disability_status": profile.disability_status,
        "state": profile.state,
        "district": profile.district,
        "area_type": profile.area_type,
        "business_sector": profile.business_sector,
        "business_stage": profile.business_stage,
        "annual_turnover": profile.annual_turnover,
        "funding_need": profile.funding_need,
        "registration_status": profile.registration_status,
        "documents_held": profile.documents_held,
    }


def evaluate_profile_for_scheme(
    profile_data: dict[str, Any] | EntrepreneurProfile,
    scheme: Scheme,
    *,
    documents_held_stated: bool = True,
) -> SchemeRuleEvaluation:
    """Evaluate a profile against a DB Scheme's criteria and required documents."""
    p_dict = (
        profile_orm_to_dict(profile_data)
        if isinstance(profile_data, EntrepreneurProfile)
        else dict(profile_data)
    )
    rules = [
        RuleInput(
            criterion_id=str(c.id),
            attribute=c.attribute,
            operator=c.operator,
            value=c.value,
            is_mandatory=c.is_mandatory,
            description=c.description,
        )
        for c in scheme.criteria
    ]
    docs = [
        RequiredDocInput(
            document_code=d.document_code,
            document_name=d.document_name,
            is_mandatory=d.is_mandatory,
            notes=d.notes,
        )
        for d in scheme.documents_required
    ]
    return evaluate_scheme_rules(
        p_dict,
        rules,
        docs,
        documents_held_stated=documents_held_stated,
    )
