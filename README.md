# AI-Driven SchemeMatch

An explainable government-scheme recommendation and eligibility platform for marginalized entrepreneurs in India (English, Hindi, Punjabi).

## Core Principles

- **Deterministic Eligibility First**: Hard eligibility criteria are evaluated by a data-driven rule engine (`Eligible`, `Partially Eligible`, `Not Eligible`). Semantic similarity never overrides a failed mandatory criterion.
- **Grounded Explanations**: RAG explanations cite exact source chunk IDs, page numbers, and official URLs, with deterministic template fallbacks when LLM services are unavailable.
- **Privacy by Design (DPDP Act 2023)**: Explicit consent capture, field-level encryption at rest for sensitive PII, data export, cascade deletion, and PII-free logs.
- **No Invented Scheme Facts**: Seed templates mark unverified fields as `TO_VERIFY` for human review in the Admin Panel.

## Architecture

```mermaid
flowchart LR
    U[Next.js Frontend<br/>en / hi / pa] --> API[FastAPI Backend /api/v1]
    API --> AUTH[Auth / RBAC / DPDP]
    API --> NLP[Multilingual Extractor]
    API --> RULES[Deterministic Rule Engine]
    API --> RET[Hybrid Retriever<br/>pgvector + BM25]
    API --> RANK[Hybrid Ranker]
    API --> RAG[Grounded RAG + Fallback]
    API --> DB[(PostgreSQL + pgvector)]
    API --> REDIS[(Redis Cache / Queue)]
    ING[Ingestion Worker<br/>PDF / HTML / OCR] --> DB
```

## Repository Structure

- `frontend/` — Next.js (TypeScript, Tailwind, `next-intl`) web application
- `backend/` — FastAPI application, SQLAlchemy 2 models, Alembic migrations, API routes
- `ml/` — Multilingual embeddings, vector store adapters, NLP extractor, rule/ranker/RAG modules
- `ingestion/` — PDF/HTML extraction, OCR fallback, chunking, and indexing pipeline
- `eval/` — Synthetic evaluation dataset, ablation & fairness evaluation harness
- `infra/` — Dockerfiles and PostgreSQL initialization scripts
- `docs/` — Architecture, API, and compliance documentation

## Quick Start

### Using Docker Compose

```bash
cp .env.example .env
docker compose up --build
```

### Local Backend Development (Phase 1)

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

### Running Tests

```bash
cd backend
pytest -v
```
