# Database schema

PostgreSQL 16 with the `vector` extension. Tables are created at startup (`app/db.py:init_db`).

```mermaid
erDiagram
    documents ||--o{ invoices : "contains"
    documents ||--o{ validation_issues : "has"
    invoices  ||--o{ validation_issues : "has"
    documents ||--o{ processing_events : "history"
    documents ||--o{ document_chunks : "embedded as"

    documents {
        uuid id PK
        string filename
        string file_type "pdf png jpg tiff xlsx xls csv"
        string mime_type
        bigint size_bytes
        string sha256 "duplicate-file detection"
        string storage_path
        enum status "queued processing completed needs_review failed"
        int progress "0-100"
        text error_message
        int attempts
        int page_count
        string extraction_mode "digital ocr mixed spreadsheet"
        float ocr_confidence
        text extracted_text "GIN full-text index"
        int processing_ms
        timestamptz created_at
        timestamptz processed_at
    }
    invoices {
        uuid id PK
        uuid document_id FK
        int position
        string source_ref "pages 3-4 / sheet X rows 2-5"
        string invoice_number
        string invoice_number_norm "indexed, for matching"
        date invoice_date
        string supplier_name
        string customer_name
        numeric subtotal "14,2"
        numeric tax
        numeric total
        string currency "ISO 4217"
        jsonb line_items
        jsonb field_confidence
        string extraction_method "gemini ollama rules spreadsheet"
        jsonb extraction_notes
        bool needs_review
        bool is_corrected
    }
    validation_issues {
        int id PK
        uuid document_id FK
        uuid invoice_id FK "null = document-level"
        string code "MISSING_FIELD TOTAL_MISMATCH ..."
        string severity "error warning info"
        string field
        text message
        jsonb details
    }
    processing_events {
        int id PK
        uuid document_id FK
        string stage "upload parse extract validate index correction review reprocess"
        string status "started ok failed queued"
        text message
        jsonb details "e.g. old/new values of a correction"
        int duration_ms
        timestamptz created_at
    }
    document_chunks {
        int id PK
        uuid document_id FK
        int chunk_index
        text content
        vector embedding "384-d, HNSW cosine index"
    }
```

## Indexes

| Index | Purpose |
|---|---|
| `ix_documents_fulltext` (GIN on `to_tsvector('english', extracted_text)`) | keyword search with `websearch_to_tsquery` (supports `"phrases"`, `OR`, `-exclude`) |
| `ix_document_chunks_embedding_hnsw` (HNSW, `vector_cosine_ops`) | semantic search |
| `invoices.invoice_number_norm` | duplicate and cross-verification lookups |
| `invoices.supplier_name`, `invoice_date`, `total`, `needs_review` | filters |
| `documents.status`, `file_type`, `sha256`, `created_at` | filters, duplicate files, ordering |

## Validation issue codes

| Code | Severity | Meaning |
|---|---|---|
| `MISSING_FIELD` | error (required) / warning (optional) | Required: invoice_number, invoice_date, supplier_name, total |
| `MISSING_LINE_ITEMS` | warning | No line items found |
| `NEGATIVE_AMOUNT` | error | Negative subtotal/tax/total or line value |
| `ZERO_TOTAL`, `UNUSUAL_TAX_RATE` | warning | Total is 0, tax > 50% of subtotal |
| `TOTAL_MISMATCH` | error | subtotal + tax != total (tolerance 0.02) |
| `LINE_ITEMS_MISMATCH` | error | Sum of line amounts != subtotal (or total - tax) |
| `LINE_ITEM_MATH` | error | qty x unit price != line amount |
| `FUTURE_DATE`, `OLD_DATE` | warning | Implausible date |
| `LOW_CONFIDENCE` | warning, forces review | A field's confidence < 0.6 |
| `DUPLICATE_FILE` | error | Same SHA-256 already uploaded |
| `DUPLICATE_INVOICE` | error | Same invoice number + supplier in another PDF/image (or twice in one document) |
| `CROSS_MISMATCH` | error | Same invoice in another document with different date/amounts/currency/customer |
| `CROSS_VERIFIED` | info | Matches the record in a spreadsheet register |
| `NO_INVOICE_FOUND` | error | Nothing could be extracted |

An invoice `needs_review` if it has any error or a `LOW_CONFIDENCE` warning. A
document is `needs_review` if any of its invoices is. A manual correction sets
that field's confidence to 1.0, logs old/new values, and re-runs validation.
