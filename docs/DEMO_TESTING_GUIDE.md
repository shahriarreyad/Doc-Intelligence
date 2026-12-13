# Demo testing guide

Use this to check the demo files by hand in the app. Every expected value was observed in the recorded dry run (`demo-assets/verified_results.json`); full tables are in [SAMPLE_DATA_GUIDE.md](SAMPLE_DATA_GUIDE.md).

| File | Expected status | Expected result |
|---|---|---|
| `sample_invoice_digital.pdf` | Completed | invoice HOS-2025-04817, total 2219.29 USD, 34 line items, no issues |
| `sample_invoice_scanned.pdf` | Completed | SPE-7731, total 1971.22, via OCR |
| `sample_receipt.jpg` | Needs review | total 32.75; DATE_AMBIGUOUS, MISSING_CURRENCY, TOTAL_MISMATCH (the OCR misread the subtotal) |
| `sample_receipt.png` | Completed | total 37.74; MISSING_CURRENCY warning |
| `sample_receipt.tiff` | Completed | total 45.69; MISSING_CURRENCY warning |
| `sample_invoice_inconsistent.pdf` | Needs review | TOTAL_MISMATCH: expected 947.16, actual 1000.00 |
| `sample_invoice_ledger.xlsx` | Needs review | 5 records; the SPE-7731 row is 2021.22 |
| `sample_financial_data.csv` | Completed | 6 records, no issues |
| `sample_invoice_duplicate.pdf` | Needs review | DUPLICATE_INVOICE |
| `sample_invoice_ledger.xls` | Needs review | DUPLICATE_INVOICE on each row, if uploaded after the xlsx |

**Verification (automatic):**
- digital PDF ↔ xlsx: MATCH
- scanned PDF ↔ xlsx: MISMATCH (total 1971.22 vs 2021.22)
- digital PDF ↔ duplicate PDF: MATCH

**Correction:** change the inconsistent invoice's total to 947.16 and save. Validation becomes PASS; Approve sets it to APPROVED.

**Automated checks:** see [TESTING_REPORT.md](TESTING_REPORT.md). To run the whole flow from a script against an isolated demo database:

```sh
sh scripts/reset_demo_db.sh
DEMO_PASSWORD=... python scripts/demo_dry_run.py
```
