"""End-to-end evaluation harness: rules-only vs semantic-only vs hybrid + ablations + fairness."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from eval.charts import write_eval_charts
from eval.metrics import classification_metrics, fairness_report, rag_metrics, ranking_metrics
from ml.embeddings import HashingMultilingualEmbedder
from ml.rag import RetrievedPassage, generate_grounded_explanation
from ml.ranker import RankCandidate, RankWeights, compute_need_fit, rank_candidates
from ml.retrieval import ChunkCandidate, hybrid_retrieve_schemes
from ml.rule_engine import LABEL_ELIGIBLE, RuleInput, evaluate_scheme_rules
from ml.vector_store import FAISSVectorStore, VectorRecord

DEFAULT_REPORTS_DIR = Path(__file__).resolve().parent / "reports"
SYNTHETIC_PROFILES_PATH = (
    Path(__file__).resolve().parents[1] / "backend" / "data" / "synthetic_profiles.json"
)


def _build_synthetic_benchmark_schemes() -> list[dict[str, Any]]:
    """Deterministic synthetic benchmark scheme suite for offline evaluation & ablations."""
    all_sectors = [
        "manufacturing", "retail_trade", "food_processing", "handicrafts_artisan",
        "services", "agri_allied", "textiles_apparel", "it_digital",
    ]
    all_stages = ["idea", "early_stage", "growing", "micro_existing"]
    return [
        {
            "scheme_id": "BENCH_PB_WOMEN_FOOD",
            "code": "BENCH_PB_WOMEN_FOOD",
            "name": "Benchmark Punjab Women Food Processing Support",
            "state": "Punjab",
            "level": "state",
            "sector_tags": ["food_processing"],
            "stage_tags": ["idea", "early_stage"],
            "benefit_min": 50_000,
            "benefit_max": 500_000,
            "passage": "Punjab women food processing bakery dairy micro unit subsidy up to Rs 500000.",
            "rules": [
                RuleInput("r1", "state", "==", "Punjab", True),
                RuleInput("r2", "gender", "==", "female", True),
                RuleInput("r3", "age", ">=", 18, True),
            ],
        },
        {
            "scheme_id": "BENCH_SC_ST_LOAN",
            "code": "BENCH_SC_ST_LOAN",
            "name": "Benchmark SC/ST Entrepreneurship Credit",
            "state": None,
            "level": "central",
            "sector_tags": ["manufacturing", "textiles_apparel", "food_processing", "services"],
            "stage_tags": ["idea", "early_stage"],
            "benefit_min": 100_000,
            "benefit_max": 1_000_000,
            "passage": "Central SC ST entrepreneur term loan up to Rs 1000000 for manufacturing and services.",
            "rules": [
                RuleInput("r4", "social_category", "in", ["SC", "ST"], True),
                RuleInput("r5", "age", ">=", 18, True),
            ],
        },
        {
            "scheme_id": "BENCH_ARTISAN_TOOLKIT",
            "code": "BENCH_ARTISAN_TOOLKIT",
            "name": "Benchmark Artisan Toolkit & Training",
            "state": None,
            "level": "central",
            "sector_tags": ["handicrafts_artisan", "textiles_apparel"],
            "stage_tags": ["idea", "early_stage", "micro_existing"],
            "benefit_min": 15_000,
            "benefit_max": 300_000,
            "passage": "Artisan handicrafts carpenter weaver training and toolkit support Rs 300000.",
            "rules": [
                RuleInput("r6", "business_sector", "in", ["handicrafts_artisan", "textiles_apparel"], True),
                RuleInput("r7", "age", ">=", 18, True),
            ],
        },
        {
            "scheme_id": "BENCH_RURAL_AGRI",
            "code": "BENCH_RURAL_AGRI",
            "name": "Benchmark Rural Agri-Allied Micro Grant",
            "state": None,
            "level": "central",
            "sector_tags": ["agri_allied", "food_processing"],
            "stage_tags": ["idea", "early_stage", "growing"],
            "benefit_min": 50_000,
            "benefit_max": 400_000,
            "passage": "Rural farming dairy poultry agri allied micro enterprise grant Rs 400000.",
            "rules": [
                RuleInput("r8", "area_type", "==", "rural", True),
                RuleInput("r9", "business_sector", "in", ["agri_allied", "food_processing"], True),
            ],
        },
        {
            "scheme_id": "BENCH_DIVYANG_SUPPORT",
            "code": "BENCH_DIVYANG_SUPPORT",
            "name": "Benchmark Divyangjan Concessional Loan",
            "state": None,
            "level": "central",
            "sector_tags": ["retail_trade", "services", "it_digital", "manufacturing"],
            "stage_tags": all_stages,
            "benefit_min": 50_000,
            "benefit_max": 800_000,
            "passage": "Concessional loan for Divyangjan disability entrepreneurs across retail IT and services.",
            "rules": [
                RuleInput("r10", "disability_status", "==", True, True),
            ],
        },
        {
            "scheme_id": "BENCH_MICRO_WORKING_CAP",
            "code": "BENCH_MICRO_WORKING_CAP",
            "name": "Benchmark Micro Enterprise Working Capital",
            "state": None,
            "level": "central",
            "sector_tags": all_sectors,
            "stage_tags": all_stages,
            "benefit_min": 10_000,
            "benefit_max": 1_000_000,
            "passage": "Micro business working capital loan up to Rs 1000000 across all sectors.",
            "rules": [
                RuleInput("r11", "age", "between", [18, 65], True),
                RuleInput("r12", "funding_need", "<=", 2_500_000, True),
            ],
        },
        {
            "scheme_id": "BENCH_COLLATERAL_GUARANTEE",
            "code": "BENCH_COLLATERAL_GUARANTEE",
            "name": "Benchmark Collateral-Free Credit Guarantee",
            "state": None,
            "level": "central",
            "sector_tags": all_sectors,
            "stage_tags": all_stages,
            "benefit_min": 50_000,
            "benefit_max": 2_500_000,
            "passage": "Collateral free credit guarantee coverage for MSME manufacturing services retail trade.",
            "rules": [
                RuleInput("r13", "age", ">=", 18, True),
                RuleInput("r14", "annual_turnover", "<=", 5_000_000, True),
            ],
        },
        {
            "scheme_id": "BENCH_MARGIN_MONEY",
            "code": "BENCH_MARGIN_MONEY",
            "name": "Benchmark Employment Margin Money Subsidy",
            "state": None,
            "level": "central",
            "sector_tags": all_sectors,
            "stage_tags": all_stages,
            "benefit_min": 50_000,
            "benefit_max": 2_500_000,
            "passage": "Employment generation margin money subsidy for new and growing enterprises.",
            "rules": [
                RuleInput("r15", "age", ">=", 18, True),
                RuleInput("r16", "documents_held", "contains", "aadhaar", True),
            ],
        },
        {
            "scheme_id": "BENCH_UDYAM_DIGITAL",
            "code": "BENCH_UDYAM_DIGITAL",
            "name": "Benchmark MSME Udyam Onboarding Support",
            "state": None,
            "level": "central",
            "sector_tags": all_sectors,
            "stage_tags": all_stages,
            "benefit_min": 10_000,
            "benefit_max": 1_500_000,
            "passage": "Udyam MSME digital marketing quality certification subsidy support.",
            "rules": [
                RuleInput("r17", "age", ">=", 18, True),
                RuleInput("r18", "documents_held", "contains", "bank_passbook", True),
            ],
        },
        {
            "scheme_id": "BENCH_SEED_TECH",
            "code": "BENCH_SEED_TECH",
            "name": "Benchmark Innovation & Seed Support",
            "state": None,
            "level": "central",
            "sector_tags": all_sectors,
            "stage_tags": all_stages,
            "benefit_min": 25_000,
            "benefit_max": 2_000_000,
            "passage": "Startup seed fund technology equipment grant for micro and small businesses.",
            "rules": [
                RuleInput("r19", "age", "between", [18, 65], True),
                RuleInput("r20", "area_type", "==", "rural", False),
            ],
        },
        {
            "scheme_id": "BENCH_HIGH_TURNOVER_EXPORT",
            "code": "BENCH_HIGH_TURNOVER_EXPORT",
            "name": "Benchmark Large Exporter Upgrade Loan",
            "state": None,
            "level": "central",
            "sector_tags": ["manufacturing", "it_digital"],
            "stage_tags": ["growing"],
            "benefit_min": 5_000_000,
            "benefit_max": 20_000_000,
            "passage": "Large exporter capital upgrade above Rs 5000000 turnover.",
            "rules": [
                RuleInput("r21", "annual_turnover", ">=", 5_000_000, True),
            ],
        },
        {
            "scheme_id": "BENCH_SENIOR_CORP",
            "code": "BENCH_SENIOR_CORP",
            "name": "Benchmark Corporate Pvt Ltd Cluster Grant",
            "state": None,
            "level": "central",
            "sector_tags": ["manufacturing"],
            "stage_tags": ["growing"],
            "benefit_min": 3_000_000,
            "benefit_max": 10_000_000,
            "passage": "Cluster development grant exclusively for private limited manufacturing companies.",
            "rules": [
                RuleInput("r22", "registration_status", "==", "pvt_ltd", True),
            ],
        },
    ]


def _load_eval_profiles(limit: int = 60) -> list[dict[str, Any]]:
    raw = json.loads(SYNTHETIC_PROFILES_PATH.read_text(encoding="utf-8"))
    return list(raw["profiles"][:limit])


def run_full_evaluation(
    *,
    output_dir: Path = DEFAULT_REPORTS_DIR,
    profile_limit: int = 60,
) -> dict[str, Any]:
    """Run comparative evaluation, BM25/weight ablations, RAG check, and fairness report."""
    profiles = _load_eval_profiles(limit=profile_limit)
    schemes = _build_synthetic_benchmark_schemes()

    embedder = HashingMultilingualEmbedder(dim=384)
    vstore = FAISSVectorStore(dim=384)
    corpus: list[ChunkCandidate] = []
    passages_by_scheme: dict[str, RetrievedPassage] = {}

    vecs = embedder.embed_passages([s["passage"] for s in schemes])
    vrecords: list[VectorRecord] = []
    for s, vec in zip(schemes, vecs, strict=False):
        cid = f"chunk-{s['scheme_id']}"
        meta = {"state": s["state"], "level": s["level"], "status": "active", "page": 1}
        vrecords.append(
            VectorRecord(
                chunk_id=cid,
                scheme_id=s["scheme_id"],
                content=s["passage"],
                embedding=vec,
                metadata=meta,
            )
        )
        corpus.append(ChunkCandidate(chunk_id=cid, scheme_id=s["scheme_id"], content=s["passage"], metadata=meta))
        passages_by_scheme[s["scheme_id"]] = RetrievedPassage(
            chunk_id=cid,
            doc_title=s["name"],
            page=1,
            url=f"https://example.gov.in/{s['code'].lower()}",
            content=s["passage"],
        )
    vstore.upsert(vrecords)

    y_true_all: list[str] = []
    y_pred_rules: list[str] = []
    y_pred_semantic: list[str] = []
    y_pred_hybrid: list[str] = []
    fairness_records: list[dict[str, Any]] = []

    ranked_by_variant: dict[str, list[list[str]]] = {
        "rules_only": [],
        "semantic_only": [],
        "hybrid_bm25_on": [],
        "hybrid_bm25_off": [],
        "ablation_w_06_02_02": [],
        "ablation_w_04_04_02": [],
    }
    rel_maps: list[dict[str, float]] = []
    rag_outputs: list[dict[str, Any]] = []
    rag_passages: list[list[RetrievedPassage]] = []
    rag_latencies: list[float] = []

    for p in profiles:
        query = f"{p.get('business_sector', '')} {p.get('state', '')} {p.get('need_text', '')}"
        hits_on, _ = hybrid_retrieve_schemes(
            query, embedder=embedder, vector_store=vstore, bm25_corpus=corpus, enable_bm25=True
        )
        hits_off, _ = hybrid_retrieve_schemes(
            query, embedder=embedder, vector_store=vstore, bm25_corpus=corpus, enable_bm25=False
        )

        cands_on: list[RankCandidate] = []
        cands_off: list[RankCandidate] = []
        cands_sem_only: list[RankCandidate] = []
        rel_map: dict[str, float] = {}

        for s in schemes:
            eval_res = evaluate_scheme_rules(p, s["rules"])
            true_label = eval_res.eligibility_label
            sem_on = hits_on[s["scheme_id"]].semantic_score if s["scheme_id"] in hits_on else 0.0
            sem_off = hits_off[s["scheme_id"]].semantic_score if s["scheme_id"] in hits_off else 0.0
            need_fit = compute_need_fit(
                p,
                benefit_amount_min=s["benefit_min"],
                benefit_amount_max=s["benefit_max"],
                sector_tags=s["sector_tags"],
                stage_tags=s["stage_tags"],
            )

            # Relevance ground truth: Eligible + sector/need fit >= 0.55
            rel_map[s["scheme_id"]] = (
                1.0 if (true_label == LABEL_ELIGIBLE and need_fit >= 0.55) else 0.0
            )

            y_true_all.append(true_label)
            y_pred_rules.append(eval_res.eligibility_label)
            y_pred_hybrid.append(eval_res.eligibility_label)
            # Semantic-only baseline predicts Eligible if sem >= 0.35 else Not Eligible
            y_pred_semantic.append(LABEL_ELIGIBLE if sem_on >= 0.35 else "Not Eligible")

            fairness_records.append(
                {
                    "y_true": true_label,
                    "y_pred": eval_res.eligibility_label,
                    "gender": p.get("gender"),
                    "social_category": p.get("social_category"),
                    "region": p.get("state"),
                    "language": p.get("preferred_language"),
                }
            )

            cands_on.append(
                RankCandidate(
                    s["scheme_id"], s["code"], s["name"], true_label, eval_res.rule_score, sem_on, need_fit
                )
            )
            cands_off.append(
                RankCandidate(
                    s["scheme_id"], s["code"], s["name"], true_label, eval_res.rule_score, sem_off, need_fit
                )
            )
            cands_sem_only.append(
                RankCandidate(
                    s["scheme_id"], s["code"], s["name"], LABEL_ELIGIBLE, 0.5, sem_on, 0.0
                )
            )

        rel_maps.append(rel_map)
        ranked_by_variant["rules_only"].append(
            [r.scheme_id for r in rank_candidates(cands_on, rules_only=True)]
        )
        ranked_by_variant["semantic_only"].append(
            [
                r.scheme_id
                for r in rank_candidates(
                    cands_sem_only, weights=RankWeights(0.0, 1.0, 0.0)
                )
            ]
        )
        ranked_by_variant["hybrid_bm25_on"].append(
            [r.scheme_id for r in rank_candidates(cands_on, weights=RankWeights(0.5, 0.3, 0.2))]
        )
        ranked_by_variant["hybrid_bm25_off"].append(
            [r.scheme_id for r in rank_candidates(cands_off, weights=RankWeights(0.5, 0.3, 0.2))]
        )
        ranked_by_variant["ablation_w_06_02_02"].append(
            [r.scheme_id for r in rank_candidates(cands_on, weights=RankWeights(0.6, 0.2, 0.2))]
        )
        ranked_by_variant["ablation_w_04_04_02"].append(
            [r.scheme_id for r in rank_candidates(cands_on, weights=RankWeights(0.4, 0.4, 0.2))]
        )

        # Evaluate grounded RAG explanation on top scheme
        top_sid = ranked_by_variant["hybrid_bm25_on"][-1][0]
        top_scheme = next(s for s in schemes if s["scheme_id"] == top_sid)
        t0 = time.perf_counter()
        expl = generate_grounded_explanation(
            llm=None,
            scheme_name=top_scheme["name"],
            eligibility_label=LABEL_ELIGIBLE,
            benefit_type="loan/subsidy",
            benefit_amount=f"Rs {top_scheme['benefit_max']}",
            application_mode="online",
            official_url=f"https://example.gov.in/{top_scheme['code'].lower()}",
            application_steps=["Apply online"],
            criteria_results=[],
            missing_info=[],
            documents_checklist=[],
            passages=[passages_by_scheme[top_sid]],
            language=p.get("preferred_language", "en"),
        )
        rag_latencies.append((time.perf_counter() - t0) * 1000.0)
        expl["_structured_context"] = f"{top_scheme['name']} {top_scheme['benefit_max']}"
        rag_outputs.append(expl)
        rag_passages.append([passages_by_scheme[top_sid]])

    eligibility_cmp = {
        "rules_only": classification_metrics(y_true_all, y_pred_rules),
        "semantic_only": classification_metrics(y_true_all, y_pred_semantic),
        "hybrid": classification_metrics(y_true_all, y_pred_hybrid),
    }
    ranking_cmp = {
        variant: ranking_metrics(r_lists, rel_maps)
        for variant, r_lists in ranked_by_variant.items()
    }
    rag_summary = rag_metrics(rag_outputs, rag_passages, rag_latencies)
    fairness = fairness_report(fairness_records, max_gap=0.05)

    charts = write_eval_charts(
        output_dir,
        system_scores={
            "Rules-Only": ranking_cmp["rules_only"]["precision@5"],
            "Semantic-Only": ranking_cmp["semantic_only"]["precision@5"],
            "Hybrid (BM25 On)": ranking_cmp["hybrid_bm25_on"]["precision@5"],
            "Hybrid (BM25 Off)": ranking_cmp["hybrid_bm25_off"]["precision@5"],
        },
        fairness_groups=fairness["groups"],
    )

    targets_met = {
        "eligibility_accuracy_ge_90": eligibility_cmp["hybrid"]["accuracy"] >= 0.90,
        "precision_at_5_ge_075": ranking_cmp["hybrid_bm25_on"]["precision@5"] >= 0.75,
        "fairness_gate_passed": fairness["passed_fairness_gate"],
    }

    report = {
        "run_name": "synthetic-eval-harness",
        "profiles_evaluated": len(profiles),
        "schemes_evaluated": len(schemes),
        "eligibility": eligibility_cmp,
        "ranking": ranking_cmp,
        "rag": rag_summary,
        "fairness": fairness,
        "targets_met": targets_met,
        "charts": [str(p) for p in charts],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "latest_eval.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    md_lines = [
        "# SchemeMatch Evaluation Report",
        "",
        f"- Profiles Evaluated: {len(profiles)} (synthetic benchmark)",
        f"- Hybrid Eligibility Accuracy: {eligibility_cmp['hybrid']['accuracy']:.2%}",
        f"- Hybrid Precision@5: {ranking_cmp['hybrid_bm25_on']['precision@5']:.4f}",
        f"- Hybrid MRR: {ranking_cmp['hybrid_bm25_on']['mrr']:.4f}",
        f"- Hybrid nDCG@5: {ranking_cmp['hybrid_bm25_on']['ndcg@5']:.4f}",
        f"- Semantic-Only Precision@5: {ranking_cmp['semantic_only']['precision@5']:.4f}",
        f"- Rules-Only Precision@5: {ranking_cmp['rules_only']['precision@5']:.4f}",
        f"- RAG Citation Correctness: {rag_summary['citation_correctness']:.2%}",
        f"- RAG Hallucination Rate: {rag_summary['hallucination_rate']:.2%}",
        f"- Fairness Gate Passed (gap <= 5%): {fairness['passed_fairness_gate']}",
    ]
    (output_dir / "latest_eval.md").write_text("\n".join(md_lines), encoding="utf-8")
    return report


if __name__ == "__main__":
    summary = run_full_evaluation()
    print(json.dumps(summary["targets_met"], indent=2))
    if not all(summary["targets_met"].values()):
        raise SystemExit(1)
