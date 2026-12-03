"""Grid-search tuner for hybrid ranker weights (w1=eligibility, w2=semantic, w3=need_fit)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ml.ranker import RankCandidate, RankWeights, rank_candidates


@dataclass(slots=True)
class ValidationQuery:
    """Single validation query with candidate scores and binary/graded relevance labels."""

    query_id: str
    candidates: list[RankCandidate]
    relevance_by_scheme_id: dict[str, float]


def ndcg_at_k(ranked_ids: list[str], relevance: dict[str, float], k: int = 5) -> float:
    """Compute Normalized Discounted Cumulative Gain @ K."""
    top = ranked_ids[:k]
    dcg = 0.0
    for idx, sid in enumerate(top, start=1):
        rel = relevance.get(sid, 0.0)
        if rel > 0:
            dcg += (2**rel - 1) / math.log2(idx + 1)

    ideal_rels = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum((2**rel - 1) / math.log2(idx + 1) for idx, rel in enumerate(ideal_rels, start=1) if rel > 0)
    return round(dcg / idcg, 6) if idcg > 0 else 0.0


def tune_ranker_weights(
    validation_queries: list[ValidationQuery],
    *,
    step: float = 0.1,
    k: int = 5,
) -> dict[str, Any]:
    """Grid-search simplex weights (w1 + w2 + w3 == 1.0) maximizing mean nDCG@k."""
    if not validation_queries:
        raise ValueError("validation_queries must not be empty")

    best_weights = RankWeights()
    best_ndcg = -1.0
    steps = int(round(1.0 / step))

    for i in range(steps + 1):
        w1 = round(i * step, 4)
        for j in range(steps + 1 - i):
            w2 = round(j * step, 4)
            w3 = round(1.0 - w1 - w2, 4)
            if w3 < 0 or w1 < 0.2:
                # Enforce minimum eligibility influence
                continue
            weights = RankWeights(eligibility=w1, semantic=w2, need_fit=w3)
            ndcgs = []
            for q in validation_queries:
                ranked = rank_candidates(q.candidates, weights=weights)
                ndcgs.append(
                    ndcg_at_k([r.scheme_id for r in ranked], q.relevance_by_scheme_id, k=k)
                )
            mean_ndcg = sum(ndcgs) / len(ndcgs)
            if mean_ndcg > best_ndcg:
                best_ndcg = mean_ndcg
                best_weights = weights

    return {
        "best_weights": {
            "eligibility": best_weights.eligibility,
            "semantic": best_weights.semantic,
            "need_fit": best_weights.need_fit,
        },
        f"mean_ndcg@{k}": round(best_ndcg, 4),
        "queries_evaluated": len(validation_queries),
    }


def load_and_tune_from_json(dataset_path: Path, k: int = 5) -> dict[str, Any]:
    """Load validation records from JSON and return optimal ranker weights."""
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    queries: list[ValidationQuery] = []
    for item in raw.get("queries", []):
        cands = [
            RankCandidate(
                scheme_id=c["scheme_id"],
                scheme_code=c.get("scheme_code", c["scheme_id"]),
                scheme_name=c.get("scheme_name", c["scheme_id"]),
                eligibility_label=c["eligibility_label"],
                rule_score=float(c["rule_score"]),
                semantic_score=float(c["semantic_score"]),
                need_fit_score=float(c["need_fit_score"]),
            )
            for c in item["candidates"]
        ]
        queries.append(
            ValidationQuery(
                query_id=item["query_id"],
                candidates=cands,
                relevance_by_scheme_id={k: float(v) for k, v in item["relevance"].items()},
            )
        )
    return tune_ranker_weights(queries, k=k)
