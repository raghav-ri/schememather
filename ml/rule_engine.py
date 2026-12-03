"""Deterministic, data-driven eligibility rule engine and FR10 missing-info/document checklist."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

LABEL_ELIGIBLE = "Eligible"
LABEL_PARTIAL = "Partially Eligible"
LABEL_NOT_ELIGIBLE = "Not Eligible"

OUTCOME_PASS = "pass"
OUTCOME_FAIL = "fail"
OUTCOME_UNKNOWN = "unknown"


@dataclass(slots=True)
class RuleInput:
    """Single data-driven eligibility rule row."""

    criterion_id: str
    attribute: str
    operator: str
    value: Any
    is_mandatory: bool = True
    description: str | None = None


@dataclass(slots=True)
class RequiredDocInput:
    """Required document specification for a scheme."""

    document_code: str
    document_name: str
    is_mandatory: bool = True
    notes: str | None = None


@dataclass(slots=True)
class CriterionEvaluation:
    """Criterion-level evaluation outcome."""

    criterion_id: str
    attribute: str
    operator: str
    expected_value: Any
    actual_value: Any
    is_mandatory: bool
    outcome: str  # pass | fail | unknown
    reason: str
    description: str | None = None


@dataclass(slots=True)
class MissingInfoItem:
    """Missing profile attribute and how answering it could change the eligibility label."""

    attribute: str
    criterion_id: str
    is_mandatory: bool
    description: str | None
    would_change_label_if_pass: str | None
    would_change_label_if_fail: str | None
    impact_summary: str


@dataclass(slots=True)
class DocumentChecklistItem:
    """FR10 document readiness status: have | lack | not_stated."""

    document_code: str
    document_name: str
    is_mandatory: bool
    status: str  # have | lack | not_stated
    notes: str | None = None


@dataclass(slots=True)
class SchemeRuleEvaluation:
    """Complete deterministic rule evaluation for a profile against one scheme."""

    eligibility_label: str
    rule_score: float
    criteria_results: list[CriterionEvaluation] = field(default_factory=list)
    missing_info: list[MissingInfoItem] = field(default_factory=list)
    documents_checklist: list[DocumentChecklistItem] = field(default_factory=list)
    application_readiness_score: float = 100.0
    criteria_configured: bool = True


def _normalize_scalar(val: Any) -> Any:
    if isinstance(val, str):
        return val.strip().lower()
    return val


def _to_float(val: Any) -> float | None:
    if isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _is_equal(actual: Any, expected: Any) -> bool:
    num_a = _to_float(actual)
    num_e = _to_float(expected)
    if num_a is not None and num_e is not None:
        return num_a == num_e
    return _normalize_scalar(actual) == _normalize_scalar(expected)


def evaluate_criterion(rule: RuleInput, profile: dict[str, Any]) -> CriterionEvaluation:
    """Evaluate a single data-driven criterion against a structured profile dict."""
    actual = profile.get(rule.attribute)
    op = rule.operator.strip()
    expected = rule.value

    if actual is None:
        return CriterionEvaluation(
            criterion_id=rule.criterion_id,
            attribute=rule.attribute,
            operator=op,
            expected_value=expected,
            actual_value=None,
            is_mandatory=rule.is_mandatory,
            outcome=OUTCOME_UNKNOWN,
            reason=f"Profile attribute '{rule.attribute}' is not stated.",
            description=rule.description,
        )

    passed = False
    try:
        if op == "==":
            passed = _is_equal(actual, expected)
        elif op == "!=":
            passed = not _is_equal(actual, expected)
        elif op == "in":
            expected_list = expected if isinstance(expected, (list, tuple, set)) else [expected]
            if isinstance(actual, (list, tuple, set)):
                passed = any(_is_equal(a_item, e_item) for a_item in actual for e_item in expected_list)
            else:
                passed = any(_is_equal(actual, e_item) for e_item in expected_list)
        elif op == "not_in":
            expected_list = expected if isinstance(expected, (list, tuple, set)) else [expected]
            if isinstance(actual, (list, tuple, set)):
                passed = not any(
                    _is_equal(a_item, e_item) for a_item in actual for e_item in expected_list
                )
            else:
                passed = not any(_is_equal(actual, e_item) for e_item in expected_list)
        elif op == ">=":
            num_a, num_e = _to_float(actual), _to_float(expected)
            if num_a is None or num_e is None:
                return CriterionEvaluation(
                    criterion_id=rule.criterion_id,
                    attribute=rule.attribute,
                    operator=op,
                    expected_value=expected,
                    actual_value=actual,
                    is_mandatory=rule.is_mandatory,
                    outcome=OUTCOME_UNKNOWN,
                    reason=f"Non-numeric value for '{rule.attribute}' in >= comparison.",
                    description=rule.description,
                )
            passed = num_a >= num_e
        elif op == "<=":
            num_a, num_e = _to_float(actual), _to_float(expected)
            if num_a is None or num_e is None:
                return CriterionEvaluation(
                    criterion_id=rule.criterion_id,
                    attribute=rule.attribute,
                    operator=op,
                    expected_value=expected,
                    actual_value=actual,
                    is_mandatory=rule.is_mandatory,
                    outcome=OUTCOME_UNKNOWN,
                    reason=f"Non-numeric value for '{rule.attribute}' in <= comparison.",
                    description=rule.description,
                )
            passed = num_a <= num_e
        elif op == "between":
            num_a = _to_float(actual)
            if isinstance(expected, dict):
                low, high = _to_float(expected.get("min")), _to_float(expected.get("max"))
            elif isinstance(expected, (list, tuple)) and len(expected) == 2:
                low, high = _to_float(expected[0]), _to_float(expected[1])
            else:
                low, high = None, None
            if num_a is None or low is None or high is None:
                return CriterionEvaluation(
                    criterion_id=rule.criterion_id,
                    attribute=rule.attribute,
                    operator=op,
                    expected_value=expected,
                    actual_value=actual,
                    is_mandatory=rule.is_mandatory,
                    outcome=OUTCOME_UNKNOWN,
                    reason=f"Invalid numeric range or value for '{rule.attribute}'.",
                    description=rule.description,
                )
            passed = low <= num_a <= high
        elif op == "exists":
            has_value = bool(actual.strip()) if isinstance(actual, str) else bool(actual)
            want_exists = bool(expected) if expected is not None else True
            passed = has_value if want_exists else not has_value
        elif op == "contains":
            if isinstance(actual, (list, tuple, set)):
                passed = any(_is_equal(item, expected) for item in actual)
            elif isinstance(actual, str):
                passed = str(expected).strip().lower() in actual.strip().lower()
            else:
                passed = False
        else:
            return CriterionEvaluation(
                criterion_id=rule.criterion_id,
                attribute=rule.attribute,
                operator=op,
                expected_value=expected,
                actual_value=actual,
                is_mandatory=rule.is_mandatory,
                outcome=OUTCOME_UNKNOWN,
                reason=f"Unsupported operator '{op}'.",
                description=rule.description,
            )
    except Exception:
        return CriterionEvaluation(
            criterion_id=rule.criterion_id,
            attribute=rule.attribute,
            operator=op,
            expected_value=expected,
            actual_value=actual,
            is_mandatory=rule.is_mandatory,
            outcome=OUTCOME_UNKNOWN,
            reason=f"Unable to evaluate '{rule.attribute}' with operator '{op}'.",
            description=rule.description,
        )

    outcome = OUTCOME_PASS if passed else OUTCOME_FAIL
    verb = "satisfies" if passed else "does not satisfy"
    reason = f"{rule.attribute}={actual!r} {verb} {op} {expected!r}."
    return CriterionEvaluation(
        criterion_id=rule.criterion_id,
        attribute=rule.attribute,
        operator=op,
        expected_value=expected,
        actual_value=actual,
        is_mandatory=rule.is_mandatory,
        outcome=outcome,
        reason=reason,
        description=rule.description,
    )


def derive_eligibility_label(outcomes: list[tuple[bool, str]]) -> str:
    """Derive deterministic eligibility label from (is_mandatory, outcome) pairs.

    Rules:
    - Not Eligible: any mandatory criterion fails.
    - Partially Eligible: no mandatory fails, AND (some mandatory is unknown OR an optional fails).
    - Eligible: all mandatory pass and no optional fails.
    """
    has_mandatory_fail = any(is_m and out == OUTCOME_FAIL for is_m, out in outcomes)
    if has_mandatory_fail:
        return LABEL_NOT_ELIGIBLE

    has_mandatory_unknown = any(is_m and out == OUTCOME_UNKNOWN for is_m, out in outcomes)
    has_optional_fail = any((not is_m) and out == OUTCOME_FAIL for is_m, out in outcomes)
    if has_mandatory_unknown or has_optional_fail:
        return LABEL_PARTIAL

    return LABEL_ELIGIBLE


def compute_rule_score(label: str, criteria_results: list[CriterionEvaluation]) -> float:
    """Compute a bounded rule score in [0.0, 1.0] aligned with the eligibility label."""
    if not criteria_results:
        return 0.75

    total_weight = 0.0
    earned_weight = 0.0
    for item in criteria_results:
        w = 2.0 if item.is_mandatory else 1.0
        total_weight += w
        if item.outcome == OUTCOME_PASS:
            earned_weight += w
        elif item.outcome == OUTCOME_UNKNOWN:
            earned_weight += w * (0.4 if item.is_mandatory else 0.5)

    raw_ratio = earned_weight / total_weight if total_weight > 0 else 0.0

    if label == LABEL_NOT_ELIGIBLE:
        return round(min(0.30, raw_ratio * 0.30), 4)
    if label == LABEL_PARTIAL:
        return round(0.35 + (raw_ratio * 0.50), 4)
    return round(0.85 + (raw_ratio * 0.15), 4)


def compute_missing_info_impact(
    current_label: str,
    criteria_results: list[CriterionEvaluation],
) -> list[MissingInfoItem]:
    """Identify unknown criteria and simulate how resolving each affects the label."""
    pairs = [(c.is_mandatory, c.outcome) for c in criteria_results]
    missing: list[MissingInfoItem] = []

    for idx, item in enumerate(criteria_results):
        if item.outcome != OUTCOME_UNKNOWN:
            continue

        if_pass_pairs = list(pairs)
        if_pass_pairs[idx] = (item.is_mandatory, OUTCOME_PASS)
        label_if_pass = derive_eligibility_label(if_pass_pairs)

        if_fail_pairs = list(pairs)
        if_fail_pairs[idx] = (item.is_mandatory, OUTCOME_FAIL)
        label_if_fail = derive_eligibility_label(if_fail_pairs)

        change_if_pass = label_if_pass if label_if_pass != current_label else None
        change_if_fail = label_if_fail if label_if_fail != current_label else None

        if change_if_pass and change_if_fail:
            summary = (
                f"Providing '{item.attribute}' can change status to {change_if_pass} "
                f"(if met) or {change_if_fail} (if not met)."
            )
        elif change_if_pass:
            summary = f"Providing '{item.attribute}' could upgrade status to {change_if_pass}."
        elif change_if_fail:
            summary = f"If '{item.attribute}' is not met, status becomes {change_if_fail}."
        else:
            summary = f"Providing '{item.attribute}' helps complete verification."

        missing.append(
            MissingInfoItem(
                attribute=item.attribute,
                criterion_id=item.criterion_id,
                is_mandatory=item.is_mandatory,
                description=item.description,
                would_change_label_if_pass=change_if_pass,
                would_change_label_if_fail=change_if_fail,
                impact_summary=summary,
            )
        )

    return missing


def evaluate_documents_checklist(
    required_docs: list[RequiredDocInput],
    documents_held: list[str] | None,
) -> tuple[list[DocumentChecklistItem], float]:
    """Build FR10 document checklist (have/lack/not_stated) and application readiness %."""
    if not required_docs:
        return [], 100.0

    if documents_held is None:
        checklist = [
            DocumentChecklistItem(
                document_code=doc.document_code,
                document_name=doc.document_name,
                is_mandatory=doc.is_mandatory,
                status="not_stated",
                notes=doc.notes,
            )
            for doc in required_docs
        ]
        return checklist, 0.0

    held_normalized = {str(d).strip().lower() for d in documents_held if str(d).strip()}
    checklist = []
    have_count = 0
    for doc in required_docs:
        code_norm = doc.document_code.strip().lower()
        name_norm = doc.document_name.strip().lower()
        has_doc = code_norm in held_normalized or name_norm in held_normalized
        if has_doc:
            have_count += 1
        checklist.append(
            DocumentChecklistItem(
                document_code=doc.document_code,
                document_name=doc.document_name,
                is_mandatory=doc.is_mandatory,
                status="have" if has_doc else "lack",
                notes=doc.notes,
            )
        )

    readiness = round((have_count / len(required_docs)) * 100.0, 2)
    return checklist, readiness


def evaluate_scheme_rules(
    profile: dict[str, Any],
    criteria: list[RuleInput],
    required_docs: list[RequiredDocInput] | None = None,
    *,
    documents_held_stated: bool = True,
) -> SchemeRuleEvaluation:
    """Evaluate all data-driven rules and required documents for a scheme."""
    results = [evaluate_criterion(rule, profile) for rule in criteria]
    label = derive_eligibility_label([(r.is_mandatory, r.outcome) for r in results])
    rule_score = compute_rule_score(label, results)
    missing_info = compute_missing_info_impact(label, results)

    raw_docs_held = profile.get("documents_held")
    docs_arg = raw_docs_held if (documents_held_stated and raw_docs_held is not None) else None
    checklist, readiness = evaluate_documents_checklist(required_docs or [], docs_arg)

    return SchemeRuleEvaluation(
        eligibility_label=label,
        rule_score=rule_score,
        criteria_results=results,
        missing_info=missing_info,
        documents_checklist=checklist,
        application_readiness_score=readiness,
        criteria_configured=len(criteria) > 0,
    )
