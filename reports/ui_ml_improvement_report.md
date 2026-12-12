# DocuMind AI: UI and ML improvement pass

**Baseline:** commit `bc1c5f9`, tag `checkpoint/pre-ui-ml-pass`.
**This pass:** commits `28b626d`, `15c2a5b` and the final commit that adds this report.

Every number below comes from these files:
- `reports/evaluation_results.json` (after) and `data/evaluation/evaluation_results_before.json` (before), both produced by `scripts/evaluate.py`;
- the error-analysis files from `scripts/error_analysis.py`;
- the combined file `reports/before_after_metrics.json`, produced by `scripts/before_after.py`.

All extraction results are **deterministic (no LLM)**. No API key was configured, so real-LLM evaluation was **not performed**.

## 1. UI improvements

**Design system** (`frontend/tailwind.config.ts`, `globals.css`):
- **Colours:** background #F7F8F6, surface #FFFFFF, text #202923, secondary text #737C75, primary green #286747, border #E5E9E5, error #C74747, warning #B7791F.
- **Type:** one typeface (Inter via `next/font`), tabular numbers throughout.
- **Removed:** the gradients, blur and glow of the old login screen and logo; heavy shadows (cards now use a 1 px border); decorative icons in stat tiles, badges and empty states.
- **Status badges:** a small coloured dot plus text, so colour is never the only signal.

**Navigation:**
- Sidebar items are grouped: Dashboard; Documents (Upload, Library, Search); Assurance (Validation, Verification, Review); System (History, Settings).
- Clear active state (`aria-current`).
- Mobile: a slide-in drawer that closes with Escape or a backdrop tap; the top bar shows the current page name.

**Responsive:**
- Every page was checked at 1440 px and 390 px with Playwright screenshots (`frontend/e2e/screens.spec.ts`; it runs only when `SCREEN_DIR` is set).
- Tables scroll horizontally on small screens.

**States:** loading skeletons, empty states (with different copy for "no data" and "filters exclude everything") and error states with retry on every data view.

## 2. Pages redesigned

| Page | Changes |
|---|---|
| Dashboard | One KPI strip: total, processed, needs review, failed, success rate, median and p95 processing time with sample count. 14-day activity chart. Pipeline-status bars. Recent documents table. **Recent validation issues** (new, from `/validation/issues`). Most frequent issues, extraction methods, configuration. Every figure comes from the API; an empty database shows an empty state, not zeros dressed as data. |
| Document Library | Type tags, document-class column and filter (new), status and file-type filters, "clear filters", sortable columns with `aria-sort`, rows-per-page selector, "x–y of n" pagination. |
| Document Inspector | Split view with a sticky preview on the left: page navigation, zoom, reset, download, and an "Extracted text" tab. Fields on the right. **Selecting a field outlines its word boxes on the page image** (OCR or PDF text layer) and highlights its evidence in the text tab. If the value cannot be located, the UI says so instead of guessing. Shows the field-status summary (Auto-accepted, Needs review, Missing, Conflicted), each field's status with its reasons as a tooltip, and hybrid-mode conflicts ("Rules read X; LLM read Y"). Clicking a validation issue selects its field. |
| Manual Review | Queue filter, item count, selected-row marker, field-status summary, issue list with differences. **Per-record correction history** (old → new, reason, time). Save and approve feedback shown as a status message. |
| Upload | Plain drop zone with drag state, client and server validation notes. **Batch summary** (ready, uploading, processing, completed, needs review, failed, rejected), counted from the rows. Batch processing progress. **Retry all failed uploads**. Per-file status, retry, reprocess and open. |
| Verification, Validation, Search, History, Settings, Login, OCR text, JSON | Moved to the new tokens and components. Selected states are subtle tints instead of solid navy. The comparison table was restyled. The login no longer uses gradient or blur. |

All `data-testid`s, form labels and messages used by the tests were kept.

## 3. ML / OCR improvements

| Area | What was built | Where |
|---|---|---|
| Document classifier | Weighted, named features per class (invoice / receipt / statement / ledger / unknown). The score and the features that fired are stored as evidence in `documents.metadata.classification`. Prose such as "not a real invoice" is ignored. | `app/processors/classifier.py` |
| Type-aware routing | Receipts go to receipt rules; invoices, statements and unknowns go to the invoice rules; spreadsheets go to spreadsheet rules (unchanged). | `InvoiceExtractor._rules` |
| Receipt extraction | Candidate scoring for total, merchant, date, subtotal, tax, discount, receipt number and line items (details in `error_analysis.md` §2). Never "largest number" or "first company-like line". Ambiguity lowers confidence and adds a warning naming the alternatives. | `app/extraction/receipt.py` |
| Extraction modes | `EXTRACTION_MODE=auto` (previous behaviour, the default), `deterministic` (never calls an LLM), `llm`, or `hybrid`. Hybrid keeps the deterministic value, records the LLM value, and marks disagreements `CONFLICTED`. An LLM value fills a gap only if it is grounded in the source text, and its confidence is capped at 0.6. | `invoice_extractor.py`, `merge_hybrid` |
| LLM safeguards (already present, now covered by mode tests) | Strict JSON schema, timeouts, retries on 429/5xx/timeouts, input bounded by `LLM_MAX_INPUT_CHARS` and relevance-selected pages, token and cost accounting, `PROMPT_VERSION`, a grounding check on every value. There is no explicit output-token cap; the schema bounds the output. | `llm_provider.py`, `prompts.py` |
| Field status | `AUTO_ACCEPTED`, `NEEDS_REVIEW`, `MISSING` or `CONFLICTED`, computed from measurable signals (see below). LLM self-confidence never accepts a field. Recomputed after every correction. | `app/services/field_status.py` |
| Layout-aware OCR output | Tesseract word text, box (0..1), confidence and line are kept (`OcrWord`). Digital PDF pages get the same structure from PyMuPDF. Stored for the first `EVIDENCE_WORD_PAGES` (50) pages. Served by `GET /documents/{id}/pages/{n}/words`. | `ocr.py`, `pdf_processor.py`, `documents.py` |
| OCR robustness | Split thousands groups joined (`20 ,000` → `20,000`). 180° retry on low-confidence pages, kept only if confidence rises by more than 10; boxes are mapped back to the unrotated page. The OCR engine abstraction (Tesseract primary, PaddleOCR optional) is unchanged. | `ocr.py` |
| Evaluation tooling | Per-field error categories (`error_analysis.py`), OCR variant experiment (`ocr_experiment.py`), strict line-item metric, classification distribution and auto-accept precision/coverage in `evaluate.py`, and `before_after.py`. | `scripts/` |

**Signals used for field status:**
- grounding: the value is found in the source text;
- ambiguity: date day/month order;
- the rule score, at the same 0.5 cut-off as the validation engine's LOW_CONFIDENCE rule, or, for amounts, a total that reconciles arithmetically;
- the page's OCR confidence against `OCR_MIN_CONFIDENCE`;
- validation rules that touch the field;
- agreement between methods.

**OCR engine research.** These figures come from the projects' documentation; nothing was downloaded or benchmarked, and sizes are approximate.

| Engine | Model size | CPU / GPU | Licence | Fit here |
|---|---|---|---|---|
| PaddleOCR (PP-OCR mobile det+rec) | ~10–20 MB of models; `paddlepaddle` wheel is large (~100 MB+) | CPU-capable | Apache-2.0 | Best lightweight candidate for photo receipts. Already pluggable (`OCR_PRIMARY_ENGINE=paddle`). Not adopted, because it was not installed or measured here |
| docTR (Mindee) | ~100 MB+ (DBNet ResNet-50 + CRNN) | CPU works, slow; GPU recommended | Apache-2.0 | Heavier than PaddleOCR for similar use |
| LayoutLMv3 | base ~133 M params (~500 MB) | GPU for training | Weights CC BY-NC-SA 4.0 (non-commercial) | Needs OCR input plus fine-tuning; the licence blocks commercial use |
| Donut | ~200 M params (~800 MB) | GPU recommended; CPU takes seconds per image | MIT | OCR-free; a CORD fine-tuned checkpoint exists, but it is too heavy for the Render free tier |

**Decision:** keep Tesseract. Four Tesseract variants were measured on the development splits and none won on every measure (`error_analysis.md` §4). The brief forbids replacing it without a measured improvement.

## 4. Errors fixed

The full list with real OCR examples is in `reports/error_analysis.md` §1. The ones with the largest effect:
- last number on a total line taken as the total (`Total: 80.91 0.00` → 0.00);
- "TOTAL INCLUDES 6% GST 1.81", rounding adjustments and "excluding GST" lines accepted as totals;
- currency-prefixed labels (`Total Rp 39.600`) losing their amount;
- lower-case stamps and registration numbers chosen as the merchant;
- OCR-damaged legal suffixes (`SON BHD`);
- OCR-split thousands groups;
- receipts classified as invoices or unknown and sent to invoice rules;
- receipt line items never extracted.

## 5. Before / after metrics

Datasets are reported separately. The public test splits were held out during tuning.

### Public test splits (100 samples each)

| Dataset | Metric | Before | After |
|---|---|---|---|
| SROIE | total accuracy (P / R / F1) | 49% (58.3 / 49.0 / 53.3) | **71%** (76.3 / 71.0 / 73.6) |
| SROIE | supplier exact | 36% | **55%** |
| SROIE | supplier fuzzy ≥ 90 | 42% | **64%** |
| SROIE | date accuracy (P / R / F1) | 75% (90.4 / 75.0 / 82.0) | **81%** (93.1 / 81.0 / 86.6) |
| SROIE | OCR CER / WER (mean) | 0.319 / 0.607 | **0.280 / 0.574** |
| SROIE | OCR word-bag F1 | 77.7% | **80.6%** |
| SROIE | mean latency per image | 1.61 s | 2.01 s (180° retry on low-confidence scans) |
| CORD | total accuracy (P / R / F1) | 41% (57.1 / 37.9 / 45.6) | **45%** (65.1 / 43.2 / 51.9) |
| CORD | subtotal F1 | 40.8% | **46.8%** |
| CORD | tax F1 | 18.9% | **25.9%** |
| CORD | **line items, strict** (amount + description ≥ 70) | 0 / 251, F1 0 | **66 / 251, P 53.7%, R 26.3%, F1 35.3%** |
| CORD | line items, amount only | 0 / 251 | 74 / 251, P 60.2%, R 29.5%, F1 39.6% |
| CORD | mean latency per image | 2.05 s | 2.79 s |
| FATURA2 | OCR word-bag F1 (no field labels in this mirror) | 77.2% | 77.2% (unchanged; digital invoices) |

All processing succeeded: 0 failures in every set, before and after.

**Accuracy of the AUTO_ACCEPTED status (new):**

| Dataset | Field | Coverage (share of labelled fields auto-accepted) | Precision of auto-accepted |
|---|---|---|---|
| SROIE | date | 56% | 92.9% |
| SROIE | total | 58% | 86.2% |
| SROIE | supplier | 73% | 68.5% |
| CORD | total | 7.4% | 100% (7 of 7) |

**Reading:**
- On SROIE, an auto-accepted supplier is wrong almost a third of the time, so `AUTO_ACCEPTED` must not be read as "verified" for receipt merchant names.
- On CORD, almost nothing is auto-accepted because photo OCR confidence is low. That is the intended behaviour: unreliable pages go to review.

### Synthetic (730 documents, 8 formats). These figures are not comparable with the public ones

| Metric | Before | After |
|---|---|---|
| Processing failures | 0 | 0 |
| Core-field document accuracy | 92.7% | 92.7% |
| Line-item F1 | 98.86% | 98.82% (scanned PDFs matched 449 vs 451 of 493 rows) |
| Issue detection | 18/18, 0 false alarms on 120 clean | 18/18, 0 false alarms on 120 clean |
| Ledger tampering / cross-format reconciliation | 3/3; 120/120 | 3/3; 120/120 |

The two scanned-PDF rows are a small regression, most likely from the OCR text-normalisation change. It is reported, not hidden.

### 1,000-page PDF (real API and pipeline)

| | Before | After |
|---|---|---|
| Status | COMPLETED | COMPLETED |
| Pages processed | 1,000 | 1,000 |
| Wall time | 11.9 s | 12.6 s |
| Peak RSS | 411 MB | 335 MB |
| Invoice number / total correct | yes | yes |

Word boxes are capped at 50 pages, so the large-document workflow does not store per-word data for every page.

## 6. Did CORD line-item F1 improve?

Yes: from 0 to **35.3%** under a strict metric (amount equal and description token-set similarity ≥ 70), and 39.6% matching amounts only.

The evaluation schema itself was not at fault. Amounts in truth and prediction are both parsed by the same `to_decimal` (so `60.000` is 60000 on both sides), and the earlier 0% was real: no rows were predicted. The strict metric was added so that a matching price with the wrong item no longer counts.

Recall is limited mainly by OCR. Only 145 of 251 labelled row amounts appear in the OCR text at all.

## 7. Features that need API keys

| Feature | Key | Status |
|---|---|---|
| LLM extraction, `EXTRACTION_MODE=llm` | `OPENAI_API_KEY` (or a compatible endpoint) | Implemented and tested with the mock provider only. **Not evaluated against a real model.** |
| Hybrid extraction, `EXTRACTION_MODE=hybrid` | same | Implemented and tested with the mock provider only. Not evaluated. |
| True semantic search embeddings | `OPENAI_API_KEY` with `EMBEDDING_PROVIDER=openai` | Unchanged; hashing embeddings are the default |

Without a key, `llm` and `hybrid` fall back to rules and record a warning, or raise an error if `LLM_FALLBACK_TO_HEURISTIC=false`.

## 8. Database changes

**None to the schema.** No migration was added or edited; `alembic check` reports no differences. New data lives in existing JSON columns:
- `documents.metadata.classification`
- `extracted_texts.metadata.words`
- `invoices.quality.field_status`, `.conflicts` and `.low_confidence_pages`

Older rows without these keys keep working: the UI hides the status summary and the words endpoint returns an empty list.

## 9. Tests run

| Check | Result |
|---|---|
| Backend pytest, SQLite | 149 passed, 2 skipped (PostgreSQL-only) |
| Backend pytest, PostgreSQL 16 + pgvector (Docker) | 151 passed, 0 skipped |
| `alembic upgrade head && alembic check` (PostgreSQL) | No new upgrade operations detected |
| Ruff (`app`, `tests`, `scripts`) | All checks passed |
| Frontend ESLint / `tsc --noEmit` | Clean |
| Vitest | 23 passed (new: evidence matching, field status and selection in the editor) |
| `next build` | Compiled successfully |
| Docker images (api, worker, frontend) rebuilt; compose stack up | Healthy |
| Playwright E2E against Docker (upload, process, inspect, correct, compare) | Passed |
| Playwright visual capture (dashboard, library, inspector with evidence box, review, mobile) | Captured and reviewed |
| Full evaluation (synthetic, issues, SROIE, CORD and FATURA2 test, 1,000-page PDF) | 1,174 s, 0 failures |

`render.yaml` was not changed. The Docker build changes only application code; the images are built from the same Dockerfiles.

## 10. Remaining limitations

- **OCR dominates the errors on photo receipts.** CORD totals: 38 of the 54 labelled-and-wrong are OCR misses. A better engine (PaddleOCR) is the next step, but it is unmeasured here.
- **Merchant names.** Auto-accepted precision is only 68.5% on SROIE, and OCR damage beyond the legal suffix is not repaired.
- **CORD line-item recall is 26%.** Amounts without a thousands separator (`17500`) and rows split across OCR lines are not handled. The stored word boxes make a layout-based row grouper possible; it is not built.
- **Latency.** The 180° retry adds latency on low-confidence images (SROIE mean 1.6 → 2.0 s).
- **Untested model paths.** LLM and hybrid modes have not been measured on real models.
- **Evidence highlighting is unavailable when:**
  - a scan was rotated by OSD (the UI says so);
  - the page is beyond the first 50;
  - the document is a spreadsheet (it shows the parsed sheet instead).
- **Optimistic development numbers.** The development-split figures were used for tuning. Only the test-split figures should be quoted as estimates.

## Addendum: trained receipt-total model

After this pass, a learned model replaced the hand-set scoring for receipt totals. Full details are in [docs/MODEL_CARD.md](../docs/MODEL_CARD.md); raw numbers are in `reports/total_model_evaluation.json`.

- **Model:** gradient-boosted trees over 57 candidate features, with isotonic-calibrated confidence. It is exported to JSON and scored in pure Python, so the API has no new dependency.
- **Training data:** SROIE train (626) and CORD train (800).
- **Selection:** 5-fold GroupKFold cross-validation, plus CORD validation as a development check.

**Held-out test results** (document-level exact total; evaluated after training and selection were frozen):

| Test set | Receipt rules | Trained model | Difference (95% CI) | McNemar p |
|---|---|---|---|---|
| SROIE test, 361 | 68.7% | **78.4%** | +9.7 pt [+6.4, +13.3] | 7.9e-08 |
| SROIE test, the 261 never inspected | 67.8% | **76.3%** | +8.4 pt [+4.2, +12.6] | 1.1e-04 |
| CORD test, 95 labelled | 43.2% | **55.8%** | +12.6 pt [+6.3, +20.0] | 4.9e-04 |

**Pipeline evaluation** (`scripts/evaluate.py`, same 100-sample test sets as the tables above):
- SROIE total: 71% → **84%**.
- CORD total: 45% → **53%**.
- Auto-accepted SROIE totals: precision rose from 86.2% to **97.5%**, while coverage fell from 58% to 40%. A model total needs a calibrated confidence of ≥ 0.9 to auto-accept.
- **Unchanged:**
  - synthetic set: 730 documents, 0 failures, core accuracy 92.7%, line-item F1 98.8%;
  - issue detection: 18/18 found, 0 false alarms;
  - FATURA2;
  - every other field;
  - the 1,000-page PDF: COMPLETED in 12.5 s, extraction correct.
- **CORD mean latency:** 2.79 s → 2.96 s. Model inference takes about 9 ms for a 30-line receipt (measured), so most of the rise likely comes from OCR-time variance (the maximum was one 26.9 s sample).
