"""Hybrid ranker combining deterministic eligibility, semantic similarity, and need fit."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ml.rule_engine import LABEL_ELIGIBLE, LABEL_NOT_ELIGIBLE, LABEL_PARTIAL


@dataclass(slots=True)
class RankWeights:
    """Normalized hybrid ranking weights."""

    eligibility: float = 0.50
    semantic: float = 0.30
    need_fit: float = 0.20

    def normalized(self) -> "RankWeights":
        total = self.eligibility + self.semantic + self.need_fit
        if total <= 0:
            return RankWeights(1.0, 0.0, 0.0)
        return RankWeights(
            eligibility=self.eligibility / total,
            semantic=self.semantic / total,
            need_fit=self.need_fit / total,
        )


@dataclass(slots=True)
class RankCandidate:
    """Single scheme candidate inputs to the hybrid ranker."""

    scheme_id: str
    scheme_code: str
    scheme_name: str
    eligibility_label: str
    rule_score: float
    semantic_score: float
    need_fit_score: float
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RankedResult:
    """Ranked scheme recommendation with score breakdown."""

    rank: int
    scheme_id: str
    scheme_code: str
    scheme_name: str
    eligibility_label: str
    rule_score: float
    semantic_score: float
    need_fit_score: float
    final_score: float
    payload: dict[str, Any] = field(default_factory=dict)


def compute_funding_fit(
    funding_need: float | None,
    benefit_min: float | None,
    benefit_max: float | None,
) -> float:
    """Compute how well the scheme's benefit range covers the requested funding need in [0, 1]."""
    if funding_need is None or funding_need <= 0:
        return 0.5
    if benefit_min is None and benefit_max is None:
        return 0.5

    low = benefit_min if benefit_min is not None else 0.0
    high = benefit_max if benefit_max is not None else float("inf")

    if low <= funding_need <= high:
        return 1.0
    if funding_need < low and low > 0:
        return round(max(0.0, funding_need / low), 4)
    if funding_need > high and high > 0:
        # Partial coverage when scheme cap covers part of the requested amount
        return round(max(0.1, min(0.95, high / funding_need)), 4)
    return 0.5


def compute_need_fit(
    profile: dict[str, Any],
    *,
    benefit_amount_min: float | None,
    benefit_amount_max: float | None,
    sector_tags: list[str] | None = None,
    stage_tags: list[str] | None = None,
) -> float:
    """Compute overall need-fit score in [0, 1] from funding range, sector match, and stage match."""
    funding_score = compute_funding_fit(
        profile.get("funding_need"),
        benefit_amount_min,
        benefit_amount_max,
    )

    p_sector = str(profile.get("business_sector") or "").strip().lower()
    s_sectors = {str(t).strip().lower() for t in (sector_tags or []) if str(t).strip()}
    if not s_sectors or not p_sector:
        sector_score = 0.5
    elif p_sector in s_sectors or "all" in s_sectors:
        sector_score = 1.0
    else:
        sector_score = 0.1

    p_stage = str(profile.get("business_stage") or "").strip().lower()
    s_stages = {str(t).strip().lower() for t in (stage_tags or []) if str(t).strip()}
    if not s_stages or not p_stage:
        stage_score = 0.5
    elif p_stage in s_stages or "all" in s_stages:
        stage_score = 1.0
    else:
        stage_score = 0.2

    return round(0.50 * funding_score + 0.30 * sector_score + 0.20 * stage_score, 4)


def rank_candidates(
    candidates: list[RankCandidate],
    weights: RankWeights | None = None,
    *,
    rules_only: bool = False,
) -> list[RankedResult]:
    """Rank candidates using weighted final score while enforcing hard eligibility ordering.

    Hard invariant: Not Eligible NEVER ranks above Eligible or Partially Eligible,
    regardless of semantic_score or need_fit_score.
    """
    w = (weights or RankWeights()).normalized()
    if rules_only:
        w = RankWeights(eligibility=0.75, semantic=0.0, need_fit=0.25)

    def _tier(label: str) -> int:
        # Both Eligible and Partially Eligible stay strictly above Not Eligible.
        if label == LABEL_NOT_ELIGIBLE:
            return 0
        if label == LABEL_PARTIAL:
            return 1
        if label == LABEL_ELIGIBLE:
            return 2
        return 1

    scored: list[tuple[int, float, float, RankCandidate]] = []
    for cand in candidates:
        sem = 0.0 if rules_only else max(0.0, min(1.0, cand.semantic_score))
        rule = max(0.0, min(1.0, cand.rule_score))
        need = max(0.0, min(1.0, cand.need_fit_score))
        final = round(w.eligibility * rule + w.semantic * sem + w.need_fit * need, 6)

        # Tier 1 for any non-Not-Eligible vs Tier 0 for Not Eligible guarantees hard invariant
        non_failed_tier = 0 if cand.eligibility_label == LABEL_NOT_ELIGIBLE else 1
        scored.append((non_failed_tier, final, rule, cand))

    # Sort descending by: (not_failed_tier, final_score, rule_score, label_tier, scheme_code)
    scored.sort(
        key=lambda row: (row[0], row[1], row[2], _tier(row[3].eligibility_label)),
        reverse=True,
    )

    return [
        RankedResult(
            rank=idx,
            scheme_id=cand.scheme_id,
            scheme_code=cand.scheme_code,
            scheme_name=cand.scheme_name,
            eligibility_label=cand.eligibility_label,
            rule_score=round(cand.rule_score, 4),
            semantic_score=round(0.0 if rules_only else cand.semantic_score, 4),
            need_fit_score=round(cand.need_fit_score, 4),
            final_score=final,
            payload=cand.payload,
        )
        for idx, (_tier_flag, final, _rule, cand) in enumerate(scored, start=1)
    ]
