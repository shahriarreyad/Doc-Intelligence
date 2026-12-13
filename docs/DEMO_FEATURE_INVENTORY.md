# Demo feature inventory

Inspected on 13 December 2026 from the code, the automated tests and a full dry run of the demo files through the running application (`scripts/demo_dry_run.py` → `demo-assets/verified_results.json`). Only the **Fully working** features are presented as finished in the recording.

## Fully working (implemented, covered by tests, and seen working in the dry run)

| # | Feature | Where | Evidence |
|---|---|---|---|
| 1 | Login with JWT; roles admin / reviewer / viewer (a viewer cannot upload or edit) | Login page; `/api/v1/auth/*` | `test_auth_required_and_roles`; dry-run login |
| 2 | Upload of PDF (digital and scanned), JPG, PNG, TIFF, XLSX, XLS, CSV; several files at once; per-file status; "Retry failed"; reprocess | Upload page | All 10 demo files accepted and processed |
| 3 | OCR with Tesseract 5 for scans and photos, including rotation handling and word boxes | Pipeline | Scanned invoice and 3 receipts read; JPG subtotal misread (see below) |
| 4 | Document classification (invoice / receipt / ledger / statement / unknown) with the evidence behind it | Library "Class" column, document page | invoice ×4, receipt ×3, ledger ×3 in the dry run |
| 5 | Invoice field extraction: number, date, supplier, customer, currency, subtotal, tax, total, line items | Document page → Fields | Digital and scanned invoices: every value exact; 34 and 5 line items |
| 6 | Receipt extraction: store, date, receipt no., subtotal, tax and total chosen by the **trained total model** (`receipt-rules+total-model`) | Document page | All 3 receipt totals correct |
| 7 | Spreadsheet and ledger extraction: one record per row | Document page "Record" selector | xlsx 5, xls 5, csv 6 records, all exact |
| 8 | Financial validation in Decimal arithmetic: TOTAL_MISMATCH, SUBTOTAL_MISMATCH, DATE_AMBIGUOUS, MISSING_CURRENCY, LOW_CONFIDENCE and others | Validation Center; document page | Inconsistent invoice: expected 947.16 vs 1000.00 |
| 9 | Per-field status: AUTO_ACCEPTED / NEEDS_REVIEW / MISSING / CONFLICTED, with reasons | Document page → Fields | Seen on every record |
| 10 | Duplicate detection by identical file (SHA-256) and by the same invoice content (supplier + invoice number + date + total) | Upload page ("Identical file already uploaded"); issues `DUPLICATE_FILE` / `DUPLICATE_INVOICE` | Duplicate PDF flagged `DUPLICATE_INVOICE` |
| 11 | Cross-document verification, both automatic on upload and manual: PDF ↔ PDF, PDF ↔ Excel, Excel ↔ Excel, invoice ↔ receipt | Verification page; document page → Verification | PDF ↔ Excel MATCH and MISMATCH (1971.22 vs 2021.22); PDF ↔ PDF MATCH |
| 12 | Manual correction with a reason, automatic re-validation, approve / mark for review, audit trail and correction history | Document page → Fields; Manual Review | Total 1000.00 → 947.16 made validation PASS; Approve made it APPROVED |
| 13 | Evidence highlighting: clicking a field outlines its words on the page image | Document page | Verified earlier with Playwright on a digital PDF |
| 14 | Keyword search and filters (number, supplier, dates, amount range, currency, type, class, status) | Search page | "HOS-2025-04817", "Summit Peak", min total 1500 |
| 15 | Dashboard from real data: totals, success rate, processing times, 14-day activity, top issues, classes | Dashboard | `/analytics/overview` in the dry run |
| 16 | Processing history and jobs: every step recorded, failed jobs with retry | Processing History; document page → History | `test_scenario8_retry_failed_document` |
| 17 | Large documents: a 1,000-page PDF processed in about 12.5 s | Evaluation | `reports/evaluation_results.json` |

## Partially implemented (they work, with limits to state openly)

| Feature | What works | Limit |
|---|---|---|
| "Semantic" search | The mode exists and ranks documents by vector similarity | Without `OPENAI_API_KEY` it uses local hashing vectors: lexical similarity, not meaning. True semantic search needs `EMBEDDING_PROVIDER=openai` |
| Receipt line items | Single-line rows such as `MILK 1L 2 x 6.90 13.80` | Not extracted when the item name and its price are on separate lines, as on the demo receipts. Line-item F1 on the CORD dataset is 35% |
| Receipt currency | Taken from ISO codes or symbols directly before an amount (`RM32.75`) | "(RM)" in a label is not used as evidence, so a `MISSING_CURRENCY` warning appears |
| LLM extraction (`llm` / `hybrid` modes) | Implemented, with schema validation, grounding and conflict marking | Tested only with a mock provider; no API key, so **not evaluated** on a real model. The demo runs without an LLM |
| OCR on poor photos | Tesseract reads clean scans well | Misreads happen (the demo JPG subtotal 30.90 → 30.98). Validation catches inconsistent results, but cannot catch a misread that still balances |
| Statements | Classified as `statement` | Transactions are not extracted |
| Hosting | Live on Render's free plan | 0.1 CPU (a receipt takes about a minute), the service sleeps after 15 idle minutes, and uploaded files are lost on redeploy. Record locally |

## Not implemented (do not show)

- Bank-statement transaction extraction and reconciliation.
- Real-LLM extraction results: no key was available, so there are no measured LLM metrics.
- Multi-tenant organisations or workspaces, email or folder ingestion, export to accounting systems.
- Persistent file storage on the free hosted demo (S3 storage is supported in code, but not configured there).
