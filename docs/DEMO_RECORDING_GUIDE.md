# Demo recording guide (5 minutes)

**Setup.** App at http://localhost:3000, logged in. The demo database already contains 4 pre-loaded files:
- `sample_receipt.png`
- `sample_receipt.tiff`
- `sample_financial_data.csv`
- `sample_invoice_inconsistent.pdf`

Every file is in `demo-assets/` and also in `C:\Users\Reyad\Downloads\DocuMind_Demo_Data\`. Expected values are in [SAMPLE_DATA_GUIDE.md](SAMPLE_DATA_GUIDE.md); the preparation steps are in [DEMO_RECORDING_CHECKLIST.md](DEMO_RECORDING_CHECKLIST.md).

## 1. Introduction and Dashboard (20 s)
- **Page:** Dashboard (`/`)
- **File:** none
- **Action:** Point at the KPI cards (total, processed, needs review, success rate) and at Recent validation issues.
- **Say:** "This is DocuMind AI, a platform that reads invoices, receipts and spreadsheets and checks them automatically. The dashboard shows live processing statistics and the latest validation issues."

## 2. Upload PDF, Image, Excel and CSV (40 s)
- **Page:** Documents → Upload
- **Files:**
  - `sample_invoice_digital.pdf`
  - `sample_invoice_scanned.pdf`
  - `sample_receipt.jpg`
  - `sample_invoice_ledger.xlsx`
- **Action:**
  1. Drag in the four files and click **Upload 4 file(s)**.
  2. Wait for the statuses Completed or Needs review.
  3. Open **Document Library**, where the pre-loaded `sample_financial_data.csv` (6 records) is already listed.
- **Say:** "I'm uploading a digital PDF, a scanned PDF, a receipt photo and an Excel ledger together. A background worker runs OCR, classifies each file and extracts the data. CSV files are supported too; this one was loaded before recording."

## 3. OCR and Invoice Field Extraction (50 s)
- **Page:** Document Library → `sample_invoice_digital.pdf`
- **File:** `sample_invoice_digital.pdf`, then `sample_invoice_scanned.pdf`
- **Action:**
  1. On the digital invoice, show the fields: invoice HOS-2025-04817, total 2219.29 USD.
  2. Click **Total** to highlight it on the page.
  3. Scroll to the 34 line items.
  4. Open the scanned invoice: SPE-7731, total 1971.22.
- **Say:** "Every field is extracted and linked to where it appears on the page; clicking the total highlights it. The scanned invoice has no text layer, so it goes through Tesseract OCR and is extracted the same way."

## 4. Validation and Error Detection (40 s)
- **Page:** Assurance → Validation Center
- **File:** `sample_invoice_inconsistent.pdf` (pre-loaded) and `sample_receipt.jpg`
- **Action:**
  1. Show TOTAL_MISMATCH on the inconsistent invoice: expected 947.16, actual 1000.00.
  2. Show TOTAL_MISMATCH on the receipt JPG: expected 32.83, actual 32.75.
- **Say:** "Validation is exact arithmetic, not a guess. This invoice claims 1,000 but its subtotal plus tax is 947.16, so it is sent to review. The same check caught an OCR misread on the receipt photo."

## 5. Duplicate Detection (30 s)
- **Page:** Documents → Upload, then open the file
- **File:** `sample_invoice_duplicate.pdf`
- **Action:** Upload it, open it, and show the DUPLICATE_INVOICE issue (status Needs review).
- **Say:** "This is the same invoice saved as a different file. The system matches supplier, invoice number, date and total, and flags it as a duplicate, so it can't be paid twice."

## 6. PDF-Excel and PDF-PDF Verification (50 s)
- **Page:** Assurance → Verification
- **File:** comparisons created automatically from the uploads
- **Action:**
  1. Show the digital PDF vs ledger XLSX: **MATCH**.
  2. Open the scanned PDF vs ledger XLSX: **MISMATCH**, total 1971.22 vs 2021.22.
  3. Show the digital PDF vs duplicate PDF (pdf_pdf): **MATCH**.
- **Say:** "Related documents are matched and compared field by field automatically. The ledger says 2,021.22 but the scanned invoice says 1,971.22, a fifty-dollar difference that is flagged. PDF-to-PDF comparison confirms the duplicate is identical."

## 7. Search and Review Queue (40 s)
- **Page:** Documents → Search, then Assurance → Manual Review
- **File:** `sample_invoice_inconsistent.pdf`
- **Action:**
  1. Search `Harborline` in Keyword mode.
  2. In Manual Review, open the inconsistent invoice and set Total to **947.16**.
  3. Add a reason, then click **Save corrections** and **Approve**.
- **Say:** "Search finds documents by supplier, invoice number or content. In the review queue, a reviewer fixes the total; the record is re-validated and passes. Every change is kept in an audit trail."

## 8. Architecture and Conclusion (30 s)
- **Page:** Settings (shows that no LLM is configured and which search embeddings are used)
- **File:** none
- **Action:** Show the Settings page.
- **Say:** "It runs on FastAPI, PostgreSQL with pgvector, a Celery worker, Tesseract OCR and a Next.js frontend, with a trained model for receipt totals. This demo uses no LLM: extraction is rule-based, and search uses local lexical vectors unless an API is configured. Thank you."
