"""Admin NLP assist: suggest draft eligibility criteria from scheme text for human approval."""

from __future__ import annotations

import re
from typing import Any

from ml.extractor import _normalize_digits


def suggest_criteria_from_text(scheme_text: str) -> list[dict[str, Any]]:
    """Heuristically extract candidate rule rows from scheme text (never auto-published)."""
    text = _normalize_digits(scheme_text or "")
    lower = text.lower()
    suggestions: list[dict[str, Any]] = []

    age_range = re.search(r"age\s*(?:between|from)?\s*(\d{2})\s*(?:to|and|-)\s*(\d{2})", lower)
    if age_range:
        suggestions.append(
            {
                "attribute": "age",
                "operator": "between",
                "value": [int(age_range.group(1)), int(age_range.group(2))],
                "is_mandatory": True,
                "description": "Suggested from text age range (requires admin approval)",
                "confidence": 0.85,
                "evidence": age_range.group(0),
            }
        )
    else:
        min_age = re.search(r"(?:minimum|above|at\s*least|min\.?)\s*age\s*(?:of|is|:)?\s*(\d{2})", lower)
        if min_age:
            suggestions.append(
                {
                    "attribute": "age",
                    "operator": ">=",
                    "value": int(min_age.group(1)),
                    "is_mandatory": True,
                    "description": "Suggested minimum age (requires admin approval)",
                    "confidence": 0.82,
                    "evidence": min_age.group(0),
                }
            )

    if any(kw in lower for kw in ("women entrepreneur", "female applicant", "only for women", "mahila")):
        suggestions.append(
            {
                "attribute": "gender",
                "operator": "==",
                "value": "female",
                "is_mandatory": True,
                "description": "Suggested gender requirement (requires admin approval)",
                "confidence": 0.80,
                "evidence": "women/female applicant keyword",
            }
        )

    cats = []
    if re.search(r"\bsc\b|scheduled caste", lower):
        cats.append("SC")
    if re.search(r"\bst\b|scheduled tribe", lower):
        cats.append("ST")
    if re.search(r"\bobc\b|backward class", lower):
        cats.append("OBC")
    if cats:
        suggestions.append(
            {
                "attribute": "social_category",
                "operator": "in",
                "value": cats,
                "is_mandatory": True,
                "description": "Suggested social category eligibility (requires admin approval)",
                "confidence": 0.78,
                "evidence": ", ".join(cats),
            }
        )

    if "punjab" in lower and ("resident" in lower or "domicile" in lower or "located in punjab" in lower):
        suggestions.append(
            {
                "attribute": "state",
                "operator": "==",
                "value": "Punjab",
                "is_mandatory": True,
                "description": "Suggested Punjab domicile/location rule (requires admin approval)",
                "confidence": 0.84,
                "evidence": "Punjab resident/location mention",
            }
        )

    if "rural" in lower and "urban" not in lower:
        suggestions.append(
            {
                "attribute": "area_type",
                "operator": "==",
                "value": "rural",
                "is_mandatory": False,
                "description": "Suggested rural area focus (requires admin approval)",
                "confidence": 0.72,
                "evidence": "rural area mention",
            }
        )

    if "udyam" in lower:
        suggestions.append(
            {
                "attribute": "registration_status",
                "operator": "==",
                "value": "udyam_registered",
                "is_mandatory": False,
                "description": "Suggested Udyam registration preference (requires admin approval)",
                "confidence": 0.70,
                "evidence": "udyam mention",
            }
        )

    return suggestions
