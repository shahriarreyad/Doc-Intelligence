# API guide

Base URL: `http://localhost:8001` in local development (the API container maps 8001→8000). Interactive OpenAPI docs are at `/docs` (Swagger) and `/redoc`.

All endpoints except `/healthz`, `/readyz`, `/`, `POST /api/v1/auth/login`, `POST /api/v1/auth/token` and `POST /api/v1/auth/register` require `Authorization: Bearer <token>`.

## Conventions

- **Errors** always use one envelope:
  ```json
  {"error": {"code": "validation_error", "message": "Request validation failed", "details": [...]}}
  ```
  Common codes: `unauthorized` / `invalid_credentials` (401), `forbidden` (403), `not_found` (404), `already_processing` / `no_extraction` / `email_taken` (409), `file_too_large` / `too_many_files` (413), `unsupported_file_type` / `signature_mismatch` (415), `validation_error` / `invalid_value` / `invalid_field` (422), `rate_limited` (429), `storage_unavailable` (503).
- **Pagination**: `?page=1&page_size=20`. The response is `{"items": [...], "total": 123, "page": 1, "page_size": 20, "pages": 7}`.
- **Money** is returned as decimal strings with two decimals (`"1234.50"`), never floats. `null` means the value is not in the document.
- **Request ids**: every response has an `X-Request-ID` header (send your own to correlate logs).
- **Rate limits**: `RATE_LIMIT_PER_MINUTE` per client (default 120), and `UPLOAD_RATE_LIMIT_PER_MINUTE` for uploads and auth (default 30). Exceeding a limit returns `429` with `Retry-After`.
- **Roles**: `viewer` can read; `reviewer` can also upload, correct, approve, compare and reprocess; `admin` can also manage users.

## Authentication

```bash
# first registered user becomes admin (registration can be disabled with ALLOW_REGISTRATION=false)
curl -X POST localhost:8001/api/v1/auth/register -H 'content-type: application/json' \
  -d '{"email":"reviewer@example.com","password":"a-long-password","full_name":"Rae Viewer"}'

TOKEN=$(curl -s -X POST localhost:8001/api/v1/auth/login -H 'content-type: application/json' \
  -d '{"email":"reviewer@example.com","password":"a-long-password"}' | jq -r .access_token)
```

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/auth/register` | Create an account (`viewer` unless first user) |
| POST | `/api/v1/auth/login` | JSON login → `{access_token, token_type, user}` |
| POST | `/api/v1/auth/token` | OAuth2 password form (Swagger "Authorize") |
| GET | `/api/v1/auth/me` | Current user |
| GET | `/api/v1/auth/users` | List users (admin) |
| PATCH | `/api/v1/auth/users/{id}/role` | `{"role": "reviewer"}` (admin) |

## Documents

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/documents/upload` | Multipart, field `files` (repeatable, max `MAX_FILES_PER_UPLOAD`). Returns `202` with a per-file result |
| GET | `/api/v1/documents` | List. Filters: `status`, `file_type`, `document_class`, `review_status`, `batch_id`, `q` (filename / invoice number / supplier). Sort: `sort=created_at\|filename\|status\|size_bytes\|processing_ms`, `order=asc\|desc` |
| GET | `/api/v1/documents/{id}` | Metadata, status and jobs |
| GET | `/api/v1/documents/{id}/result` | Extracted records with line items, evidence, confidence, validation issues, comparisons and corrections |
| GET | `/api/v1/documents/{id}/text` | Per-page extracted text, source (`digital` / `ocr:tesseract` / `spreadsheet` / `csv`), OCR confidence, page errors |
| GET | `/api/v1/documents/{id}/history` | Audit events |
| GET | `/api/v1/documents/{id}/jobs` | Processing attempts |
| GET | `/api/v1/documents/{id}/file` | Original file (authenticated download) |
| GET | `/api/v1/documents/{id}/pages/{n}/image?dpi=110` | PNG render of a PDF page or image |
| GET | `/api/v1/documents/{id}/pages/{n}/words` | Word boxes for a page: `{page_number, source, aligned, words:[{t, c, b:[x0,y0,x1,y1] normalised 0..1, l}]}`. Empty for pages past `EVIDENCE_WORD_PAGES`, and for spreadsheets. `aligned=false` when OCR rotated the page |
| POST | `/api/v1/documents/{id}/reprocess?resume=false` | New processing job (`409` if one is active). `resume=true` continues from the last checkpoint |
| PATCH | `/api/v1/documents/{id}/corrections` | Human corrections and review actions (below) |
| DELETE | `/api/v1/documents/{id}` | Soft delete (kept in the audit trail) |

Upload example:

```bash
curl -X POST localhost:8001/api/v1/documents/upload -H "Authorization: Bearer $TOKEN" \
  -F files=@invoice.pdf -F files=@invoice-export.xlsx
```

```json
{
  "batch_id": "6c0f…",
  "accepted": 2, "rejected": 0,
  "items": [
    {"filename": "invoice.pdf", "accepted": true, "document_id": "1b9e…", "job_id": "a41c…", "duplicate_of": null, "error": null},
    {"filename": "invoice-export.xlsx", "accepted": true, "document_id": "77d2…", "job_id": "c03a…", "duplicate_of": null, "error": null}
  ]
}
```

Each file in a batch is checked on its own: a rejected file returns `accepted: false` with an error code (`unsupported_file_type`, `signature_mismatch` for a renamed executable, `empty_file` or `file_too_large`) and does not affect the others. An identical file that was already uploaded is accepted, and its `duplicate_of` points to the earlier document.

Correction example:

```bash
curl -X PATCH localhost:8001/api/v1/documents/$DOC/corrections -H "Authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{
    "invoice_id": "'$INV'",
    "fields": {"total": "1180.00", "currency": "EUR"},
    "line_items": [{"position": 2, "amount": "250.00"}, {"position": 5, "delete": true},
                   {"description": "Freight", "quantity": "1", "unit_price": "30.00", "amount": "30.00"}],
    "action": "approve",
    "reason": "Total misread by OCR; verified against the original"
  }'
```

Every changed value is stored in `corrections` with its old value, new value, user and reason. The record is validated again, edited fields become `human_verified_fields`, and `original_extraction` is left untouched. `action` (`approve` | `reject` | `flag`) sets the review status.

## Jobs and history

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/jobs/{id}` | Status, stage, progress, pages done/total, attempt, peak memory, error |
| GET | `/api/v1/jobs?status=FAILED` | List jobs |
| GET | `/api/v1/history?event=correction&document_id=…` | Audit trail across documents |

## Verification

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/verification/compare` | `{"source_document_id", "target_document_id", "source_invoice_id"?, "target_invoice_id"?}` |
| GET | `/api/v1/verification` | List (`status`, `comparison_type`, `relationship`, `requires_review`) |
| GET | `/api/v1/verification/{id}` | Field-by-field results |
| POST | `/api/v1/verification/{id}/review` | `{"action": "approve\|reject\|flag", "reason": "…"}` |

The response includes `status` (MATCH / MISMATCH / NOT_COMPARABLE / NEEDS_REVIEW), `relationship_type` (duplicate, near_duplicate, conflict, reconciled, discrepancy), `match_strategy`, `similarity_score`, and `results[]` with `field`, `source_value`, `target_value`, `difference` and `explanation`.

## Search, review, analytics

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/search` | `q`, `mode=keyword\|semantic`, and filters `invoice_number`, `supplier`, `customer`, `date_from`, `date_to`, `min_total`, `max_total`, `currency`, `file_type`, `document_class`, `status`. The response includes `note` when embeddings are hashing-based (lexical, not semantic) |
| GET | `/api/v1/review/queue?include_resolved=false` | Records needing human review, with their issues |
| GET | `/api/v1/validation/issues?rule_id=TOTAL_MISMATCH&status=FAIL` | Issues with per-rule counts |
| GET | `/api/v1/corrections` | All corrections |
| GET | `/api/v1/analytics/overview` | Live dashboard statistics (computed from the database on each call) |
| GET | `/api/v1/system/info` | Runtime configuration: LLM provider and whether it is a real LLM, OCR engines, queue, storage, limits. No secrets |

## Health

| Path | Meaning |
|---|---|
| `/healthz` | Process is up (used by Render health checks) |
| `/readyz` | Database, storage and broker reachable. `503` with per-check details otherwise |
