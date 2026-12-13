# Architecture

## Overview

```mermaid
flowchart LR
    U[User / browser] -->|upload, review, search| FE[Next.js frontend :3000]
    FE -->|REST JSON| API[FastAPI backend :8000]
    API -->|store file| FS[(Upload volume)]
    API -->|metadata, results| PG[(PostgreSQL + pgvector)]
    API -->|enqueue job id| RQ[(Redis queue)]
    RQ --> W1[RQ worker 1]
    RQ --> W2[RQ worker N]
    W1 & W2 -->|read file| FS
    W1 & W2 -->|results, events, embeddings| PG
    W1 & W2 -.->|optional| LLM[Gemini API / Ollama]
```

The API never does heavy work inside a request: it streams the upload to disk,
writes a `documents` row with status `queued`, and pushes the document id onto
Redis. Workers pick jobs up, run the pipeline, and commit progress after every
stage, so the UI can poll `/api/documents/{id}/status`. Throughput scales by
adding workers (`docker compose up -d --scale worker=4`).

## Processing pipeline

```mermaid
flowchart TD
    A[Uploaded file] --> B{Detect type<br/>magic bytes}
    B -->|PDF| C[PyMuPDF text layer per page]
    C -->|page has < 25 chars| D[Render page 300 DPI]
    B -->|JPG/PNG/TIFF| D2[Load frames, multi-page TIFF]
    D & D2 --> E[OpenCV: grayscale, upscale, denoise,<br/>projection-profile deskew, Otsu]
    E --> F[Tesseract OCR, pages in parallel]
    B -->|XLSX/XLS/CSV| G[pandas / csv: every sheet as a grid]
    B -->|mismatch / unreadable| X[CorruptedFileError -> status failed]
    C & F --> H[Rebuild lines from word boxes]
    H --> I[Split into invoices by invoice number]
    I --> J{LLM configured?}
    J -->|yes| K[Gemini / Ollama JSON-schema extraction]
    K --> L[Grounding: drop values not in the text]
    L --> M[Fill gaps from rule-based extractor]
    J -->|no or LLM error| N[Rule-based extractor]
    G --> O[Spreadsheet extractor:<br/>register rows or key/value + item table]
    M & N & O --> P[Validation rules]
    P --> Q[Cross-document checks:<br/>duplicates, PDF-PDF, PDF-Excel]
    Q --> R[Chunk + embed text -> pgvector]
    R --> S[status completed / needs_review]
```

## Design decisions

| Decision | Why |
|---|---|
| **FastAPI + SQLAlchemy 2** | Typed request/response models, automatic OpenAPI docs at `/docs`, mature ORM. |
| **PostgreSQL + pgvector** (one database) | Relational data, JSONB, full-text search (GIN index on `to_tsvector`) and vector search (HNSW index) in one place. No second datastore to keep consistent. |
| **Redis + RQ** | Simple, reliable job queue in Python. Retries (2, with back-off) only for unexpected errors; corrupted files fail permanently with a clear message. `SimpleWorker` keeps the embedding model warm in memory. |
| **Text layer first, OCR only when needed** | A 1000-page digital PDF parses in ~0.2 s; OCR is ~100x slower, so it only runs on pages without text. |
| **Parallel OCR, `OMP_THREAD_LIMIT=1`** | Tesseract runs as a subprocess, so a thread pool gives real parallelism. Its own OpenMP threads are disabled to avoid CPU oversubscription. |
| **Projection-profile deskew** | More robust than `minAreaRect` on noisy scans; this fix took line-item accuracy on scans from 33% to 100% in the evaluation. |
| **LLM + grounding + rules (hybrid)** | The LLM handles unseen layouts. Every scalar value it returns must be found in the document text, otherwise it is discarded (no invented values). Gaps are filled by the deterministic extractor, and if the LLM is down or rate-limited the rules take over, so processing never stops because of the LLM. |
| **Deterministic spreadsheet extraction** | Spreadsheets are already structured: header synonyms map columns to fields. Faster, free and more accurate than sending a grid to an LLM. |
| **Per-field confidence** | Drives the `needs_review` flag (< 0.6) and is shown as a coloured dot next to every field in the UI. Low OCR quality lowers confidence. |
| **Local embeddings (all-MiniLM-L6-v2)** | Free, private, runs on CPU. A hashing embedder is the fallback when the model is not installed (and in tests). |
| **Gemini free tier** | No paid keys needed. The client is behind a small interface, so Ollama (fully local) is a config switch. |

## Security

- Upload limits: size (`MAX_UPLOAD_MB`, enforced while streaming), file count, extension allow-list, and magic-byte check (a PDF renamed to `.png` is rejected).
- Files are stored under a random UUID name; the client filename is never used as a path.
- Optional API key (`API_KEY`) checked with a constant-time comparison; CORS restricted to `CORS_ORIGINS`.
- The backend container runs as a non-root user. Decompression-bomb guard on images.
- Document text is passed to the LLM as data inside `<document>` tags with a strict system prompt, and the output is schema-validated and grounded, which limits prompt-injection impact.

## Reliability

- Every stage writes a `processing_events` row with its duration; failures record the stage and error type.
- Reprocessing is idempotent: previous invoices, issues and chunks are removed first.
- `POST /api/documents/reprocess-failed` re-queues every failed document.
- LLM calls retry with exponential back-off on 429/5xx and honour `Retry-After`.

## Known limitations / next steps

- Schema is created with `create_all`; a production system should use Alembic migrations.
- A worker that crashes mid-job leaves the document in `processing`; a periodic sweeper that re-queues stale jobs would fix this.
- Invoices are split on invoice-number changes; multi-invoice pages (two invoices on one page) are not split.
- Rule-based extraction is tuned to common English invoice labels. Real-world variety is what the LLM path is for.
- No user accounts or per-user permissions (single API key only).
