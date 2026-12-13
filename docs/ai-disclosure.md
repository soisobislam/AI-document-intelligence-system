# AI usage disclosure

## AI-assisted development

This project was built with the help of an AI coding assistant (Anthropic's
Claude, via Claude Code). The assistant was given the assignment PDF and the
agreed technical choices (FastAPI, PostgreSQL + pgvector, Redis queue,
Tesseract, Next.js, Gemini free tier) and was asked to write readable, tested
code. It wrote the code, the tests, the synthetic data generator and these
documents, ran the test suite and the evaluation, and fixed the problems those
runs revealed (for example the deskew algorithm and a CPU oversubscription issue
in parallel OCR).

The candidate is responsible for reviewing, running and explaining the code.
Every metric in the evaluation report was produced by running the included
scripts; none was estimated.

Prompts used with the assistant (summarised):

1. "Build the AI-powered document intelligence system described in the attached
   assignment as a downloadable zip. Keep the code as readable as possible, act as a
   senior developer, test the code and make sure it runs without errors, and make it
   efficient."
2. Agreed constraints: Google Gemini free tier only (no paid keys), swappable
   LLM with Ollama as a local fallback, local sentence-transformers embeddings,
   tests must not need a real API key, generate labelled synthetic invoices for
   tests and evaluation, report real measured metrics, include PDF-PDF and
   PDF-Excel cross-verification, duplicate detection and manual-review flags,
   beginner-friendly Docker setup with Windows notes.

## AI inside the product

The running system calls an LLM (Google Gemini by default, or a local Ollama
model) to extract invoice fields from document text. The exact prompt is in
`backend/app/extraction/prompts.py`:

- **System prompt**: extract only from the given text; return `null` and list
  the field in `uncertain_fields` when a value is absent, unreadable or
  uncertain; never compute totals; ISO dates and currency codes; ignore due
  dates.
- **User prompt**: the document text inside `<document>` tags (long documents
  keep the head and tail).
- **Output**: constrained by a JSON schema (`responseSchema` for Gemini,
  `format` for Ollama), temperature 0.

Safeguards around the model:

- Every value is checked against the source text (`grounding.py`). Values that
  do not appear in the document are discarded and the reason is recorded in the
  invoice's extraction notes.
- Fields the model marks as uncertain get 50% confidence, which sends the
  invoice to manual review.
- If the model is unavailable, rate-limited or returns invalid JSON, the
  deterministic rule-based extractor is used and the note says so.
- Embeddings for semantic search are computed locally; document text is sent
  to an external service only when `LLM_PROVIDER=gemini`.
