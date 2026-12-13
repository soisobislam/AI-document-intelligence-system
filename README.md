# Document Intelligence System

Upload invoices as PDF, scanned images, Excel or CSV files; the system extracts
the invoice data with OCR + an LLM, validates the numbers, flags anything that
needs a human, cross-checks documents against each other, and makes everything
searchable through a REST API and a web interface.

![Documents](docs/screenshots/documents.png)

| | |
|---|---|
| **Backend** | Python 3.13, FastAPI, SQLAlchemy 2, PostgreSQL 16 + pgvector, Redis + RQ workers |
| **Processing** | PyMuPDF (PDF text), Tesseract + OpenCV (OCR), pandas/openpyxl/xlrd (spreadsheets) |
| **AI** | Google Gemini (free tier) or local Ollama for extraction; local sentence-transformers embeddings for semantic search |
| **Frontend** | Next.js 16, React 19, Tailwind CSS 4 |
| **Tests** | pytest, 117 tests against a real Postgres database ([results](docs/test-results.txt)) |

Documentation: [architecture](docs/architecture.md) · [database schema](docs/db-schema.md) ·
[evaluation report](docs/evaluation-report.md) · [AI disclosure](docs/ai-disclosure.md)

---

## 1. Quick start (Docker, recommended)

You need **Docker Desktop** (Windows/macOS) or Docker Engine + Compose (Linux).

> **Windows:** install Docker Desktop with the **WSL 2** backend (the default),
> start it, and wait until it says "Engine running". Run the commands below in
> PowerShell from the project folder. Give Docker at least 4 GB of memory
> (Settings → Resources).

**Step 1. Create your settings file**

```bash
# macOS / Linux
cp .env.example .env
# Windows PowerShell
copy .env.example .env
```

**Step 2. Add a free Gemini API key (optional but recommended)**

Create a key at <https://aistudio.google.com/apikey> (Google account, no credit
card), open `.env` in a text editor and paste it:

```
GEMINI_API_KEY=your-key-here
```

Without a key the system still works: it uses the built-in rule-based
extractor (set `LLM_PROVIDER=none` to silence the warning).

**Step 3. Start everything**

```bash
docker compose up -d --build
```

The first build downloads the OCR engine and the embedding model and takes
about 5-10 minutes. Later starts take seconds. Check that all services are up:

```bash
docker compose ps
```

**Step 4. Open the app**

| What | URL |
|---|---|
| Web interface | <http://localhost:3000> |
| API documentation (Swagger, try every endpoint) | <http://localhost:8000/docs> |
| Health check | <http://localhost:8000/health> |

**Step 5. Generate sample documents to try it with**

```bash
docker compose exec backend python evaluation/generate_samples.py
```

This writes 51 labelled sample files (digital and scanned invoices, Excel/CSV
registers, corrupted files) to `evaluation/dataset/` on your computer. (On Linux,
if you get a permission error, run `mkdir -p evaluation/dataset evaluation/results && chmod 777 evaluation/dataset evaluation/results` first.) Drag some
of them onto the upload box in the web interface.

**Stop / reset**

```bash
docker compose down        # stop, keep data
docker compose down -v     # stop and delete the database and uploads
```

### Smaller image without the embedding model

The embedding model adds about 1 GB (PyTorch CPU). For a lighter build, set in `.env`:

```
WITH_EMBEDDINGS=false
EMBEDDING_PROVIDER=hash
```

Semantic search then falls back to a hashing embedder (word overlap rather than meaning).

### Fully local LLM (no data leaves your machine)

```bash
docker compose --profile ollama up -d
docker compose exec ollama ollama pull llama3.1:8b
```

Then set `LLM_PROVIDER=ollama` in `.env` and run `docker compose up -d` again.

---

## 2. Running the tests and the evaluation

```bash
# 117 automated tests (uses the docintel_test database inside the db container)
docker compose exec backend pytest

# Accuracy / speed evaluation on the labelled dataset
docker compose exec backend python evaluation/generate_samples.py
docker compose exec backend python evaluation/run_eval.py --label my-run
# -> evaluation/results/my-run.md

# Measure Gemini accuracy (needs GEMINI_API_KEY in .env)
docker compose exec -e LLM_PROVIDER=gemini backend python evaluation/run_eval.py --label gemini

# 1000-page PDF throughput benchmark
docker compose exec backend python evaluation/benchmark_large.py
```

Tests never call a real LLM: the Gemini and Ollama clients are tested against a
mocked HTTP transport.

---

## 3. Running without Docker (development)

Requirements: Python 3.12+, Node.js 20+, PostgreSQL 16 with pgvector, Redis,
Tesseract 5 (`apt install tesseract-ocr`, `brew install tesseract`, or the
[Windows installer](https://github.com/UB-Mannheim/tesseract/wiki) with its folder added to `PATH`).

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt                 # + requirements-ml.txt for real embeddings
export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/docintel
uvicorn app.main:app --reload                       # API on :8000
python -m app.worker.run                            # worker, in a second terminal
# or skip Redis entirely: QUEUE_MODE=sync uvicorn app.main:app --reload

cd ../frontend
npm install && npm run dev                          # UI on :3000
```

RQ workers do not run on native Windows Python. On Windows use Docker, WSL, or
`QUEUE_MODE=sync` (documents are then processed inside the upload request).

---

## 4. How it works

1. **Upload** (`POST /api/documents`, many files at once). Each file is streamed
   to disk with a size limit, hashed (SHA-256) and queued. The response returns
   immediately with status `queued`.
2. **Parse** (worker). The real file type is detected from its bytes. PDFs use
   the embedded text layer; pages without text are rendered at 300 DPI and
   OCRed in parallel after OpenCV clean-up (denoise, deskew, binarise). Images
   (incl. multi-page TIFF) are OCRed. Every sheet of XLSX/XLS/CSV is read.
   Corrupted, encrypted or disguised files fail with a clear message.
3. **Extract.** Multi-invoice PDFs are split by invoice number. Text goes to
   Gemini/Ollama with a strict JSON schema; any value not found in the document
   is discarded, gaps are filled by a rule-based extractor, and if the LLM is
   unavailable the rules take over. Spreadsheets are mapped deterministically
   (register rows or a single invoice layout). Each field gets a confidence.
4. **Validate.** Missing fields, negative/zero amounts, subtotal + tax ≠ total,
   line items ≠ subtotal, qty × price ≠ amount, odd dates, low confidence,
   duplicate files, duplicate invoices, and mismatches with the same invoice
   in another document (PDF vs PDF, PDF vs Excel register).
5. **Index.** Text is chunked and embedded into pgvector for semantic search;
   Postgres full-text search covers keywords.
6. **Review.** The UI shows status and progress live, the extracted fields with
   confidence dots, validation errors, the processing history and the raw text.
   Corrections are saved with an audit trail and validation re-runs instantly.

## 5. API

Interactive docs with request/response schemas: <http://localhost:8000/docs>.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/documents` | Upload one or more files (`multipart/form-data`, field `files`) |
| `GET` | `/api/documents` | List + keyword search + filters: `q`, `status`, `needs_review`, `file_type`, `supplier`, `invoice_number`, `date_from`, `date_to`, `min_total`, `max_total`, `limit`, `offset` |
| `GET` | `/api/documents/{id}` | Full result: invoices, validation issues, processing history |
| `GET` | `/api/documents/{id}/status` | Status and progress (for polling) |
| `GET` | `/api/documents/{id}/text` | Extracted text |
| `GET` | `/api/documents/{id}/file` | Original file |
| `POST` | `/api/documents/{id}/reprocess` | Re-run the pipeline for one document |
| `POST` | `/api/documents/reprocess-failed` | Re-queue every failed document |
| `DELETE` | `/api/documents/{id}` | Delete document and file |
| `GET` | `/api/invoices/{id}` | One invoice |
| `PATCH` | `/api/invoices/{id}` | Manual correction (only the fields sent), re-validates |
| `POST` | `/api/invoices/{id}/approve` | Reviewer accepts the invoice as it is |
| `GET` | `/api/search/semantic?q=...` | Meaning-based search |
| `POST` | `/api/cross-verify` | Compare two documents invoice by invoice |
| `GET` | `/api/stats` | Dashboard counters |

Example:

```bash
curl -F "files=@evaluation/dataset/digital_00.pdf" -F "files=@evaluation/dataset/register_q1.xlsx" \
     http://localhost:8000/api/documents
curl "http://localhost:8000/api/documents?q=freight&min_total=100"
curl -X PATCH -H "Content-Type: application/json" -d '{"total": "594.00"}' \
     http://localhost:8000/api/invoices/<invoice-id>
```

If `API_KEY` is set in `.env`, send it as the `X-API-Key` header (and set
`NEXT_PUBLIC_API_KEY` when building the frontend).

## 6. Configuration

All settings are environment variables (see `.env.example` and `backend/app/config.py`).

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini`, `ollama` or `none` |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | - / `gemini-2.5-flash` | Any Gemini model id available to your key works |
| `EMBEDDING_PROVIDER` | `sentence-transformers` | or `hash` |
| `OCR_WORKERS` / `OCR_DPI` | 4 / 300 | Parallel OCR pages per document, render resolution |
| `MAX_UPLOAD_MB` | 50 | Per file |
| `REVIEW_CONFIDENCE_THRESHOLD` | 0.6 | Fields below this force manual review |
| `AMOUNT_TOLERANCE` | 0.02 | Rounding tolerance for arithmetic checks |
| `API_KEY` | empty | Enables API key auth |

## 7. Suggested walkthrough for the recording

1. `docker compose up -d`, open <http://localhost:3000>.
2. Upload a mix from `evaluation/dataset/`: `digital_00.pdf`, `digital_03.pdf`
   (wrong total), `batch_multi_invoice.pdf`, `scan_medium_00.png`,
   `scanned_pdf_heavy_03.pdf`, `register_q1.xlsx`, `register_legacy.xls`,
   `invoice_00.csv`, `corrupted_fake.png`. Watch the statuses update.
3. Open `digital_03.pdf`: the `TOTAL_MISMATCH` error, confidence dots, line
   items. Fix the total, save, and show the error disappear and the correction
   in the processing history.
4. Open `register_q1.xlsx`: `CROSS_VERIFIED` and `CROSS_MISMATCH` against the PDFs.
   Then **Cross-verify** page: register vs `digital_03.pdf`.
5. Upload `digital_00.pdf` again: `DUPLICATE_FILE`.
6. Show the failed corrupted file and **Reprocess failed**.
7. **Search**: keyword with filters (supplier, amount range), then semantic.
8. <http://localhost:8000/docs>, `docker compose exec backend pytest`, and the
   evaluation report.

## 8. Project layout

```
doc-intel/
├── docker-compose.yml        db, redis, backend (API), worker, frontend, optional ollama
├── .env.example
├── backend/
│   ├── app/
│   │   ├── main.py           FastAPI app factory
│   │   ├── config.py         settings from environment
│   │   ├── db.py             engine, sessions, schema bootstrap
│   │   ├── api/              REST endpoints (documents, invoices, search)
│   │   ├── models/           SQLAlchemy tables
│   │   ├── schemas/          API request/response models
│   │   ├── processing/       type detection, PDF, OCR, images, spreadsheets
│   │   ├── extraction/       LLM clients, prompt, grounding, rules, spreadsheet mapping
│   │   ├── validation/       per-invoice rules, cross-document checks
│   │   ├── search/           embeddings, keyword and semantic queries
│   │   └── worker/           pipeline, queue, worker entry point
│   ├── samplegen/            synthetic labelled invoice generator
│   └── tests/                pytest suite
├── frontend/src/             Next.js app (documents, detail/review, search, cross-verify)
├── evaluation/               generate_samples.py, run_eval.py, benchmark_large.py, results/
└── docs/                     architecture, schema, evaluation report, AI disclosure, test results, screenshots
```
