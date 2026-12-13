# Demo recording guide (6–7 minutes)

This script uses only features verified as working (see [DEMO_FEATURE_INVENTORY.md](DEMO_FEATURE_INVENTORY.md)). Every "expected result" below was observed in a rehearsal on the isolated demo database: a fresh database, `--seed`, then the uploads in this exact order. The sample files and their values are in [SAMPLE_DATA_GUIDE.md](SAMPLE_DATA_GUIDE.md).

**Record on the local Docker stack** at http://localhost:3000, where each document processes in about 2 seconds. The free hosted demo has 0.1 CPU and sleeps when idle, so a receipt there takes about a minute.

**Before you press record:** complete [DEMO_RECORDING_CHECKLIST.md](DEMO_RECORDING_CHECKLIST.md). By then you have reset the demo database, seeded 4 documents, and logged in.

**Seeded off camera:**
- `sample_receipt.png`
- `sample_receipt.tiff`
- `sample_financial_data.csv`
- `sample_invoice_inconsistent.pdf`

**Uploaded live, in this order:**
- Scene 3: `sample_invoice_digital.pdf`, `sample_invoice_scanned.pdf`, `sample_receipt.jpg`, `sample_invoice_ledger.xlsx`
- Scene 5: `sample_invoice_duplicate.pdf`

---

## Scene 1 – Introduction (0:00–0:30)

**Location:** Dashboard (http://localhost:3000/), already logged in.

**Actions:** None; keep the dashboard on screen.

**On screen:** The Dashboard with the 4 seeded documents.

**Narration:**
> "This is DocuMind AI, a document intelligence platform for finance teams. It reads invoices, receipts and spreadsheets, extracts the financial fields, checks the arithmetic, and cross-checks related documents, so a reviewer only looks at what needs attention. It's built with a FastAPI backend, PostgreSQL with pgvector, a Celery worker for background processing, Tesseract OCR, a trained model for receipt totals, and a Next.js frontend."

**Expected:** The page loads with data. **Fallback:** if it shows "No documents", run the seed command from the checklist and refresh.

## Scene 2 – Dashboard (0:30–1:00)

**Location:** Dashboard.

**Actions:**
1. Point at the KPI strip: total documents, processed, needs review, failed, success rate, median processing time.
2. Scroll to the activity chart and the pipeline status.
3. Scroll to **Recent validation issues** and **Recent documents**.

**On screen:**
- 4 documents, 3 completed, 1 needs review, 0 failed, success rate 100%.
- Recent issues include `TOTAL_MISMATCH` on `sample_invoice_inconsistent.pdf` and `MISSING_CURRENCY` warnings on the receipts.

**Narration:**
> "Every number here comes from the database, not from demo values: documents processed, how many need review, processing times, and the latest validation issues. You can already see one invoice whose total doesn't add up. We'll come back to it."

**Expected:** The counts above. **Fallback:** if the numbers differ, you have extra uploads; reset the demo database (checklist step 4).

## Scene 3 – Document upload (1:00–2:00)

**Location:** Sidebar → **Documents → Upload**.

**Files:** from `demo-assets/`, in this order:
- `invoices/sample_invoice_digital.pdf`
- `invoices/sample_invoice_scanned.pdf`
- `receipts/sample_receipt.jpg`
- `spreadsheets/sample_invoice_ledger.xlsx`

**Actions:**
1. Drag the four files onto the drop zone, or click it and multi-select.
2. Click **Upload 4 file(s)**.
3. Watch the batch summary and the per-file status change to Completed or Needs review.
4. Open **Documents → Document Library** and show the **Class** column.

**On screen:**

| File | Status | Class |
|---|---|---|
| digital PDF | Completed | invoice |
| scanned PDF | Completed | invoice |
| receipt JPG | Needs review | receipt |
| ledger XLSX | Needs review | ledger |

**Narration:**
> "I'll upload four different formats at once: a digital PDF invoice, a scanned invoice, a photo of a receipt and an Excel ledger. Each file is validated, stored and queued; a background worker runs OCR where needed, classifies the document, and extracts the data. In the library you can see the classifier's decision for each one: invoice, receipt or ledger."

**Expected:** All four finish within a few seconds. **Fallback:**
- A file shows **Upload failed**: click **Retry failed**.
- A file sits in Processing for more than a minute: check that the worker is running (`docker compose ps`), then use **Reprocess** on the row.

## Scene 4 – Information extraction (2:00–3:00)

**Location:** Document Library → click **sample_invoice_digital.pdf**.

**Actions:**
1. Show the split view: the page image on the left, extracted fields on the right.
2. Read the fields:

   | Field | Value |
   |---|---|
   | Invoice number | HOS-2025-04817 |
   | Date | 2025-03-14 |
   | Supplier | Harborline Office Supplies Ltd |
   | Customer | Crescent Valley Logistics Inc |
   | Currency | USD |
   | Subtotal | 2054.90 |
   | Tax | 164.39 |
   | Total | 2219.29 |

3. Click the **Total** field: its words are outlined on the page image.
4. Scroll to **Line items**: 34 rows across 2 pages.
5. Open the library again and click **sample_receipt.jpg**:
   - Store: GREENLEAF MINI MART SDN BHD
   - Receipt no.: GL-208815
   - Total: 32.75, with method `receipt-rules+total-model`

**On screen:** Every field shows a status chip (Auto-accepted). The Total outline sits on "2,219.29".

**Narration:**
> "Here's the extracted invoice side by side with the original. Every field is grounded in the document: when I click the total, the system highlights exactly where it read it. All 34 line items across both pages were captured. For receipts, the total is chosen by a model I trained on about 1,400 public receipts. It ranks every amount printed on the receipt and gives a calibrated confidence. On held-out test data it raised total accuracy on the SROIE benchmark from 69 to 78 percent."

**Expected:** Values exactly as listed. **Fallback:** if no outline appears, show the **Extracted text** tab and point at the highlighted value instead.

## Scene 5 – Validation and duplicate detection (3:00–4:00)

**Location:** Sidebar → **Assurance → Validation Center**, then the Upload page.

**Actions:**
1. In the Validation Center, find `TOTAL_MISMATCH` on **sample_invoice_inconsistent.pdf**: expected 947.16, actual 1000.00.
2. Point out the receipt JPG's `TOTAL_MISMATCH` (expected 32.83, actual 32.75). OCR misread its subtotal as 30.98, and the arithmetic check caught it.
3. Go to **Upload**, upload `invoices/sample_invoice_duplicate.pdf` and open it.

**On screen:** The duplicate shows **Needs review** with a `DUPLICATE_INVOICE` issue pointing to sample_invoice_digital.pdf.

**Narration:**
> "All financial checks are deterministic Decimal arithmetic, never an AI guess. This invoice says 1,000, but its subtotal plus tax is 947.16, so it fails and goes to review. The same check caught an OCR misread on the receipt photo. Now I'll upload the same invoice again as a new file. The system recognises the same supplier, number, date and total, and flags it as a duplicate instead of letting it be paid twice."

**Expected:** `DUPLICATE_INVOICE`. **Fallback:** if you upload the **identical** digital PDF by mistake, the upload row says "Identical file already uploaded". That is also duplicate detection (SHA-256), so you can narrate it the same way.

## Scene 6 – Cross-document verification (4:00–5:00)

**Location:** Sidebar → **Assurance → Verification**.

**Actions:**
1. Show the list. These comparisons were created automatically during the uploads:

   | Comparison | Type | Result |
   |---|---|---|
   | sample_invoice_digital.pdf ↔ sample_invoice_ledger.xlsx | pdf_excel | MATCH |
   | sample_invoice_scanned.pdf ↔ sample_invoice_ledger.xlsx | pdf_excel | **MISMATCH** |
   | sample_invoice_digital.pdf ↔ sample_invoice_duplicate.pdf | pdf_pdf | MATCH |

2. Click the **MISMATCH** row to open its detail page. The field table shows **total 1971.22 vs 2021.22**; the other fields match.
3. Optional: **New comparison**, choose sample_invoice_digital.pdf and sample_invoice_duplicate.pdf, then click **Compare** to show the manual path. The result is MATCH.

**Narration:**
> "When a related document arrives, DocuMind matches it automatically and compares it field by field. The digital invoice agrees with its row in the accounting ledger. But for the scanned invoice, the ledger has 2,021.22 while the invoice says 1,971.22: a fifty-dollar discrepancy a person could easily miss. The same engine compares two PDFs, here confirming the duplicate is identical."

**Expected:** The results above. The line-item count shows "not comparable", because the ledger has no line items. **Fallback:** if the list is empty, the ledger was uploaded before the invoices; use **New comparison** with scanned PDF ↔ ledger XLSX.

## Scene 7 – Manual review and search (5:00–6:00)

**Location:** Sidebar → **Assurance → Manual Review**, then **Documents → Search**.

**Actions:**
1. In Manual Review, select **sample_invoice_inconsistent.pdf**.
2. Change **Total** from 1000.00 to **947.16**.
3. Type the reason "Total corrected to subtotal + tax after checking the paper invoice".
4. Click **Save corrections**. The message "Corrections saved and re-validated" appears, and validation turns PASS.
5. Click **Approve**. "Record approved" appears; the correction history shows 1000.00 → 947.16 with the reason.
6. Open **Search**, keep the mode on **Keyword**, and type `Harborline`. The digital invoice, its duplicate and the ledger row appear.

**Narration:**
> "A reviewer can correct any field. The record is re-validated immediately, so after fixing the total the arithmetic passes. Every change is stored in an audit trail with who, when and why, and approval is a separate, recorded step. Finally, search finds documents by invoice number, supplier or content, with filters for dates, amounts and status."

**Expected:** Validation PASS after saving, review status APPROVED. **Fallback:** if the record isn't in the queue, open it from the Document Library; the same editor is on the document page.

## Scene 8 – Architecture and conclusion (6:00–7:00)

**Location:** Settings page (it shows the configuration: no LLM configured, the OCR engine), or the README architecture diagram on GitHub.

**Narration:**
> "Under the hood, uploads go to object storage and a Celery worker processes each document in checkpointed batches. A 1,000-page PDF completes in about 12 seconds. Results live in PostgreSQL with pgvector. The backend has 160 automated tests, plus end-to-end browser tests. On public receipt datasets, the trained total model scores 78 percent on SROIE and 56 percent on CORD, and most remaining errors are OCR misreads.
>
> Honest limitations: no LLM was used in this demo because no API key was configured; the LLM and hybrid modes exist but are only tested with a mock. The 'semantic' search uses local lexical vectors unless an embedding API is configured. Line items on receipts that put the price on a separate line aren't extracted yet. Thanks for watching."

**Expected:** n/a. **Fallback:** n/a.

---

## Timing summary

| Scene | Start | Main file(s) |
|---|---|---|
| 1 Intro | 0:00 | – |
| 2 Dashboard | 0:30 | (seeded) |
| 3 Upload | 1:00 | digital PDF, scanned PDF, receipt JPG, ledger XLSX |
| 4 Extraction | 2:00 | digital PDF, receipt JPG |
| 5 Validation + duplicate | 3:00 | inconsistent PDF (seeded), duplicate PDF |
| 6 Verification | 4:00 | auto comparisons |
| 7 Review + search | 5:00 | inconsistent PDF |
| 8 Architecture | 6:00 | – |
