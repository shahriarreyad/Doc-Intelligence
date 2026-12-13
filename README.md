# DocuMind AI

**Live demo:** https://documind-frontend-lxyj.onrender.com (Render free plan: the first request after 15 idle minutes takes about a minute to wake the service).

DocuMind AI reads invoices, receipts and spreadsheets. It extracts their financial data, checks it, and cross-checks related documents. You upload PDFs (digital or scanned), images, Excel or CSV files. Each file is OCR'd when needed, and its fields and line items are extracted into structured data. Deterministic `Decimal` rules check the arithmetic. Duplicates, conflicts and PDF-vs-spreadsheet discrepancies are detected. A reviewer corrects and approves records in a split-screen inspector, and every change is audited.

![stack](https://img.shields.io/badge/FastAPI-Celery-blue) ![stack](https://img.shields.io/badge/PostgreSQL-pgvector-336791) ![stack](https://img.shields.io/badge/Next.js-15-black)

> **Honesty notes.** Without an API key, extraction uses a deterministic rule-based extractor. It is labelled `heuristic-rules` on every record and is never presented as an LLM. LLM extraction (OpenAI or any OpenAI-compatible endpoint) is implemented and unit-tested with a mocked transport, but it was **not** run against a real API for the evaluation. The project is deployed on Render's free plan (frontend https://documind-frontend-lxyj.onrender.com, API https://documind-api-o8us.onrender.com); see [docs/RENDER_DEPLOYMENT.md](docs/RENDER_DEPLOYMENT.md). "Semantic" search uses local hashing embeddings (lexical similarity) unless an embedding API is configured. All evaluation numbers come from `scripts/evaluate.py` runs on the machine described in the report.

## Contents

- [Features](#features)
- [Quick start (Docker)](#quick-start-docker)
- [Local development](#local-development)
- [Using it](#using-it)
- [Tests](#tests)
- [Datasets and evaluation](#datasets-and-evaluation)
- [Configuration](#configuration)
- [Project layout](#project-layout)
- [Documentation](#documentation)
- [Known limitations](#known-limitations)

## Features

- **Ingestion.** PDF (text layer or scanned), JPG/PNG/TIFF (multi-page, rotated, skewed), XLSX/XLS (formulas, merged cells, multiple sheets, ledgers) and CSV (encoding and delimiter detection). Uploads go through an allow-list plus a magic-byte check, size limits and sha256 duplicate detection, and each file in a batch is checked on its own.
- **OCR.** Tesseract with OpenCV preprocessing (denoise, CLAHE, deskew, threshold), orientation detection, per-page confidence and an optional PaddleOCR fallback. A failed page is recorded as failed and never skipped silently.
- **Large documents.** Pages are streamed in checkpointed batches; a retried job resumes from the last batch. Peak memory is tracked. Only the relevant pages reach the extractor. A 1,000-page PDF was processed end to end: see the [evaluation report](docs/EVALUATION_REPORT.md).
- **Extraction.** A provider-independent LLM layer (strict JSON schema, retries, cost tracking, versioned prompts, prompt-injection safeguards), a rule-based extractor for documents and a spreadsheet extractor. Every value carries its evidence text, page and confidence, and values not found in the source are flagged.
- **Validation.** Missing fields, line arithmetic, subtotal, tax and total (three compositions), sign and date sanity, ambiguous dates and currency evidence. Every issue stores expected, actual, difference and an explanation.
- **Cross-document verification.** PDF↔PDF, PDF↔Excel and invoice↔receipt comparisons, matched on invoice number or on supplier plus date or total. Each pair is classified as duplicate, near-duplicate, conflict, reconciled or discrepancy. Comparisons run automatically after processing or on request.
- **Review.** A queue of failing or uncertain records; an editor with evidence and confidence; corrections, approve, reject and flag actions. Every change is audited and the original extraction is kept.
- **Search.** PostgreSQL full-text search plus pgvector semantic search, with structured filters (supplier, number, dates, amount range, currency, type, status).
- **Dashboard.** 12 pages: dashboard, upload, library, inspector, OCR text, extraction, validation, verification, review, search, history and settings. All figures come live from the API.
- **Operations.** JWT auth with admin, reviewer and viewer roles; rate limits; request ids; health and readiness probes; Docker; a Render Blueprint; and CI.

## Quick start (Docker)

Requirements: Docker Desktop (or Docker Engine with Compose v2.24+).

```bash
cp .env.example .env
# set BOOTSTRAP_ADMIN_PASSWORD (and SECRET_KEY) in .env
docker compose up --build
```

| Service | URL |
|---|---|
| Dashboard | http://localhost:3000 (sign in with `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD`) |
| API + Swagger | http://localhost:8001/docs |
| PostgreSQL | localhost:5433 (`documind` / `documind`) |
| Redis | localhost:6380 |

The compose file maps the API to host port 8001 and Postgres/Redis to 5433/6380, to avoid clashing with services already on the default ports. Optional MinIO for S3-mode testing: `docker compose --profile s3 up`.

## Local development

Requirements: Python 3.12, Node 20+ (22 recommended), Docker (for Postgres + Redis), and Tesseract 5 (`apt install tesseract-ocr tesseract-ocr-osd`, `brew install tesseract`, or `winget install UB-Mannheim.TesseractOCR` on Windows; the Windows default path is auto-detected).

```bash
# 1. infrastructure
docker compose up -d db redis

# 2. backend
cd backend
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
cp ../.env.example ../.env                                # then edit SECRET_KEY / BOOTSTRAP_ADMIN_PASSWORD
alembic upgrade head
uvicorn app.main:app --reload --port 8001

# 3. worker (second terminal, same venv)
celery -A app.workers.celery_app worker --loglevel=INFO --concurrency=2
#   on Windows add: --pool=threads

# 4. frontend (third terminal)
cd frontend
npm install
npm run dev                                               # http://localhost:3000
```

No Redis? Set `QUEUE_MODE=local` to process documents in an in-process thread pool (development only).

## Using it

1. Sign in, then open **Upload** and drop files, or try the samples in `data/synthetic/` after generating them (below).
2. Watch the progress. Documents end as **Completed**, **Needs review** or **Failed** (with the reason).
3. Open a document. The inspector shows the original next to the extracted fields, evidence, confidence, validation issues, comparisons and history.
4. Fix values and **Save**, or **Approve**, **Reject** or **Flag** them. The record is validated again and the change is audited.
5. **Verification** lists the automatic comparisons. Compare any two documents manually there.
6. **Search** by keyword or semantically, with filters.

The API is documented in [docs/API_GUIDE.md](docs/API_GUIDE.md).

## Tests

```bash
cd backend
pytest -q                                                 # SQLite, no network, no API keys
TEST_DATABASE_URL=postgresql+psycopg://documind:documind@localhost:5433/documind_test pytest -q   # real PG + pgvector + migrations
ruff check app tests ../scripts

cd ../frontend
npm run lint && npm run typecheck && npm test             # Vitest component tests
npm run build
E2E_EMAIL=admin@documind.local E2E_PASSWORD=... npx playwright test   # needs API + worker running and generated synthetic data
```

The backend suite covers normalisation, validation rules, verification, processors (PDF, OCR, image rotation, Excel, CSV, corrupted files), LLM extraction (strict schema, invalid JSON, refusals, retries, injection, ungrounded values), security and storage, the queue modes, and API scenarios: upload, duplicate, conflict, PDF↔Excel, corrections, batch isolation, storage failure, pagination, rate limits and soft delete. The Playwright test drives upload → processing → inspection → correction → comparison through the real UI and backend.

## Trained model: receipt-total ranker

A gradient-boosted tree model, trained on 1,426 public receipts (SROIE + CORD), chooses a receipt's **total** from the amounts printed on it.

- **Features.** 57 per candidate: labels, position, size, and arithmetic such as subtotal + tax and cash − change. The API and the training script use the same feature code.
- **Grounded output.** The model only chooses among printed values, so its answer always appears in the document.
- **Calibrated confidence.** An isotonic map turns the score into P(correct). A model total is auto-accepted only at ≥ 0.9, and an ambiguous choice is sent to review.

| Held-out test set | Rules | Model | Difference (95% CI) |
|---|---|---|---|
| SROIE test (361 receipts) | 68.7% | **78.4%** | +9.7 pt [+6.4, +13.3], McNemar p = 8e-8 |
| CORD test (95 receipts) | 43.2% | **55.8%** | +12.6 pt [+6.3, +20.0], p = 5e-4 |

At confidence ≥ 0.9, auto-accepted totals were correct 98.3% (SROIE) and 100% (CORD) of the time.

Training and evaluation are in `scripts/train_total_model.py`; data, selection, calibration and limitations are in [docs/MODEL_CARD.md](docs/MODEL_CARD.md). The API needs no ML library: the model is a 391 KB JSON file scored in pure Python.

## Datasets and evaluation

```bash
python scripts/generate_invoices.py --count 120 --seed 42 --clean          # synthetic corpus + ground truth
python scripts/download_datasets.py --datasets sroie cord fatura2 --splits test --prepare 100
python scripts/evaluate.py                                                 # writes reports/ and docs/EVALUATION_REPORT.md
```

Sources, licenses and revisions are listed in [docs/DATASET_SOURCES.md](docs/DATASET_SOURCES.md). Results are in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md), with raw numbers in `reports/evaluation_results.json`. Synthetic and public results are reported separately. The pipeline never reads ground truth; only the scorer does, after extraction.

<!-- EVAL-SUMMARY:START -->
Latest run (rule-based extractor, **no LLM**, Tesseract 5.4, 12-thread Windows laptop; full details in the report). Rules were tuned on SROIE train and CORD validation; the numbers below are on the held-out test splits.

| Set | Result |
|---|---|
| Synthetic, 730 docs in 8 formats | 0 processing failures. Core-field document accuracy: digital PDF / XLSX / XLS / CSV 100%, PNG 91.7%, scanned PDF 87.5%, JPG 76.7%. Line-item F1 98.8% |
| Problematic docs | 18/18 expected findings detected; 0 false alarms on 120 clean invoices; 3/3 tampered ledger totals caught |
| SROIE test (100 real receipts) | Total 84% with the trained model (49% originally, 71% with the receipt rules), date 81%, supplier 55% exact; OCR CER 0.28 |
| CORD test (100 real receipts) | Total 53% with the trained model (41% originally, 45% with the rules), subtotal 57%; line items strict F1 35.3% (was 0%) |
| 1,000-page PDF via API | Completed in 12.5 s, peak RSS 327 MB, extraction correct |

Before/after comparison: [reports/ui_ml_improvement_report.md](reports/ui_ml_improvement_report.md) and `reports/before_after_metrics.json`. Error analysis with real examples: [reports/error_analysis.md](reports/error_analysis.md). Photo-receipt accuracy is still limited mainly by OCR.
<!-- EVAL-SUMMARY:END -->

## Configuration

All settings are environment variables, documented in [.env.example](.env.example). The important ones:

| Variable | Default | Notes |
|---|---|---|
| `EXTRACTION_MODE` | `auto` | `deterministic` (never calls an LLM), `llm`, or `hybrid` (rules kept, LLM disagreements marked CONFLICTED) |
| `TOTAL_MODEL_ENABLED` | `true` | trained receipt-total ranker ([model card](docs/MODEL_CARD.md)); `false` = rules only |
| `LLM_PROVIDER` | `heuristic` | `openai` / `openai_compatible` need `OPENAI_API_KEY`. `heuristic` is rule-based, not an LLM |
| `QUEUE_MODE` | `local` | `celery` in production |
| `STORAGE_BACKEND` | `local` | `s3` in production (Supabase Storage, R2, S3, MinIO) |
| `EMBEDDING_PROVIDER` | `hashing` | `openai` for true semantic search |
| `MONEY_TOLERANCE` | `0.02` | absolute tolerance for arithmetic checks (plus `MONEY_RELATIVE_TOLERANCE`) |
| `PDF_PAGE_BATCH_SIZE` | `25` | pages per checkpointed batch |
| `LLM_MAX_PAGES_FOR_EXTRACTION` | `6` | page budget sent to the extractor |

## Project layout

```
backend/
  app/
    api/v1/          REST endpoints (auth, documents, jobs, verification, search, analytics, review)
    processors/      PDF, image, OCR, Excel, CSV, routing/classification
    extraction/      LLM providers, prompts, schemas, rule-based + spreadsheet extractors, normalisation
    validation/      Decimal validation engine
    verification/    cross-document comparison engine
    services/        pipeline, jobs, reconciliation, corrections, search, history
    storage/         local + S3 storage
    workers/         Celery app and tasks
    models/          SQLAlchemy models
  alembic/           migrations (pgvector, FTS and HNSW indexes)
  tests/             unit + integration tests
frontend/            Next.js 15 dashboard (src/app, src/components, src/lib), Vitest + Playwright
scripts/             generate_invoices.py, download_datasets.py, evaluate.py
data/                datasets (gitignored; see data/README.md)
reports/             evaluation outputs
docs/                architecture, schema, API, datasets, deployment, evaluation, AI disclosure
render.yaml          Render Blueprint (free demo); render.production.yaml = paid production
docker-compose.yml   local stack
```

## Demo login

Both the local app (http://localhost:3000) and the hosted app (https://documind-frontend-lxyj.onrender.com) have the same public demo account, with the **reviewer** role (no admin rights):

| Email | Password |
|---|---|
| `demo@documind.local` | `DemoReviewer-2026` |

On the login page, click **Login as Demo** in the "Try Demo Account" box, or use **Copy Credentials**.

The account is created at API startup from the server settings `DEMO_ACCOUNT_EMAIL` and `DEMO_ACCOUNT_PASSWORD` (in `.env` locally; as environment variables on Render). An existing account is never modified. The login page reads the credentials from `GET /api/v1/auth/demo`, so nothing is hardcoded in the frontend. Leave both variables empty to disable the demo account.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Database schema and ER diagram](docs/DATABASE_SCHEMA.md)
- [API guide](docs/API_GUIDE.md)
- [Dataset sources](docs/DATASET_SOURCES.md)
- [Evaluation report](docs/EVALUATION_REPORT.md)
- [Render deployment](docs/RENDER_DEPLOYMENT.md)
- [AI disclosure](docs/AI_DISCLOSURE.md)
- [Testing report](docs/TESTING_REPORT.md)
- [Model card (receipt-total model)](docs/MODEL_CARD.md)
- [Submission checklist](docs/SUBMISSION_CHECKLIST.md)

### Demo

- Sample files: [demo-assets/](demo-assets/) (synthetic, fictional): invoices (digital, scanned, duplicate, inconsistent PDFs), receipts (JPG, PNG, TIFF), spreadsheets (XLSX, XLS, CSV). Regenerate with `python scripts/make_demo_assets.py`.
- [Sample data guide and expected outcomes](docs/SAMPLE_DATA_GUIDE.md)
- [Feature inventory](docs/DEMO_FEATURE_INVENTORY.md)
- [Demo testing guide](docs/DEMO_TESTING_GUIDE.md)
- [Demo recording guide (5-minute script)](docs/DEMO_RECORDING_GUIDE.md) and [recording checklist](docs/DEMO_RECORDING_CHECKLIST.md)
- Isolated demo environment: `sh scripts/reset_demo_db.sh`, then `python scripts/demo_dry_run.py --seed` (uses the `documind_demo` database; your normal data is untouched)

## Known limitations

- The default extractor is rule-based. It works well on clean, conventional layouts and degrades on unusual receipts (see the public-dataset results). Configure an LLM provider for better generalisation; validation and grounding still apply to LLM output.
- `hashing` embeddings are lexical, not semantic, and the API says so in search responses.
- OCR of scanned pages costs roughly 1-2 s per page on one CPU core. Very large scanned documents need a larger worker plan or more workers.
- The rate limiter is in-memory per API instance.
- Handwriting and non-Latin scripts are not targeted (Tesseract `eng` by default; add language packs via `TESSERACT_LANG`).
