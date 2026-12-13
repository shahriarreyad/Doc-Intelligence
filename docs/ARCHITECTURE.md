# Architecture

## Overview

```mermaid
flowchart LR
    subgraph Browser
        UI[Next.js dashboard<br/>React Query, RHF + Zod]
    end
    subgraph API["FastAPI (stateless)"]
        R[REST /api/v1<br/>JWT auth, rate limits]
        V[Upload validation<br/>size, extension, magic bytes, sha256]
    end
    subgraph Worker["Celery worker"]
        P[Pipeline]
        PR[Processors<br/>PDF, image, Excel, CSV]
        OCR[OCR<br/>Tesseract, optional PaddleOCR]
        EX[Extraction<br/>LLM or rules]
        VA[Validation engine<br/>Decimal arithmetic]
        RC[Reconciliation<br/>duplicates, conflicts]
        EM[Embeddings]
    end
    DB[(PostgreSQL<br/>+ pgvector)]
    KV[(Redis / Key Value<br/>broker)]
    S3[(S3-compatible<br/>object storage)]
    LLM[[LLM provider<br/>optional]]

    UI -- HTTPS JSON --> R
    R --> V --> S3
    R -- enqueue job id --> KV --> P
    P --> PR --> OCR
    P --> EX -.-> LLM
    P --> VA --> RC
    P --> EM
    P <--> DB
    P <--> S3
    R <--> DB
```

The API never processes documents itself. It validates and stores the upload, writes a `documents` row and a `processing_jobs` row, and puts the job id on the queue. Workers do all heavy work. The browser polls job and document status through React Query, which polls only while a job is active.

## Processing pipeline

```mermaid
sequenceDiagram
    participant API
    participant Q as Queue
    participant W as Worker
    participant S as Storage
    participant DB
    API->>S: put(original bytes)
    API->>DB: documents (QUEUED) + processing_jobs
    API->>Q: process_document_task(job_id)
    Q->>W: deliver (acks_late, prefetch 1)
    W->>DB: job RUNNING, history "processing_started"
    W->>S: get(original)
    loop page batches of 25 (PDF)
        W->>W: text layer, else OCR (preprocess, Tesseract)
        W->>DB: upsert extracted_texts, checkpoint
    end
    W->>W: classify, select relevant pages, extract
    W->>W: normalise + grounding check
    W->>DB: invoices, line_items (original_extraction kept)
    W->>W: validation rules (Decimal)
    W->>DB: validation_errors, status
    W->>DB: reconciliation (duplicates, conflicts, PDF-Excel)
    W->>DB: embeddings, job COMPLETED / NEEDS_REVIEW
```

Stages and the components that implement them:

| Stage | Module | Notes |
|---|---|---|
| Upload checks | `app/services/file_validation.py` | Extension allow-list, magic-byte signature, size limit, empty file, sanitised filename, sha256 |
| Storage | `app/storage/` | `LocalStorage` for development (path-traversal guard), `S3Storage` for production (Supabase Storage, Cloudflare R2, AWS S3, MinIO). Keys are random and never derived from user input |
| Queue | `app/services/jobs.py`, `app/workers/` | `celery` (production), `local` (thread pool for a single-machine demo), `inline` (tests). Transient errors retry with backoff (max 3); permanent errors fail the job with a recorded reason |
| PDF | `app/processors/pdf_processor.py` | PyMuPDF streams pages one at a time. A page with (almost) no text layer is OCR'd. Page errors are isolated: one bad page is recorded and the document continues. Tables come from pdfplumber, limited to the first pages |
| Images | `app/processors/image_processor.py` | Verified with Pillow, EXIF orientation, multi-frame TIFF, Tesseract OSD rotation |
| OCR | `app/processors/ocr.py` | Preprocessing: grayscale, upscale, denoise, CLAHE, deskew, adaptive threshold. Tesseract `image_to_data` confidence; low confidence triggers a retry on the plain grayscale image; optional PaddleOCR fallback. OCR failures are recorded per page, never ignored |
| Excel / CSV | `excel_processor.py`, `csv_processor.py` | openpyxl reads cached values and formulas separately. Formulas are never evaluated, and a missing cached value is a warning. Merged cells, hidden sheets, header detection and key/value preamble splitting; CSV encoding and delimiter detection |
| Classification | `document_router.classify_document` | invoice / receipt / ledger / unknown |
| Extraction | `app/extraction/` | See below |
| Validation | `app/validation/engine.py` | See below |
| Reconciliation | `app/services/reconciliation.py`, `app/verification/engine.py` | Duplicate file (sha256), duplicate invoice, conflicting invoice, PDF-Excel discrepancy, invoice-receipt comparison |
| Search | `app/services/search.py`, `app/search/embeddings.py` | PostgreSQL full-text search (GIN), pgvector cosine search (HNSW), structured filters |

## Large documents

A 1,000-page document is never loaded into memory at once and is never sent whole to an LLM:

1. Pages are rendered and OCR'd one at a time inside batches of `PDF_PAGE_BATCH_SIZE` (25). Each batch is committed with a checkpoint, so a crash or retry resumes from the last committed batch.
2. Peak memory is sampled and stored on the job (`peak_memory_mb`).
3. For extraction, `select_relevant_pages` scores pages by invoice signals (labels, totals, amounts) and keeps at most `LLM_MAX_PAGES_FOR_EXTRACTION` pages and `LLM_MAX_INPUT_CHARS` characters. The first and last pages are always considered.
4. Embeddings are built from bounded chunks.
5. `MAX_PAGES_PER_DOCUMENT` (default 2000) rejects pathological files cleanly.

Measured results are in `docs/EVALUATION_REPORT.md`, section "Large document test".

## Extraction

```mermaid
flowchart TD
    A[ProcessedDocument] --> B{spreadsheet?}
    B -- yes --> S[spreadsheet-rules<br/>form layout, ledger, line tables]
    B -- no --> C{LLM configured?}
    C -- yes --> L[LLM provider<br/>strict JSON schema]
    L -- invalid / refused / error --> H
    C -- no --> H[heuristic-rules]
    L --> N
    S --> N
    H --> N[normalise_raw<br/>dates, currency, Decimal, grounding]
    N --> O[ExtractionOutcome<br/>method, model, prompt version, usage]
```

- **Provider-independent.** `LLMProvider` has implementations for OpenAI (Chat Completions with a strict `json_schema` response format), any OpenAI-compatible endpoint, and `MockProvider`. `MockProvider` is used only in tests and is never selected by default. Without an API key the system uses `heuristic-rules`, and every record says so (`extraction_method`), so rule output is never presented as LLM output.
- **Strict output.** The schema allows no extra fields and every field is an object `{value, evidence, confidence}`. Invalid JSON, schema violations, refusals and truncated output are rejected and retried. If they still fail, the system falls back to rules, or raises if `LLM_FALLBACK_TO_HEURISTIC=false`.
- **Versioned prompts.** `PROMPT_VERSION` and `EXTRACTION_VERSION` are stored on every record. Token usage and cost are stored in `llm_usage`.
- **Untrusted input.** Document text sits inside delimiters, and delimiter look-alikes in the text are neutralised. The system prompt tells the model to ignore instructions inside the document. Extraction is also checked against the source afterwards, so a successful injection still cannot become a verified value (next point).
- **Grounding.** Each extracted value must be found in the source text (several number and date spellings are tried). Values that are not found are listed in `quality.ungrounded_fields` and raise `UNGROUNDED_VALUE`, which forces review.
- **No invention.** Missing values stay `null`. A currency is set only from an ISO code or an unambiguous symbol: `$` and `¥` are never mapped to a currency. A tax rate is set only when a percentage is printed. Ambiguous dates such as 03/04/2024 are flagged as ambiguous.

### Classification, receipt rules and extraction modes

- **Classifier** (`processors/classifier.py`). Weighted, named text features vote for invoice, receipt or statement (for example `bill_to` or `due_date` against `cashier`, `cash_change` or `rounding`). Ledgers are detected separately. A class needs a score of at least 1.5, otherwise it is `unknown`. The label, the scores and the features that fired are stored in `documents.metadata.classification`.
- **Routing.** Receipts go to `receipt-rules` (`extraction/receipt.py`); invoices, statements and unknowns go to `heuristic-rules`; spreadsheets go to `spreadsheet-rules`. Receipt rules score candidate lines for total, merchant, date, subtotal, tax, discount and line items. They never take "the largest number". Ambiguity lowers confidence and adds a warning that names the alternatives.
- **Modes** (`EXTRACTION_MODE`):
  - `auto` (default): LLM if one is configured, otherwise rules.
  - `deterministic`: never calls an LLM.
  - `llm`: LLM first, rules on failure.
  - `hybrid`: rules and the LLM both run. The rules' value is kept, and disagreements are stored in `quality.conflicts`. An LLM value fills a gap only if it is grounded in the source text, with confidence capped at 0.6.
- **Trained total model** (`ml/total_ranker.py`). For receipts, a gradient-boosted tree ranker trained on SROIE and CORD chooses the total among the printed amounts. Its features come from the same code in training and serving. It is exported to JSON and scored in pure Python, so the API needs no ML library. Its confidence is an isotonic-calibrated P(correct), capped at 0.45 when the choice is ambiguous. On held-out test data it raised total accuracy from 68.7% to 78.4% (SROIE, 361 receipts) and from 43.2% to 55.8% (CORD). Details: [MODEL_CARD.md](MODEL_CARD.md). `TOTAL_MODEL_ENABLED=false` returns to rules only.
- **Field status** (`services/field_status.py`). Each core field is `AUTO_ACCEPTED`, `NEEDS_REVIEW`, `MISSING` or `CONFLICTED`. The status is based on grounding, date ambiguity, the rule score (0.5) or the model's calibrated confidence (0.9), or arithmetic corroboration, page OCR confidence, validation issues on the field, and method conflicts. It is stored in `quality.field_status` and recomputed after corrections. LLM self-reported confidence alone never yields `AUTO_ACCEPTED`.
- **Word boxes.** OCR (Tesseract `image_to_data`) and digital PDF text (PyMuPDF words) give `{t, c, b:[x0,y0,x1,y1] in 0..1, l}` per word. These are stored in `extracted_texts.metadata.words` for the first `EVIDENCE_WORD_PAGES` (50) pages and served by `GET /documents/{id}/pages/{n}/words`. The inspector uses them to outline a selected field's evidence on the page image.

## Validation

All arithmetic is in `Decimal`, outside the LLM, with tolerance `max(MONEY_TOLERANCE, |expected| × MONEY_RELATIVE_TOLERANCE)`.

| Rule | Check |
|---|---|
| `MISSING_*` | required fields (invoice number, date, supplier, total, currency) |
| `LINE_AMOUNT_MISMATCH` | quantity × unit price = line amount |
| `SUBTOTAL_MISMATCH` | Σ line amounts = subtotal |
| `TAX_MISMATCH` | subtotal (after discount) × rate = tax |
| `TOTAL_MISMATCH` | subtotal − discount + tax + shipping + other = total; three common compositions are tried, and the matching one is recorded |
| `LINE_SUM_TOTAL_MISMATCH` | lines vs. total when no subtotal is printed |
| `TOTAL_NOT_VERIFIABLE` | not enough components to check the total |
| `NEGATIVE_*`, `DATE_IN_FUTURE`, `DATE_IMPLAUSIBLE`, `DATE_AMBIGUOUS` | sanity checks |
| `UNGROUNDED_VALUE`, `LOW_CONFIDENCE` | extraction quality |
| `DUPLICATE_FILE`, `DUPLICATE_INVOICE`, `CONFLICTING_INVOICE`, `RECONCILIATION_MISMATCH` | cross-document (reconciliation) |

Every issue stores expected, actual, difference, evidence and a plain-language explanation. Overall status is the worst outcome: FAIL > NEEDS_REVIEW > WARNING > PASS. FAIL and NEEDS_REVIEW records go to the manual review queue.

## Cross-document verification

`VerificationEngine.compare(a, b)` first anchors two records on the same normalised invoice number. Failing that, it anchors on the same supplier plus the same date or total. It then compares fields with type-aware rules: money within tolerance, normalised names, ISO dates, line items matched by description similarity and amount. The result is MATCH, MISMATCH, NOT_COMPARABLE or NEEDS_REVIEW, with a relationship: duplicate, near_duplicate (text similarity ≥ `NEAR_DUPLICATE_THRESHOLD`), conflict, reconciled or discrepancy. After every processed document, related documents are compared automatically. Users can also compare any two documents from the UI or the API.

## Security

- JWT (HS256) access tokens and bcrypt password hashes. Roles: `admin` (users and roles), `reviewer` (upload, correct, approve, compare) and `viewer` (read only). The first registered user, or the bootstrap admin from env, is the admin.
- Rate limits: a global per-client limit and a stricter limit for uploads and auth. The limiter is an in-memory sliding window per instance. Behind several API instances, use a shared limiter at the edge.
- Security headers, a request id on every response, and CORS restricted to configured origins.
- Uploads: allow-list plus magic-byte check (a renamed `.exe` is rejected), size limit, sanitised filenames, random storage keys and path-traversal protection. Files are served only to authenticated users through the API.
- Secrets come only from environment variables. Production refuses to start with the development `SECRET_KEY`.
- Document text is treated as untrusted and is never executed, rendered as HTML or followed as instructions.

## Frontend

Next.js 15 App Router, TypeScript, Tailwind with shadcn-style primitives on Radix, TanStack Query, React Hook Form + Zod and Recharts. Pages: Dashboard, Upload, Library, Document inspector (split view), OCR text viewer, Extraction results, Validation center, Cross-document verification (list and detail), Manual review, Search, Processing history, Settings. All figures come from the API, and empty states are shown instead of placeholder numbers.

## Deployment topology (Render)

The frontend runs as a web service, the API as a web service and the worker as a background worker, with Render PostgreSQL (pgvector) and Render Key Value. All of them are defined in `render.yaml`. Documents live in external S3-compatible storage, because Render instance filesystems are ephemeral and not shared between the API and the worker. See `docs/RENDER_DEPLOYMENT.md`.
