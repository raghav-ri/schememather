"""Evaluation metrics for eligibility classification, ranking, RAG grounding, and group fairness."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from ml.rag import RagExplanationSchema, RetrievedPassage, verify_explanation_grounding
from ml.rule_engine import LABEL_ELIGIBLE, LABEL_NOT_ELIGIBLE, LABEL_PARTIAL

DEFAULT_LABELS = (LABEL_ELIGIBLE, LABEL_PARTIAL, LABEL_NOT_ELIGIBLE)


def classification_metrics(
    y_true: list[str],
    y_pred: list[str],
    labels: tuple[str, ...] = DEFAULT_LABELS,
) -> dict[str, Any]:
    """Compute overall accuracy and per-label precision, recall, and F1."""
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have equal length")
    total = len(y_true)
    correct = sum(1 for t, p in zip(y_true, y_pred, strict=False) if t == p)
    accuracy = round(correct / total, 4) if total else 0.0

    per_label: dict[str, dict[str, float | int]] = {}
    for lbl in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred, strict=False) if t == lbl and p == lbl)
        fp = sum(1 for t, p in zip(y_true, y_pred, strict=False) if t != lbl and p == lbl)
        fn = sum(1 for t, p in zip(y_true, y_pred, strict=False) if t == lbl and p != lbl)
        support = sum(1 for t in y_true if t == lbl)

        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        per_label[lbl] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "support": support,
        }

    return {
        "accuracy": accuracy,
        "total": total,
        "per_label": per_label,
    }


def ranking_metrics(
    ranked_lists: list[list[str]],
    relevance_maps: list[dict[str, float]],
    ks: tuple[int, ...] = (1, 3, 5),
) -> dict[str, float]:
    """Compute Precision@K, Recall@K, MRR, and nDCG@K across queries."""
    if not ranked_lists:
        return {"mrr": 0.0}

    n = len(ranked_lists)
    mrr_sum = 0.0
    agg: dict[str, float] = {}

    for ranked, rel_map in zip(ranked_lists, relevance_maps, strict=False):
        relevant_ids = {sid for sid, rel in rel_map.items() if rel > 0}
        rr = 0.0
        for idx, sid in enumerate(ranked, start=1):
            if sid in relevant_ids:
                rr = 1.0 / idx
                break
        mrr_sum += rr

    agg["mrr"] = round(mrr_sum / n, 4)

    for k in ks:
        p_sum = 0.0
        r_sum = 0.0
        ndcg_sum = 0.0
        for ranked, rel_map in zip(ranked_lists, relevance_maps, strict=False):
            relevant_ids = {sid for sid, rel in rel_map.items() if rel > 0}
            top_k = ranked[:k]
            hits = sum(1 for sid in top_k if sid in relevant_ids)
            p_sum += hits / max(1, min(k, len(top_k)))
            r_sum += (hits / len(relevant_ids)) if relevant_ids else 1.0

            dcg = sum(
                (2 ** rel_map.get(sid, 0.0) - 1) / math.log2(idx + 1)
                for idx, sid in enumerate(top_k, start=1)
                if rel_map.get(sid, 0.0) > 0
            )
            ideal = sorted((r for r in rel_map.values() if r > 0), reverse=True)[:k]
            idcg = sum((2**rel - 1) / math.log2(idx + 1) for idx, rel in enumerate(ideal, start=1))
            ndcg_sum += (dcg / idcg) if idcg > 0 else 0.0

        agg[f"precision@{k}"] = round(p_sum / n, 4)
        agg[f"recall@{k}"] = round(r_sum / n, 4)
        agg[f"ndcg@{k}"] = round(ndcg_sum / n, 4)

    return agg


def rag_metrics(
    rag_outputs: list[dict[str, Any]],
    passages_list: list[list[RetrievedPassage]],
    latencies_ms: list[float],
) -> dict[str, Any]:
    """Compute citation correctness, hallucination rate, and response time stats."""
    total = len(rag_outputs)
    if total == 0:
        return {
            "citation_correctness": 1.0,
            "hallucination_rate": 0.0,
            "mean_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
        }

    grounded_ok = 0
    citation_ok = 0
    for out, passages in zip(rag_outputs, passages_list, strict=False):
        try:
            parsed = RagExplanationSchema(
                why_it_fits=out.get("why_it_fits", ""),
                benefits=out.get("benefits", ""),
                documents=out.get("documents", []),
                missing_info=out.get("missing_info", []),
                steps=out.get("steps", []),
                citations=out.get("citations", []),
            )
            passage_ids = {p.chunk_id for p in passages}
            if all(c.chunk_id in passage_ids for c in parsed.citations):
                citation_ok += 1
            check = verify_explanation_grounding(
                parsed,
                passages,
                structured_context_text=out.get("_structured_context", ""),
            )
            if check.passed:
                grounded_ok += 1
        except Exception:
            continue

    sorted_lat = sorted(latencies_ms) if latencies_ms else [0.0]
    p95_idx = min(len(sorted_lat) - 1, max(0, math.ceil(0.95 * len(sorted_lat)) - 1))
    return {
        "samples": total,
        "citation_correctness": round(citation_ok / total, 4),
        "hallucination_rate": round(1.0 - (grounded_ok / total), 4),
        "mean_latency_ms": round(sum(sorted_lat) / len(sorted_lat), 2),
        "p95_latency_ms": round(sorted_lat[p95_idx], 2),
    }


def fairness_report(
    records: list[dict[str, Any]],
    *,
    max_gap: float = 0.05,
) -> dict[str, Any]:
    """Compute accuracy per gender, social_category, region, and language and enforce CI gate."""
    overall = (
        sum(1 for r in records if r["y_true"] == r["y_pred"]) / len(records)
        if records
        else 0.0
    )

    axes = ("gender", "social_category", "region", "language")
    by_axis: dict[str, dict[str, dict[str, Any]]] = {}
    violations: list[dict[str, Any]] = []

    for axis in axes:
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for rec in records:
            val = str(rec.get(axis) or "unknown")
            grouped[val].append(rec)

        axis_stats: dict[str, dict[str, Any]] = {}
        for group_val, items in sorted(grouped.items()):
            acc = sum(1 for r in items if r["y_true"] == r["y_pred"]) / len(items)
            gap = overall - acc
            passed = gap <= max_gap + 1e-9
            axis_stats[group_val] = {
                "count": len(items),
                "accuracy": round(acc, 4),
                "gap_below_overall": round(gap, 4),
                "passed": passed,
            }
            if not passed:
                violations.append(
                    {
                        "axis": axis,
                        "group": group_val,
                        "accuracy": round(acc, 4),
                        "overall_accuracy": round(overall, 4),
                        "gap": round(gap, 4),
                    }
                )
        by_axis[axis] = axis_stats

    return {
        "overall_accuracy": round(overall, 4),
        "max_allowed_gap": max_gap,
        "passed_fairness_gate": len(violations) == 0,
        "violations": violations,
        "groups": by_axis,
    }
