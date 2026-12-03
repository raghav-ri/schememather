# AI-Driven SchemeMatch

**An explainable, multilingual, privacy-by-design government-scheme recommendation and eligibility platform for marginalized entrepreneurs in India.**

SchemeMatch helps first-time, rural, women, SC/ST/OBC, minority, and Divyangjan entrepreneurs discover Central and State government schemes they genuinely qualify for—in **English**, **Hindi (`हिन्दी`)**, and **Punjabi (`ਪੰਜਾਬੀ`)**—without black-box guessing or hallucinated claims.

---

## Core Design Principles

1. **Deterministic Eligibility First**: Hard eligibility rules are stored as data rows in PostgreSQL and evaluated deterministically (`Eligible`, `Partially Eligible`, `Not Eligible`). Semantic similarity can **never** override a failed mandatory criterion, and `Not Eligible` schemes can **never** rank above `Eligible` or `Partially Eligible` schemes.
2. **Grounded RAG with Verified Fallbacks**: Explanations and repository chat answers are generated strictly from retrieved official source chunks and verified structured database facts. Every citation and numeric claim is verified by a grounding checker; on LLM outage or grounding failure, the system falls back to a deterministic multilingual template.
3. **No Invented Scheme Facts (`TO_VERIFY` Workflow)**: Pilot scheme templates only populate explicitly provided identifiers/levels and mark unverified fields as `TO_VERIFY`. The Admin Review Queue highlights `TO_VERIFY` fields, stale verification dates, broken links, and low-confidence OCR extractions for human verification before trusting facts.
4. **DPDP Act 2023 Privacy by Design**: Explicit consent timestamps on registration and profile creation, data minimisation, Fernet encryption at rest for sensitive notes, PII-redacted logs, one-click JSON data export, and cascade account deletion.
5. **Graceful Degradation & Low-Connectivity Resilience**: Works when LLM is offline (template fallback), when embeddings fail (BM25 / rules-only mode with a visible banner), when Redis is offline (in-memory LRU fallback), and on slow networks (low-bandwidth UI mode, PWA offline caching of saved schemes).

---

## System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend (Next.js 15, React 19, TypeScript, Tailwind, next-intl)"]
        UI["Landing + DPDP Consent | Auth | Guided Stepper & Voice/Text Extractor | Results + What-If | Detail | Compare | Saved (PWA) | Chat | Helper Desk | Admin"]
    end

    subgraph API["FastAPI Backend (/api/v1)"]
        MW["Security Headers + Rate Limiter (429)"]
        AUTH["Auth & RBAC (Argon2id + JWT Rotation + DPDP Export/Delete)"]
        PROF["Profile CRUD + Helper Bulk CSV Import"]
        SCH["Scheme Repository + Admin Versioning + Link Checker + Review Queue"]
        REC["Recommendation Orchestrator + What-If Simulator"]
        CHAT["Grounded Session-Scoped Chat"]
        ENG["Saved + Compare (<=4) + PDF Export + Feedback + Metrics"]
    end

    subgraph ML["ML, NLP & Rule Engine (ml/)"]
        GUARD["Prompt-Injection Guard"]
        EXT["Multilingual NLP Extractor (en/hi/pa + Indian Numerals)"]
        RULES["Deterministic Rule Engine (9 Operators + Counterfactual Missing Info + Doc Readiness)"]
        RET["Hybrid Retriever (pgvector/FAISS/Chroma + BM25Okapi + RRF)"]
        RANK["Hybrid Ranker (w1*Rule + w2*Semantic + w3*NeedFit + Hard Tier Gate)"]
        RAG["Grounded RAG + Numeric/Citation Verifier + Template Fallback"]
        LLM["Swappable LLM Adapter (Ollama / OpenAI-Compatible / Template)"]
    end

    subgraph ING["Ingestion & Evaluation"]
        PIPE["PDF/HTML Extractor + OCR Fallback + 300-500 Token Chunker"]
        EVAL["Evaluation & Fairness Harness (Precision@5, MRR, nDCG, Group Gap <= 5%)"]
    end

    subgraph DATA["Storage & Caching"]
        DB["PostgreSQL 16 + pgvector (HNSW) / SQLite Portable Fallback"]
        REDIS["Redis Cache & RQ Queue (In-Memory Fallback)"]
    end

    UI --> MW --> API
    AUTH --> DB
    PROF --> GUARD --> EXT
    PROF --> DB
    SCH --> PIPE --> RET
    REC --> RULES
    REC --> RET
    REC --> RANK
    REC --> RAG --> LLM
    CHAT --> GUARD
    CHAT --> RET
    CHAT --> LLM
    ENG --> DB
    API --> REDIS
    EVAL --> RULES
    EVAL --> RET
    EVAL --> RANK
    EVAL --> RAG
```

---

## Tech Stack & Why Each Component Was Used

| Layer | Technology | Role & Justification |
|---|---|---|
| **Frontend** | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS | Mobile-first, SSR/dynamic routing, accessible WCAG-AA UI (`>=44px` touch targets, skip links, focus rings). |
| **i18n** | `next-intl` (`en`, `hi`, `pa`) | URL-prefixed locale routing (`/en`, `/hi`, `/pa`) with full UI & prompt localization on every screen. |
| **Voice & Offline** | Web Speech API (`SpeechRecognition`, `speechSynthesis`), `manifest.json`, `sw.js` | Browser speech-to-text profile input, read-aloud of scheme results, and PWA offline caching for saved schemes. |
| **Backend API** | FastAPI, Pydantic v2, Uvicorn | Strict request/response schema validation, automatic OpenAPI 3.1 spec, async/high-throughput REST endpoints. |
| **ORM & Migrations** | SQLAlchemy 2.0, Alembic | Type-safe parameterized queries (SQL-injection safe) and reproducible schema/index migrations. |
| **Database** | PostgreSQL 16 + `pgvector` (HNSW index), portable SQLite fallback | Relational scheme rules + HNSW cosine vector search in one DB; `PortableVector` enables zero-setup local dev & CI. |
| **Vector Adapters** | `PgVectorStore`, `FAISSVectorStore`, `ChromaVectorStore` | Swappable `VectorStore` interface configured via `VECTOR_STORE_BACKEND`. |
| **Embeddings & Search** | `sentence-transformers` (`multilingual-e5-small`), `HashingMultilingualEmbedder`, `rank-bm25` | Multilingual semantic matching fused with lexical `BM25Okapi` via Reciprocal Rank Fusion (`RRF`), with offline fallback. |
| **LLM Providers** | `OllamaProvider`, `OpenAICompatibleProvider`, `TemplateOnlyProvider` | Open-source local LLM support via Ollama or external HTTP API behind one interface, with deterministic fallback. |
| **Auth & Security** | `argon2-cffi`, `PyJWT`, `cryptography` (`Fernet`) | Argon2id password hashing, rotating refresh tokens with reuse revocation, AES/Fernet field encryption at rest. |
| **PDF Export** | Pure-Python PDF 1.4 writer (`pdf_export_service.py`) | Zero native C-library dependencies; produces valid multi-page downloadable reports verified with `pypdf`. |
| **Ingestion** | `pypdf`, `BeautifulSoup4`, optional `pytesseract` + `pdf2image` | Extracts page-tracked text from PDFs/HTML with OCR fallback and low-confidence flagging (`< 0.70`). |
| **Cache & Queue** | Redis 7 + RQ (with in-memory LRU fallback) | Caches query embeddings and supports background reindexing jobs. |
| **Testing & CI** | `pytest`, `pytest-cov`, Playwright, GitHub Actions | Unit, integration, security, fault-injection, load latency (`p95`), E2E browser flows, coverage & fairness gates. |

---

## How Everything Works (End-to-End)

### 1. Authentication, RBAC & DPDP Act 2023 Compliance (`FR1`)
- Users register with **email or 10-digit Indian phone number** (normalized to `+91...`) and must explicitly accept DPDP privacy consent (`consent_accepted=True`), recording `consent_at`.
- Passwords are hashed using **Argon2id** (`argon2-cffi`).
- Login returns a short-lived **JWT access token** (30 min) and a persisted **JWT refresh token** (7 days). Refreshing rotates the token and revokes the previous hash; replaying a used refresh token automatically revokes all active sessions for that user.
- **RBAC roles**: `entrepreneur`, `helper` (can create and manage multiple client profiles), and `admin` (cannot be self-registered publicly).
- **DPDP endpoints**: `GET /api/v1/me/export` decrypts and exports all user data as JSON; `DELETE /api/v1/me` cascade-deletes the user, profiles, refresh tokens, saved schemes, recommendations, feedback, and notifications. Sensitive profile notes (`encrypted_sensitive_notes`) are encrypted at rest via `Fernet`, and `PiiRedactingFilter` strips emails and phone numbers from logs.

### 2. Profile Capture & Multilingual NLP Extraction (`FR2`, `FR3`)
- Entrepreneurs can use either the **3-step guided selector form** or the **free-text / voice box (`<= 1000 chars`)**.
- `ml/extractor.py` detects **English, Hindi (Devanagari), and Punjabi (Gurmukhi)**, converts Devanagari (`०-९`) and Gurmukhi (`੦-੯`) digits, parses Indian monetary units (`two lakh`, `पांच लाख`, `੩ ਲੱਖ`, `crore`, `hazar`), and differentiates `funding_need` from `annual_turnover` using clause-scoped context.
- Every extracted attribute returns a **confidence score (`0.0–1.0`)** and supporting **evidence snippet**, shown back to the user in a **Confirm Extracted Details** screen alongside localized (`en`/`hi`/`pa`) **follow-up questions** for missing mandatory fields.

### 3. Scheme Repository, Admin Operations & Seed Loader (`FR4`, `FR5`)
- Schemes store administrative metadata, sector/stage tags, benefit range (`benefit_amount_min`/`max`), application steps, official URL, `last_verified`, `status` (`active`/`inactive`/`draft`), and `version`.
- Every create/update/verify/deactivate/rule/document edit writes an immutable **`SchemeVersion` snapshot** and a PII-free **`AuditLog` entry**, and dispatches **`Notification` alerts** to users who shortlisted the scheme.
- Schemes are **never hard-deleted** (`DELETE /admin/schemes/{id}` returns `405`); deactivated schemes are immediately excluded from public listings, semantic search, and recommendations.
- **Seed Loader (`backend/app/scripts/seed.py`)**: Idempotently loads 18 Central + Punjab pilot scheme templates (`pilot_schemes_template.json`) with unprovided fields set to `"TO_VERIFY"` and `needs_review=True`, and loads 150 synthetic test profiles (`synthetic_profiles.json`, `is_synthetic=True`) plus a manual annotation CSV (`ground_truth_template.csv`).

### 4. Ingestion Pipeline & Hybrid Retrieval (`FR7`)
- `ingestion/pipeline.py` fetches uploaded PDFs or official HTML/PDF URLs, strips boilerplate HTML (`<script>`, `<nav>`, `<footer>`), runs OCR fallback on sparse PDF pages (flagging `low_confidence_ocr` if confidence `< 0.70`), chunks text into **300–500 token windows with 50-token overlap** preserving `page_no`, embeds passages, and indexes vectors with scheme metadata (`scheme_id`, `page`, `url`, `last_verified`, `state`, `level`, `status`).
- Re-runs are **idempotent** using SHA-256 `content_hash`.
- `ml/retrieval.py` fuses cosine similarity (`pgvector` `<=>` / `FAISS` / `Chroma`) with **`BM25Okapi`** lexical search via **Reciprocal Rank Fusion (`RRF`)**, applies metadata filters (`status=active`, `state`, `level`), and aggregates top chunk scores per scheme.

### 5. Deterministic Rule Engine & Document Readiness (`FR6`, `FR10`)
- Evaluates DB `eligibility_criteria` rows using 9 operators: `==`, `!=`, `in`, `not_in`, `>=`, `<=`, `between`, `exists`, and `contains`.
- Produces criterion-level `pass` / `fail` / `unknown` outcomes and enforces exact label logic:
  - **`Eligible`**: All mandatory criteria pass and no optional criteria fail (`rule_score` in `[0.85, 1.0]`).
  - **`Partially Eligible`**: No mandatory criterion fails, and either a mandatory criterion is `unknown` or an optional criterion fails (`rule_score` in `[0.35, 0.85]`).
  - **`Not Eligible`**: Any mandatory criterion fails (`rule_score` in `[0.0, 0.30]`).
- **Counterfactual Missing-Info Analysis**: Simulates passing vs. failing each `unknown` criterion to show the user how answering it could upgrade or downgrade their label.
- **Document Checklist & Readiness**: Classifies each required document as `have`, `lack`, or `not_stated` and computes an **Application Readiness %**.

### 6. Hybrid Ranker, Filters & What-If Simulator (`FR8`, `FR16`)
- Computes `final_score = w1 * rule_score + w2 * semantic_score + w3 * need_fit_score` (default weights `0.50 / 0.30 / 0.20`, tunable via `ml/tune_weights.py`).
- Enforces the **hard ranking invariant**: `Not Eligible` candidates are placed in tier `0` below `Eligible`/`Partially Eligible` candidates in tier `1`, regardless of semantic similarity.
- Supports **FR16 AND filters** (`state`, `sector`, `benefit_type`, `level`) and a non-destructive **What-If Simulator** (`POST /api/v1/recommendations/what-if`).

### 7. Grounded RAG Explanations, Chat & Prompt-Injection Defence (`FR9`, `FR11`, `FR12`)
- `ml/prompt_guard.py` strips instruction-override and prompt-leakage patterns from both user queries and retrieved scheme text before any LLM call.
- `ml/rag.py` validates LLM JSON against `RagExplanationSchema` and runs `verify_explanation_grounding` (confirming every cited `chunk_id` exists in retrieved passages and every numeric claim appears in cited sources). On failure or outage, it falls back to a multilingual template citing official URLs and saying `"not stated in source"` for unverified fields.
- `ml/chat.py` maintains bounded session memory isolated by `(user_id, session_id)` for follow-up questions, cites chunks, and politely refuses out-of-scope or injection queries.

### 8. Shortlisting, Side-by-Side Compare, PDF Export & Monitoring (`FR13–FR15`)
- Save/unsave schemes (`UNIQUE(user_id, scheme_id)`), compare up to 4 schemes side-by-side (`POST /api/v1/compare`), and export valid multi-page PDFs (`GET /api/v1/export/pdf`).
- One-tap ratings (`1–5`) + comments auto-flag ratings `<= 2` for admin inspection on `/admin/metrics` alongside recommendation volume, average rating, `p95` latency, review queue count, and latest evaluation run results.

---

## Database Schema (15 Tables + Indexes)

Defined in [backend/app/models/](file:///C:/Users/RAMAN/.gemini/antigravity/scratch/schemematch/backend/app/models/__init__.py) and migrated via [0001_initial_schema.py](file:///C:/Users/RAMAN/.gemini/antigravity/scratch/schemematch/backend/alembic/versions/0001_initial_schema.py):

- `users`, `refresh_tokens`, `entrepreneur_profiles`
- `schemes` (index `ix_schemes_state_level_status` on `(state, level, status)`)
- `eligibility_criteria` (index `ix_eligibility_criteria_scheme_id` on `(scheme_id)`)
- `documents_required`, `source_documents`
- `scheme_chunks` (`PortableVector(384)` + PostgreSQL HNSW index `ix_scheme_chunks_embedding_hnsw` using `vector_cosine_ops`)
- `scheme_versions`, `recommendations`, `feedback`, `saved_schemes` (`UNIQUE(user_id, scheme_id)`), `audit_log`, `evaluation_runs`, `notifications`

---

## Repository Structure

```text
schemematch/
├── .github/workflows/ci.yml        # Backend pytest + coverage/fairness gates + frontend build CI
├── docker-compose.yml              # One-command Postgres (pgvector), Redis, Backend, Frontend, Ollama
├── .env.example                    # Environment configuration template
├── backend/
│   ├── alembic/                    # Alembic config & initial migration (pgvector + HNSW)
│   ├── app/
│   │   ├── api/v1/endpoints/       # auth, me, profiles, schemes, rules, recommendations, chat, engagement, admin_*
│   │   ├── core/                   # config, Argon2/JWT/Fernet security, PII-safe logging, rate limiter
│   │   ├── db/                     # SQLAlchemy 2 engine, session, PortableVector type
│   │   ├── models/                 # 15 ORM models
│   │   ├── schemas/                # Pydantic v2 request/response contracts
│   │   ├── scripts/                # idempotent seed loader & 150 synthetic profile generator
│   │   └── services/               # business logic, PDF export, caching, bulk CSV import
│   ├── data/
│   │   ├── pilot_schemes_template.json   # 18 Central + Punjab schemes (unprovided fields = TO_VERIFY)
│   │   ├── synthetic_profiles.json       # 150 diverse synthetic test profiles
│   │   └── ground_truth_template.csv     # Manual ground-truth labelling template
│   └── tests/                      # 41 unit, integration, migration, security & load tests
├── frontend/
│   ├── messages/{en,hi,pa}.json    # Complete English, Hindi & Punjabi UI translations
│   ├── public/{manifest.json,sw.js}# PWA manifest & offline caching service worker
│   ├── src/app/[locale]/           # Landing, Auth, Profile, Results, Scheme Detail, Compare, Saved, Chat, Helper, Admin
│   ├── src/components/             # Navbar, LanguageSwitcher, EligibilityBadge
│   └── tests/e2e.spec.ts           # Playwright E2E flow (register -> profile -> recommend -> save -> compare -> export)
├── ml/                             # embeddings, vector_store, retrieval, extractor, prompt_guard, rule_engine, ranker, tune_weights, rag, chat, llm_provider, rule_suggester
├── ingestion/                      # PDF/HTML/OCR extractors, token chunker, idempotent pipeline, RQ worker
├── eval/                           # classification/ranking/RAG/fairness metrics, SVG charts, ablation harness
├── infra/                          # Dockerfiles & postgres init.sql
└── docs/                           # openapi.json, dpdp_compliance.md, eval_report_template.md
```

---

## REST API (`/api/v1`)

Full OpenAPI 3.1 specification is exported at [docs/openapi.json](file:///C:/Users/RAMAN/.gemini/antigravity/scratch/schemematch/docs/openapi.json) and served live at `/docs`.

- **Auth & DPDP Privacy**: `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET/PUT/DELETE /me`, `GET /me/export`, `GET /me/notifications`, `POST /me/notifications/{id}/read`
- **Profiles & Extraction**: `POST /profiles/extract`, `POST /profiles/bulk-csv`, `POST/GET /profiles`, `GET/PUT/DELETE /profiles/{id}`
- **Schemes, Search & Rules**: `GET /schemes`, `GET /schemes/{id}`, `POST /schemes/search`, `POST /rules/evaluate`
- **Recommendations & Simulator**: `POST /recommendations`, `GET /recommendations/{id}`, `POST /recommendations/what-if`, `POST /recommendations/{id}/feedback`
- **Chat, Save, Compare & Export**: `POST /chat`, `POST/GET /saved`, `DELETE /saved/{scheme_id}`, `POST /compare`, `GET /export/pdf`
- **Admin**: `GET/POST /admin/schemes`, `GET/PUT /admin/schemes/{id}`, `POST /admin/schemes/{id}/verify|deactivate|activate|suggest-criteria`, `GET /admin/schemes/{id}/versions`, CRUD `/admin/criteria` & `/admin/documents`, `POST /admin/sources` & `/admin/sources/upload`, `POST /admin/sources/{id}/ingest`, `POST /admin/reindex`, `GET /admin/review-queue`, `POST /admin/links/check`, `GET /admin/audit-log`, `GET /admin/metrics`, `POST /admin/eval/run`

---

## Setup & Running Locally

### Option 1: Docker Compose (Full Stack with PostgreSQL + pgvector + Redis)

```bash
cp .env.example .env
docker compose up --build
# Optional local open-source LLM via Ollama:
# docker compose --profile llm up --build
```

### Option 2: Manual Local Development

**1. Backend (FastAPI + SQLite/PostgreSQL)**
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python -m app.scripts.seed
uvicorn app.main:app --reload --port 8000
```

**2. Frontend (Next.js 15)**
```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000/en** (or `/hi`, `/pa`) and API Swagger docs at **http://localhost:8000/docs**.

---

## Testing, Evaluation Harness & Observed Results

### Run All Backend Tests & Coverage
```bash
cd backend
pytest -v --cov=app --cov=ml --cov=ingestion --cov=eval --cov-report=term-missing
```
Observed suite results:
- **41 passed in 10.81s**, **89% overall coverage**
- `ml/rule_engine.py`: **95%** coverage (`>= 80%` CI gate)
- `ml/ranker.py`: **97%** coverage (`>= 80%` CI gate)
- Load test (`test_recommendation_p95_latency_under_load`): hybrid `p95 < 5000 ms`, rules-only `p95 < 1000 ms`

### Run Evaluation & Fairness Harness
```bash
cd backend
PYTHONPATH=..:. python -m eval.harness
```
Observed benchmark results across 60 diverse synthetic profiles (`eval/reports/latest_eval.md`):
- **Hybrid Eligibility Accuracy**: `100.00%` (target `>= 90%`)
- **Hybrid Precision@5**: `0.9167` (target `>= 0.75`, compared against Semantic-Only `0.4233` and Rules-Only `0.9500`)
- **Hybrid MRR / nDCG@5**: `0.9750` / `0.9574`
- **RAG Citation Correctness / Hallucination Rate**: `100.00%` / `0.00%`
- **Fairness Gate (`<= 5%` max group accuracy gap across gender, social category, region, and language)**: **Passed (`True`)**

### Run Frontend Typecheck, Build & Playwright E2E
```bash
cd frontend
npm run typecheck
npm run build
# With backend & frontend running:
npx playwright test
```

---

## How the Project Was Built (10-Phase Engineering Roadmap)

1. **Phase 1 — Foundation & Auth**: Scaffolded monorepo (`frontend/`, `backend/`, `ml/`, `ingestion/`, `eval/`, `infra/`, `docs/`), Docker Compose, 15-table Alembic schema with `pgvector` HNSW index, Argon2id + rotating JWT auth, RBAC, and DPDP consent/export/cascade-delete.
2. **Phase 2 — Scheme Repository & Pilot Seed**: Implemented scheme/criteria/document/source CRUD, immutable `SchemeVersion` snapshots, soft-deactivation + saved-user alerts, link checker, review queue, 18 `TO_VERIFY` pilot scheme templates, and 150 synthetic test profiles.
3. **Phase 3 — Ingestion & Vector Search**: Built PDF/HTML extractors with OCR fallback, 300–500 token chunker, swappable `pgvector`/`FAISS`/`Chroma` adapters, `BM25Okapi` + RRF hybrid retrieval, and Redis/in-memory query caching.
4. **Phase 4 — Deterministic Rule Engine**: Implemented all 9 data-driven rule operators, deterministic eligibility labels, counterfactual missing-info label impacts, document readiness %, and preview endpoint.
5. **Phase 5 — Multilingual NLP Extractor & Profiles**: Built English/Hindi/Punjabi extractor with Indian numeral support, confidence scores, localized follow-ups, prompt-injection sanitization, and helper-managed profile APIs.
6. **Phase 6 — Hybrid Ranker & Recommendations**: Implemented `need_fit` scoring, hard tier-enforced `HybridRanker`, simplex weight tuner (`tune_weights.py`), FR16 AND filters, and non-destructive What-If Simulator.
7. **Phase 7 — Grounded RAG & Chat**: Built swappable `Ollama` / `OpenAI-compatible` / template providers, citation & numeric grounding verifier, and session-scoped RAG chat with out-of-scope and prompt-injection guards.
8. **Phase 8 — Multilingual WCAG-AA Frontend**: Built 10 Next.js 15 App Router pages with `next-intl` (`en`/`hi`/`pa`), voice input/read-aloud, low-bandwidth mode, and mobile-first accessible components.
9. **Phase 9 — Engagement, PDF Export & Metrics**: Implemented idempotent saving, 4-scheme side-by-side comparison, pure-Python multi-page PDF export, feedback flagging, change notifications, and admin metrics dashboard.
10. **Phase 10 — Extras, Hardening, Eval & CI**: Added helper CSV bulk import, non-auto-published admin NLP rule suggestions, PWA service worker, rate limiting & CSP headers, full evaluation/fairness harness + SVG charts, Playwright E2E spec, OpenAPI export, and GitHub Actions CI.
