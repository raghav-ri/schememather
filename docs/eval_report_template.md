# SchemeMatch Evaluation Report Template

## 1. Run Metadata
- **Date / Commit**: `<YYYY-MM-DD / git-sha>`
- **Dataset**: `backend/data/synthetic_profiles.json` + verified ground truth (`backend/data/ground_truth_template.csv`)
- **Embedding Model**: `<EMBEDDING_MODEL>`
- **LLM Provider**: `<LLM_PROVIDER>`

## 2. Eligibility Classification (Target: Accuracy >= 90%)
| System | Accuracy | Eligible F1 | Partially Eligible F1 | Not Eligible F1 |
|---|---:|---:|---:|---:|
| Rules-Only | | | | |
| Semantic-Only | | | | |
| Hybrid | | | | |

## 3. Ranking Quality & Ablations (Target: Precision@5 >= 0.75)
| Variant | Precision@5 | Recall@5 | MRR | nDCG@5 |
|---|---:|---:|---:|---:|
| Rules-Only | | | | |
| Semantic-Only | | | | |
| Hybrid (BM25 On, 0.5/0.3/0.2) | | | | |
| Hybrid (BM25 Off) | | | | |
| Weight Ablation (0.6/0.2/0.2) | | | | |

## 4. RAG Grounding & Latency (Target: p95 < 5s)
- **Citation Correctness**: `<%>`
- **Hallucination Rate**: `<%>`
- **Mean / p95 Response Time**: `<ms>`

## 5. Fairness Gate (CI fails if any group > 5 points below overall)
| Axis | Group | Count | Accuracy | Gap vs Overall | Gate Status |
|---|---|---:|---:|---:|---|
| Gender | | | | | |
| Social Category | | | | | |
| Region | | | | | |
| Language (en/hi/pa) | | | | | |
