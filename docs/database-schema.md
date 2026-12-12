# Database schema

PostgreSQL 16 with the `pgvector` extension, managed by Alembic (`backend/alembic/versions/0001_initial_schema.py`).
The same SQLAlchemy models also run on SQLite for tests: `JSONB` falls back to JSON, and the `vector(384)` column falls back to a JSON-encoded text column.

Money is stored as `NUMERIC(18,4)` and handled as Python `Decimal` everywhere. Floats are never used for money.

## Entity-relationship diagram

```mermaid
erDiagram
    users ||--o{ documents : uploads
    users ||--o{ corrections : makes
    users ||--o{ comparisons : creates
    documents ||--o{ processing_jobs : "processed by"
    documents ||--o{ extracted_texts : "has pages"
    documents ||--o{ invoices : "yields records"
    documents ||--o{ document_embeddings : "chunked into"
    documents ||--o{ processing_history : "audit trail"
    documents ||--o{ validation_errors : ""
    documents ||--o{ corrections : ""
    documents |o--o{ documents : "duplicate_of"
    invoices ||--o{ line_items : contains
    invoices ||--o{ validation_errors : "fails rules"
    invoices ||--o{ corrections : "edited by"
    comparisons }o--|| documents : "source / target"
    comparisons }o--o| invoices : "source / target record"
    comparisons ||--o{ comparison_results : "field results"
    processing_jobs ||--o{ processing_history : ""

    users {
        uuid id PK
        string email UK
        string hashed_password "bcrypt"
        string role "admin | reviewer | viewer"
        bool is_active
    }
    documents {
        uuid id PK
        string filename "sanitised original name"
        string storage_key UK "YYYY/MM/DD/<random>.ext"
        string file_type "pdf | image | xlsx | xls | csv"
        string sha256 "duplicate-file detection"
        int page_count
        bool is_scanned
        string document_class "invoice | receipt | ledger | unknown"
        string status "PENDING QUEUED PROCESSING COMPLETED NEEDS_REVIEW FAILED"
        string review_status
        uuid batch_id
        uuid duplicate_of_id FK
        int processing_ms
        jsonb metadata
        timestamp deleted_at "soft delete"
    }
    processing_jobs {
        uuid id PK
        uuid document_id FK
        string status "QUEUED RUNNING RETRYING COMPLETED FAILED"
        int attempt
        string stage
        float progress
        int pages_total
        int pages_done
        jsonb checkpoint "resume point for large PDFs"
        float peak_memory_mb
        text error
    }
    extracted_texts {
        uuid id PK
        uuid document_id FK
        int page_number "unique per document"
        string sheet_name
        string source "digital | ocr:tesseract | spreadsheet | csv"
        text text
        float ocr_confidence
        text error "page-level failure, never silent"
    }
    invoices {
        uuid id PK
        uuid document_id FK
        int record_index "several records per ledger/spreadsheet"
        string invoice_number
        string invoice_number_normalized
        date invoice_date
        string supplier_name
        string customer_name
        string currency "ISO 4217, only with evidence"
        numeric subtotal
        numeric tax
        numeric tax_rate
        numeric discount
        numeric shipping
        numeric total
        string extraction_method "llm:openai | heuristic-rules | spreadsheet-rules"
        string prompt_version
        jsonb field_evidence
        jsonb field_confidence
        jsonb original_extraction "immutable copy"
        jsonb quality "ungrounded / ambiguous / human-verified fields"
        string validation_status "PASS WARNING FAIL NEEDS_REVIEW"
        string review_status
        string fingerprint "supplier+number+date+total"
        bool is_corrected
    }
    line_items {
        uuid id PK
        uuid invoice_id FK
        int position
        text description
        numeric quantity
        numeric unit_price
        numeric amount
        int source_page
    }
    validation_errors {
        uuid id PK
        uuid invoice_id FK
        string rule_id
        string severity "INFO WARNING ERROR"
        string status
        string field
        text expected
        text actual
        string difference
        text evidence
        text explanation
    }
    comparisons {
        uuid id PK
        string comparison_type "pdf_pdf | pdf_excel | excel_excel | invoice_receipt"
        uuid source_document_id FK
        uuid target_document_id FK
        string status "MATCH MISMATCH NOT_COMPARABLE NEEDS_REVIEW"
        string relationship_type "duplicate near_duplicate conflict reconciled discrepancy"
        string match_strategy
        float similarity_score
        string triggered_by "auto | manual"
        jsonb summary
    }
    comparison_results {
        uuid id PK
        uuid comparison_id FK
        string field
        string status
        text source_value
        text target_value
        string difference
    }
    corrections {
        uuid id PK
        uuid invoice_id FK
        uuid user_id FK
        string action "edit | approve | reject | flag"
        string field_path
        text old_value
        text new_value
        text reason
    }
    processing_history {
        uuid id PK
        uuid document_id FK
        uuid job_id FK
        uuid user_id FK
        string event
        string status
        text message
        jsonb details
    }
    document_embeddings {
        uuid id PK
        uuid document_id FK
        int chunk_index
        int page_number
        text content
        vector embedding "vector(384)"
        string embedding_model
    }
```

## Indexes

| Table | Index | Purpose |
|---|---|---|
| documents | `status`, `(status, created_at)`, `file_type`, `document_class`, `batch_id`, `sha256` | library filters, dashboard, duplicate-file lookup |
| invoices | `invoice_number_normalized`, `fingerprint`, `supplier_name`, `invoice_date`, `total`, `validation_status` | duplicate / conflict detection, structured search filters |
| invoices | unique `(document_id, record_index)` | one row per extracted record |
| extracted_texts | unique `(document_id, page_number)` | idempotent page writes (resume after a crash) |
| extracted_texts | GIN `to_tsvector('simple', text)` (`ix_extracted_texts_fts`) | keyword search |
| document_embeddings | HNSW `vector_cosine_ops` (`ix_document_embeddings_hnsw`) | semantic search |
| validation_errors | `rule_id`, `invoice_id`, `document_id` | validation center, review queue |
| processing_history | `(document_id, created_at)`, `created_at` | audit timeline |
| comparisons | `(source_document_id, target_document_id)`, `status` | verification lists |

## Design notes

- **Original vs. corrected data.** `invoices.original_extraction` is written once at extraction time and never updated. Human edits change the typed columns, append rows to `corrections` (old value, new value, user, reason) and add the field to `quality.human_verified_fields`. A human-verified value is the only way a value that is not grounded in the document can be accepted.
- **Re-processing** replaces the extraction rows of a document inside one transaction. Comparisons created automatically are recomputed. Manual comparisons and the audit history are kept.
- **Soft delete.** `documents.deleted_at` hides a document from lists and search. The audit trail remains.
- **Checkpoints.** `processing_jobs.checkpoint` stores the last committed page batch, so a retried job resumes instead of starting again. Page rows are unique per document, which makes re-writing a batch idempotent.
- **Cascades.** Deleting a document row (an admin operation, not the soft delete) cascades to its pages, records, issues, jobs, embeddings and comparisons.
