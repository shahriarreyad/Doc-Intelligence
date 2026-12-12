# Error analysis: real receipts (SROIE, CORD)

This analysis covers the deterministic pipeline only (Tesseract OCR + rules). No LLM was used: no API key was configured, so no real-LLM result exists and none is reported.

It was produced with `scripts/error_analysis.py`, which runs the real pipeline on prepared samples and then compares the output with the labels. Labels are read only after extraction.

Each field of each sample is assigned to one category:

| Category | Meaning |
|---|---|
| correct | predicted value equals the label (Decimal equality for money, date equality, normalised exact match for names) |
| wrong_selection | the correct value **is present in the OCR text** but a different candidate was chosen |
| ocr_miss | the correct value is **not present** in the OCR text, so no extractor could select it |
| missing | the value is in the OCR text but nothing was extracted |
| not_labelled | the dataset has no label for this field on this sample |

This split separates OCR problems from extraction problems. Only `wrong_selection` and `missing` can be fixed by extraction logic; `ocr_miss` needs better OCR.

## Data and protocol

| Purpose | Split | Samples |
|---|---|---|
| Tuning (development) | SROIE train, CORD validation | 100 each |
| Reporting (held out) | SROIE test, CORD test | 100 each |

All rule changes were derived from development-split failures. The test splits were run once before the pass and once after the rules were frozen. The one bug found on the development split while the final run was being prepared is described below.

## 1. Baseline (before this pass), test splits

| Split | Field | correct | wrong_selection | ocr_miss | missing | not_labelled |
|---|---|---|---|---|---|---|
| SROIE test | total | 49 | 29 | 15 | 7 | – |
| SROIE test | supplier | 36 | 34 | 30 | – | – |
| SROIE test | date | 75 | 2 | 21 | 2 | – |
| CORD test | total | 36 | 9 | 42 | 8 | 5 |
| CORD test | subtotal | 20 | 5 | 30 | 9 | 36 |
| CORD test | tax | 5 | 1 | 22 | 13 | 59 |

- **Line items, CORD test:** 251 labelled rows, 0 predicted. The amounts of 142 of those rows were present in the OCR text, so the extractor, not only the OCR, was failing.
- **Classification:** SROIE test was 43 invoice / 48 receipt / 9 unknown; CORD test was 95 unknown / 5 receipt. Receipts were routed to invoice rules.

### Root causes found on the development splits (real examples)

All examples are OCR lines as Tesseract produced them.

| # | Example (sample, OCR line) | Before | Cause |
|---|---|---|---|
| 1 | sroie-train-00003 `Total: 80.91 0.00` | total `0.00` | The last number on a total line was taken; it should be the first amount after the label |
| 2 | sroie-train-00009 `TOTAL INCLUDES 6% GST 1.81` | total `1.81` | The tax-inclusion note was accepted as a total |
| 3 | sroie-train-00021 `TOTAL: 4.60 0.28` | total `0.28` | Same as #1 |
| 4 | sroie-train-00003/00005/00006 handwritten stamp `tan woon yann`, `tan chay yee` | supplier = the stamp | The first text line was taken as the supplier; lower-case stamps and signatures sit above the letterhead |
| 5 | sroie-train-00014 `($A0264199-1) TOSA` and sroie-train-00023 `(001451637-M)` | supplier = registration number | Registration-number lines were not excluded |
| 6 | sroie-train-00037 `WARAKUYA PERMAS CITY SON BHD` | supplier wrong | OCR turns the legal suffix `SDN BHD` into `SON BHD` or `SDN BHO` |
| 7 | cord-validation-00002 `Total: 20 ,000` | total `0` | OCR inserts spaces inside thousands-grouped numbers |
| 8 | cord-validation-00001 `SS iotal 23.000 =` | total missing | Misread label: `iotal` instead of `Total` |
| 9 | cord-validation-00014 `Total Rp 39.600` | total missing | Found while preparing the final run: the label pattern consumed the `Rp` prefix, so the amount after it was skipped. Fixed in commit 15c2a5b, before the test run |
| 10 | CORD rows `1 EGG TART 13,000`, `REAL GANACHE 16,500`, `Kopi Susu 1 23.000` | no line items | Invoice line-item rules expect qty / unit price / amount columns. Receipt rows put the quantity at the start or end and the amount on the right |
| 11 | sroie-train-00004 (upside-down scan) | date missing | A 180° rotation was not detected by OSD on this sparse receipt |
| 12 | CORD rows with photo-edge noise `TALAH UNGU 19,500 eee` | row rejected | The amount was required to be the last token |

## 2. What was changed

Each item below addresses one of the root causes above.

1. **Document classifier** (`app/processors/classifier.py`): weighted, named features for each class (invoice / receipt / statement / ledger / unknown). The features that fired are stored in `documents.metadata.classification`.
   - A line that starts with a total label (prose such as "report a total of …" does not count) on a document without billing structure counts as receipt evidence.
   - A disclaimer such as "not a real invoice" is removed before scoring.
2. **Receipt extractor** (`app/extraction/receipt.py`), used only for documents classified as receipts. Each field is chosen by scoring candidates:
   - **Total** (#1–3, #8, #9):
     - It is the first amount after the label, never the largest number.
     - Explicit exclusions: subtotal, total quantity, rounding adjustment, "includes GST", "excluding", tax total, change.
     - OCR label variants (`iotal`, `tota1`).
     - Corroboration from subtotal + tax and from cash − change.
     - Priority for the total printed after a rounding line.
     - When the best two candidates are close, confidence is lowered and a warning lists the alternatives.
   - **Merchant** (#4–6): candidates in the top lines are scored on business words, a registration number on the line below, upper case and position. Registration, address, phone and lower-case stamp lines lose points.
     - Only the fixed legal suffix is repaired (`SON BHD` → `SDN BHD`); the trading name itself is never altered.
   - **Date:** a date on a line with a date label or a time wins over other dates; validity and expiry dates are penalised.
   - **Line items** (#10, #12): a row is `[qty] description [qty|1X] [unit price] amount`, with the amount right-most.
     - Rows are read until the first subtotal or total line.
     - Summary and payment lines are skipped.
     - Descriptions that are mostly noise are rejected.
     - A short noise tail after the amount is tolerated.
3. **OCR:**
   - Text normalisation joins split thousands groups (`20 ,000` → `20,000`) (#7).
   - A 180° retry runs when page confidence stays below the threshold, and is kept only if confidence improves by more than 10 points (#11).
   - Word boxes are now kept for evidence highlighting.
   - Tesseract settings were not changed (see section 4).

## 3. After this pass

### Development splits (used for tuning, so optimistic)

| Split | Field | correct before → after | wrong_selection before → after |
|---|---|---|---|
| SROIE train | total | 43 → 59 | 25 → 14 |
| SROIE train | supplier | 31 → 42 | 31 → 23 |
| SROIE train | date | 74 → 79 | 3 → 2 |
| CORD validation | total | 29 → 44 | 10 → 6 |

CORD validation line items: 0 → 68 of 221 matched. Precision is 0.59 and recall 0.31 under the strict definition: amount equal and description similarity ≥ 70.

### Held-out test splits (run once, after freezing)

| Split | Field | correct | wrong_selection | ocr_miss | missing |
|---|---|---|---|---|---|
| SROIE test | total | **49 → 71** | 29 → 12 | 15 → 13 | 7 → 4 |
| SROIE test | supplier | **36 → 55** | 34 → 16 | 30 → 29 | – |
| SROIE test | date | **75 → 81** | 2 → 0 | 21 → 17 | 2 → 2 |
| CORD test | total | **36 → 41** | 9 → 8 | 42 → 38 | 8 → 8 |
| CORD test | subtotal | 20 → 22 | 5 → 3 | 30 → 26 | 9 → 13 |
| CORD test | tax | 5 → 7 | 1 → 1 | 22 → 22 | 13 → 11 |

- **CORD test line items:** 0 → 66 of 251 matched (strict). 123 rows were predicted, giving precision 0.537, recall 0.263, F1 0.353.
  - With amount-only matching (the earlier metric): 74 matched, F1 0.396.
- **Classification:**
  - SROIE test: 98 receipt, 2 invoice. The two invoice decisions carry real billing features:
    - sroie-test-00000: `bill_to`, `invoice_date_label`, `invoice_word` (5.5) vs receipt 4.5.
    - sroie-test-00006: `invoice_word`, `invoice_number_label` (1.5) vs `rounding` 1.0.
  - CORD test: 75 receipt, 25 unknown. The unknowns are mostly photos where OCR produced only noise.

`ocr_miss` barely moved: the remaining failures are dominated by OCR, not by selection.
- SROIE test supplier: 29 of the 45 remaining errors are OCR misses.
- CORD test total: 38 of the 54 labelled-and-wrong totals are OCR misses.

### Remaining errors (test split, real examples)

| Sample | OCR evidence | Prediction | Label | Category |
|---|---|---|---|---|
| sroie-test-00001 | `TOTAL: 1 70.00` | 70.00 | 170.00 | OCR split a digit off the amount |
| sroie-test-00018 | `GST @6% Included In Total 0.24` | 0.24 | 4.20 | "Included in total" phrase not covered by the exclusion |
| sroie-test-00034 | `Item 7 Total with GST @ 6% 66.17` | 66.17 | 66.15 | Label is the pre-rounding total; the rounded total line was not read |
| sroie-test-00005 | `SIN LIANHAP SDN GHD` | `SIN LIANHAP SDN GHD` | `SIN LIANHAP SDN BHD` | OCR misread the suffix beyond the repaired variants |
| sroie-test-00003 | (no letterhead line read) | `ALSERKAM ENTERPRISE` | `PETRON BKT LANJAN SB` | The labelled name is not on any OCR line |
| cord-test-00001 | `J.STB PROMO 17500` | no rows | 3 rows | Amounts without a thousands separator (`17500`) are not row amounts by design. A bare integer is too ambiguous (quantities, codes) to accept without layout evidence |

## 4. OCR variants (development splits, `scripts/ocr_experiment.py`)

| Variant | SROIE word recall | SROIE total in OCR | CORD total in OCR | CORD item amounts in OCR | s/image (CORD) |
|---|---|---|---|---|---|
| current (binarised psm 6 with grayscale and 180° retries) | **0.735** | 0.714 | 0.521 | **0.597** | 5.04 |
| grayscale psm 6 only | 0.703 | **0.735** | **0.563** | 0.546 | 1.44 |
| binarised psm 4 | 0.622 | 0.592 | 0.438 | 0.563 | 2.00 |
| upscaled to 2400 px | 0.689 | 0.674 | 0.458 | 0.538 | 2.20 |

No variant improved every measure. Grayscale-only is faster and finds more totals, but it loses word recall and line-item amounts. Following the rule "no replacement without measured improvement", the OCR configuration was left unchanged. The raw log is in `data/evaluation/ocr_experiment_dev.log`, which is not committed.

## 5. What would move the numbers next

1. **Better OCR on photos.** CORD `ocr_miss` dominates. A detection + recognition OCR such as PaddleOCR (PP-OCR mobile models, Apache-2.0, CPU-capable) is the obvious candidate. The engine abstraction already accepts it (`OCR_PRIMARY_ENGINE=paddle`), but it was not installed or measured here, so no claim is made.
2. **Layout features from the stored word boxes.** Right-aligned amount columns and same-line pairing would help rows whose description and amount are split across OCR lines.
3. **An LLM in `hybrid` mode.** Disagreements with the rules are marked `CONFLICTED` rather than trusted. Its effect has not been measured because no key was available.
