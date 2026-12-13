"""The document processing pipeline: parse -> extract -> validate -> index.

Runs inside the RQ worker (or inline when QUEUE_MODE=sync). Every stage is
timed and logged as a ProcessingEvent; progress is committed after each stage
so the UI can show live status.
"""

import logging
import time
import uuid
from collections import Counter
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session_factory
from app.extraction.llm import build_llm_client
from app.extraction.schema import InvoiceData
from app.extraction.service import InvoiceExtractor
from app.models.convert import apply_data_to_invoice, invoice_to_data
from app.models.document import Document, DocumentChunk, DocumentStatus, Invoice, ProcessingEvent, ValidationIssue
from app.processing.errors import DocumentProcessingError
from app.processing.parser import parse_document
from app.search.embeddings import chunk_text, get_embedder
from app.validation.cross_check import cross_check
from app.validation.issues import ERROR, Issue
from app.validation.rules import requires_review, validate_invoice

log = logging.getLogger(__name__)
MAX_STORED_TEXT_CHARS = 5_000_000


@lru_cache
def get_extractor() -> InvoiceExtractor:
    settings = get_settings()
    return InvoiceExtractor(settings, build_llm_client(settings))


def process_document(document_id: str | uuid.UUID) -> None:
    session = get_session_factory()()
    try:
        _run(session, uuid.UUID(str(document_id)))
    finally:
        session.close()


def _log_event(
    session: Session,
    doc: Document,
    stage: str,
    status: str,
    started: float | None = None,
    message: str | None = None,
    **details,
) -> None:
    duration = int((time.perf_counter() - started) * 1000) if started else None
    session.add(
        ProcessingEvent(
            document_id=doc.id, stage=stage, status=status, message=message, details=details, duration_ms=duration
        )
    )


def _run(session: Session, document_id: uuid.UUID) -> None:
    doc = session.get(Document, document_id)
    if doc is None:
        log.warning("Document %s no longer exists; skipping", document_id)
        return

    settings = get_settings()
    t0 = time.perf_counter()
    _reset(session, doc)
    stage = "parse"
    try:
        started = time.perf_counter()
        parsed = parse_document(Path(doc.storage_path), doc.filename)
        doc.page_count = len(parsed.pages) or len(parsed.tables)
        doc.extraction_mode = parsed.mode
        doc.ocr_confidence = parsed.ocr_confidence
        doc.extracted_text = parsed.text[:MAX_STORED_TEXT_CHARS].replace("\x00", "")
        _log_event(
            session,
            doc,
            stage,
            "ok",
            started,
            mode=parsed.mode,
            pages=doc.page_count,
            ocr_confidence=parsed.ocr_confidence,
        )
        _progress(session, doc, 40)

        stage = "extract"
        started = time.perf_counter()
        extracted = get_extractor().extract_document(parsed)
        methods = dict(Counter(d.method for d in extracted))
        _log_event(session, doc, stage, "ok", started, invoices=len(extracted), methods=methods)
        _progress(session, doc, 70)

        stage = "validate"
        started = time.perf_counter()
        any_review = _store_and_validate(session, doc, extracted, settings)
        _log_event(session, doc, stage, "ok", started, needs_review=any_review)
        _progress(session, doc, 85)

        stage = "index"
        started = time.perf_counter()
        chunk_count = _index(session, doc, settings)
        _log_event(session, doc, stage, "ok", started, chunks=chunk_count)

        doc.status = DocumentStatus.NEEDS_REVIEW if any_review else DocumentStatus.COMPLETED
        _finish(session, doc, t0)
    except DocumentProcessingError as exc:
        # Permanent failure (corrupted/unsupported file): retrying will not help.
        _fail(session, doc, stage, exc, t0)
    except Exception as exc:
        _fail(session, doc, stage, exc, t0)
        raise  # let RQ record the failure and apply its retry policy


def _reset(session: Session, doc: Document) -> None:
    """Clear results from a previous run so reprocessing is idempotent."""
    doc.invoices.clear()
    doc.issues.clear()
    session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    doc.status = DocumentStatus.PROCESSING
    doc.progress = 5
    doc.error_message = None
    doc.attempts += 1
    _log_event(session, doc, "processing", "started", attempt=doc.attempts)
    session.commit()


def _progress(session: Session, doc: Document, value: int) -> None:
    doc.progress = value
    session.commit()


def _store_and_validate(session: Session, doc: Document, extracted: list[InvoiceData], settings) -> bool:
    if not extracted:
        session.add(
            ValidationIssue(
                document_id=doc.id,
                code="NO_INVOICE_FOUND",
                severity=ERROR,
                message="No invoice data could be extracted from this document",
            )
        )
        return True

    invoices = []
    for position, data in enumerate(extracted):
        invoice = Invoice(document_id=doc.id, position=position)
        apply_data_to_invoice(data, invoice)
        session.add(invoice)
        invoices.append(invoice)
    session.flush()  # assign ids so other documents' checks can see them

    seen: dict[str, Invoice] = {}
    any_review = False
    for invoice in invoices:
        issues = validate_invoice(
            invoice_to_data(invoice), settings.amount_tolerance, settings.review_confidence_threshold
        )
        issues += cross_check(session, invoice, doc)
        if invoice.invoice_number_norm in seen:
            issues.append(
                Issue(
                    "DUPLICATE_INVOICE",
                    ERROR,
                    f"Invoice {invoice.invoice_number} appears more than once in this document",
                    "invoice_number",
                    {"other_invoice_id": str(seen[invoice.invoice_number_norm].id)},
                )
            )
        elif invoice.invoice_number_norm:
            seen[invoice.invoice_number_norm] = invoice
        save_issues(session, doc, invoice, issues)
        any_review |= invoice.needs_review
    return any_review


def save_issues(session: Session, doc: Document, invoice: Invoice, issues: list[Issue]) -> None:
    for issue in issues:
        session.add(
            ValidationIssue(
                document_id=doc.id,
                invoice_id=invoice.id,
                code=issue.code,
                severity=issue.severity,
                field=issue.field,
                message=issue.message,
                details=issue.details,
            )
        )
    invoice.needs_review = requires_review(issues)


def _index(session: Session, doc: Document, settings) -> int:
    chunks = chunk_text(doc.extracted_text or "", settings.chunk_size_chars, settings.chunk_overlap_chars)
    if not chunks:
        return 0
    embedder = get_embedder(settings)
    batch = 256
    for start in range(0, len(chunks), batch):
        part = chunks[start : start + batch]
        for i, (content, vector) in enumerate(zip(part, embedder.embed(part)), start=start):
            session.add(DocumentChunk(document_id=doc.id, chunk_index=i, content=content, embedding=vector))
    return len(chunks)


def _finish(session: Session, doc: Document, t0: float) -> None:
    doc.progress = 100
    doc.processed_at = datetime.now(UTC)
    doc.processing_ms = int((time.perf_counter() - t0) * 1000)
    _log_event(session, doc, "processing", "ok", t0, final_status=doc.status.value)
    session.commit()


def _fail(session: Session, doc: Document, stage: str, exc: Exception, t0: float) -> None:
    log.exception("Processing failed for document %s at stage %s", doc.id, stage)
    session.rollback()
    doc = session.get(Document, doc.id)
    doc.status = DocumentStatus.FAILED
    doc.error_message = f"{stage}: {exc}"[:2000]
    doc.processing_ms = int((time.perf_counter() - t0) * 1000)
    _log_event(session, doc, stage, "failed", t0, message=str(exc)[:2000], error_type=type(exc).__name__)
    session.commit()
