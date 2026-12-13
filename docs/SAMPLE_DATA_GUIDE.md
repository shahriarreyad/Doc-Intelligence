# Sample data guide

All documents here are **synthetic**: the companies, people, addresses and amounts are invented. The invoices carry a "SYNTHETIC TEST DOCUMENT" footer.

- **Generator:** `python scripts/make_demo_assets.py`. It is deterministic in values: re-running it changes file bytes, such as PDF timestamps, but never the numbers.
- **Expected values:** `expected_values.json`. These are the values the generator wrote into the documents.
- **Observed values:** `verified_results.json`. This is what DocuMind actually returned when every file went through the running application with `python scripts/demo_dry_run.py`. The run used the local Docker stack on the isolated demo database, on 13 December 2026.

"Observed" below always means that recorded run, not a prediction.

## Files

| File | Type | Demo purpose |
|---|---|---|
| `invoices/sample_invoice_digital.pdf` | 2-page digital invoice, 34 line items | Clean extraction, line items, evidence highlighting |
| `invoices/sample_invoice_scanned.pdf` | Scanned image inside a PDF, slight noise, rotation and blur | OCR path |
| `invoices/sample_invoice_duplicate.pdf` | The digital invoice re-sent as a new file (different bytes, same invoice) | Duplicate detection |
| `invoices/sample_invoice_inconsistent.pdf` | Invoice whose printed total ≠ subtotal + tax | Arithmetic validation, then correction and approval |
| `receipts/sample_receipt.jpg` | Retail receipt photo (JPEG) | Receipt extraction; an OCR misread caught by validation |
| `receipts/sample_receipt.png` | Café receipt (PNG) | Clean receipt OCR and the trained total model |
| `receipts/sample_receipt.tiff` | Hardware-store receipt (TIFF) | TIFF support |
| `spreadsheets/sample_invoice_ledger.xlsx` | Accounts-payable ledger, 5 rows | PDF-to-Excel verification: one match, one mismatch |
| `spreadsheets/sample_invoice_ledger.xls` | The same 5 rows in real legacy `.xls` (BIFF, written with xlwt) | XLS support. Its rows duplicate the `.xlsx` rows, so uploading both flags duplicates |
| `spreadsheets/sample_financial_data.csv` | 6 different April payables | CSV ingestion, many records from one file |

**No bank statement.** DocuMind classifies statements, but it does not extract their transactions, so a statement would only show a document class and no meaningful data. It was left out rather than demonstrated misleadingly.

## Expected values (what is printed in the documents)

### Invoices (currency USD, tax 8%)

| File | Invoice no. | Date | Supplier | Customer | Subtotal | Tax | Total | Lines |
|---|---|---|---|---|---|---|---|---|
| sample_invoice_digital.pdf | HOS-2025-04817 | 2025-03-14 | Harborline Office Supplies Ltd | Crescent Valley Logistics Inc | 2054.90 | 164.39 | 2219.29 | 34 |
| sample_invoice_scanned.pdf | SPE-7731 | 2025-02-27 | Summit Peak Engineering Pte Ltd | Northgate Retail Group | 1825.20 | 146.02 | 1971.22 | 5 |
| sample_invoice_duplicate.pdf | HOS-2025-04817 | 2025-03-14 | Harborline Office Supplies Ltd | Crescent Valley Logistics Inc | 2054.90 | 164.39 | 2219.29 | 34 |
| sample_invoice_inconsistent.pdf | BMC-1092 | 2025-03-03 | Blue Meadow Catering Co. | Riverside Medical Centre | 877.00 | 70.16 | **1000.00** (correct would be 947.16) | 4 |

**Scanned invoice lines:**

| Description | Qty | Unit price | Amount |
|---|---|---|---|
| Site survey and measurements | 1 | 450.00 | 450.00 |
| Steel bracket fabrication | 12 | 36.50 | 438.00 |
| Installation labour (hours) | 16 | 42.00 | 672.00 |
| Anchor bolts M12 (box) | 3 | 28.40 | 85.20 |
| Safety inspection report | 1 | 180.00 | 180.00 |

The scanned invoice also prints a due date of 2025-03-29.

**Inconsistent invoice lines:**

| Description | Qty | Unit price | Amount |
|---|---|---|---|
| Staff lunch buffet (per person) | 40 | 14.50 | 580.00 |
| Fresh fruit platters | 6 | 22.00 | 132.00 |
| Coffee and tea service | 40 | 3.25 | 130.00 |
| Delivery and setup | 1 | 35.00 | 35.00 |

The intentional error: the printed total is 1000.00, but subtotal + tax = 947.16.

### Receipts (Malaysian ringgit, printed as "TOTAL (RM)", SST 6%)

| File | Store | Date / time | Receipt no. | Cashier | Subtotal | SST | Total | Payment |
|---|---|---|---|---|---|---|---|---|
| sample_receipt.jpg | GREENLEAF MINI MART SDN BHD | 08/03/2025 18:42 | GL-208815 | AISHA | 30.90 | 1.85 | 32.75 | Cash 50.00, change 17.25 |
| sample_receipt.png | KOPI CORNER CAFE | 19/02/2025 09:15 | KC-55021 | MARCUS | 35.60 | 2.14 | 37.74 | Card (VISA ****4821) 37.74 |
| sample_receipt.tiff | BRIGHTSTAR HARDWARE SDN BHD | 30/01/2025 14:07 | BH-90342 | RAVI | 43.10 | 2.59 | 45.69 | Cash 50.00, change 4.31 |

**Items:**

| File | Item | Qty × price | Amount |
|---|---|---|---|
| jpg | FRESH MILK 1L | 2 × 6.90 | 13.80 |
| jpg | WHOLEMEAL BREAD | 1 × 4.50 | 4.50 |
| jpg | FREE RANGE EGGS 10S | 1 × 8.20 | 8.20 |
| jpg | BANANAS 1KG | 1 × 4.40 | 4.40 |
| png | FLAT WHITE | 2 × 9.50 | 19.00 |
| png | BUTTER CROISSANT | 2 × 6.80 | 13.60 |
| png | MINERAL WATER | 1 × 3.00 | 3.00 |
| tiff | LED BULB 9W (4 PACK) | 2 × 12.90 | 25.80 |
| tiff | MASKING TAPE 24MM | 3 × 3.60 | 10.80 |
| tiff | SANDPAPER ASSORTED | 1 × 6.50 | 6.50 |

### Ledger: `sample_invoice_ledger.xlsx` and `.xls` (identical rows)

| Invoice Number | Invoice Date | Supplier | Customer | Currency | Subtotal | Tax | Total | Note |
|---|---|---|---|---|---|---|---|---|
| HOS-2025-04817 | 2025-03-14 | Harborline Office Supplies Ltd | Crescent Valley Logistics Inc | USD | 2054.90 | 164.39 | 2219.29 | **matches** the digital invoice |
| SPE-7731 | 2025-02-27 | Summit Peak Engineering Pte Ltd | Northgate Retail Group | USD | 1825.20 | 146.02 | **2021.22** | **intentional mismatch**: the scanned invoice says 1971.22 (+50.00 in the ledger) |
| ACM-3301 | 2025-03-02 | Acorn Cleaning Services | Crescent Valley Logistics Inc | USD | 320.00 | 25.60 | 345.60 | |
| TLX-0457 | 2025-03-09 | Tidelux Printing House | Northgate Retail Group | USD | 1180.00 | 94.40 | 1274.40 | |
| WFP-2210 | 2025-03-11 | Westfield Packaging Co | Riverside Medical Centre | USD | 512.50 | 41.00 | 553.50 | |

### CSV: `sample_financial_data.csv` (same columns, different records)

| Invoice Number | Invoice Date | Supplier | Customer | Currency | Subtotal | Tax | Total |
|---|---|---|---|---|---|---|---|
| ORC-5512 | 2025-04-02 | Orchid Courier Services | Crescent Valley Logistics Inc | USD | 240.00 | 19.20 | 259.20 |
| PLM-0871 | 2025-04-04 | Palmetto IT Solutions | Northgate Retail Group | USD | 1650.00 | 132.00 | 1782.00 |
| GRV-3340 | 2025-04-07 | Greystone Facilities Ltd | Riverside Medical Centre | USD | 875.40 | 70.03 | 945.43 |
| SNW-1208 | 2025-04-10 | Snowfield Water Co | Crescent Valley Logistics Inc | USD | 96.50 | 7.72 | 104.22 |
| KTR-6604 | 2025-04-15 | Kestrel Travel Agency | Northgate Retail Group | USD | 2310.00 | 184.80 | 2494.80 |
| MPL-2291 | 2025-04-18 | Maple Leaf Stationers | Riverside Medical Centre | USD | 128.75 | 10.30 | 139.05 |

## Observed results (actual application output, in upload order)

| # | File | Status | Class | What DocuMind returned | Validation / duplicate / match |
|---|---|---|---|---|---|
| 1 | sample_invoice_digital.pdf | COMPLETED | invoice | All values from the table above exactly, 34 line items; method `heuristic-rules` | PASS; every extracted field AUTO_ACCEPTED |
| 2 | sample_invoice_scanned.pdf | COMPLETED | invoice | All values exact, 5 line items (OCR) | PASS |
| 3 | sample_receipt.jpg | NEEDS_REVIEW | receipt | Store, date 2025-03-08, receipt no. GL-208815, tax 1.85 and total 32.75 correct. **OCR misread the subtotal as 30.98** (printed 30.90). Method `receipt-rules+total-model` | `TOTAL_MISMATCH` (30.98 + 1.85 = 32.83 ≠ 32.75): the arithmetic check caught the OCR error. `DATE_AMBIGUOUS` (08/03 could be 8 March or 3 August). `MISSING_CURRENCY` warning |
| 4 | sample_receipt.png | COMPLETED | receipt | Store, date 2025-02-19, KC-55021, subtotal 35.60, tax 2.14, total 37.74 all correct | `MISSING_CURRENCY` warning only |
| 5 | sample_receipt.tiff | COMPLETED | receipt | Store, date 2025-01-30, BH-90342, subtotal 43.10, tax 2.59, total 45.69 all correct | `MISSING_CURRENCY` warning only |
| 6 | sample_invoice_inconsistent.pdf | NEEDS_REVIEW | invoice | All values as printed, including total 1000.00; 4 line items | **`TOTAL_MISMATCH` FAIL: expected 947.16, actual 1000.00** |
| 7 | sample_invoice_ledger.xlsx | NEEDS_REVIEW | ledger | 5 records, exact values; method `spreadsheet-rules` | **Automatic** comparisons: HOS-2025-04817 PDF ↔ Excel **MATCH**; SPE-7731 PDF ↔ Excel **MISMATCH** (total 1971.22 vs 2021.22), raising `RECONCILIATION_MISMATCH`. The SPE-7731 row also fails `TOTAL_MISMATCH` on its own, because the ledger's 1825.20 + 146.02 ≠ 2021.22 |
| 8 | sample_financial_data.csv | COMPLETED | ledger | 6 records, exact values | PASS; no duplicates |
| 9 | sample_invoice_duplicate.pdf | NEEDS_REVIEW | invoice | Same values as the digital invoice | **`DUPLICATE_INVOICE`**, pointing at the digital invoice; automatic PDF ↔ PDF comparison **MATCH** |
| 10 | sample_invoice_ledger.xls | NEEDS_REVIEW | ledger | 5 records, exact values | `DUPLICATE_INVOICE` on every row (same records as the `.xlsx`), plus the same SPE-7731 mismatch. This is expected |

**Manual comparisons (Verification → New comparison):**

| Source | Target | Type | Result | Difference shown |
|---|---|---|---|---|
| sample_invoice_digital.pdf | sample_invoice_ledger.xlsx | pdf_excel | MATCH | Line-item count is NOT_COMPARABLE, because the ledger has no lines |
| sample_invoice_scanned.pdf | sample_invoice_ledger.xlsx | pdf_excel | **MISMATCH** | total 1971.22 vs 2021.22 |
| sample_invoice_digital.pdf | sample_invoice_duplicate.pdf | pdf_pdf | MATCH | none |

**Correction and approval on `sample_invoice_inconsistent.pdf`:**

| Step | Total | Validation | Review status |
|---|---|---|---|
| Before | 1000.00 | FAIL (TOTAL_MISMATCH) | UNREVIEWED |
| After correcting the total to 947.16 (with a reason) | 947.16 | PASS | UNREVIEWED |
| After **Approve** | 947.16 | PASS | APPROVED (document status COMPLETED) |

## Notes for the presenter

- Upload the `.xls` **only after** the `.xlsx` if you want to show legacy Excel support. It will be flagged as a duplicate, which is correct behaviour.
- Receipt line items are **not** extracted from these receipts, because the item name and its price are on separate lines. Totals, tax, subtotal, store, date and receipt number are. Show line items on the invoices instead.
- All three receipts carry a `MISSING_CURRENCY` warning. DocuMind sets a currency only from an ISO code or an unambiguous symbol directly before an amount (for example `RM32.75`), and does not infer one from the "(RM)" label. This is a deliberate rule: currency is never guessed.
