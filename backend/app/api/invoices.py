"""Invoice endpoints: manual corrections and review approval."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.extraction.normalize import normalize_invoice_number
from app.models.convert import invoice_to_data
from app.models.document import Document, DocumentStatus, Invoice, ProcessingEvent, ValidationIssue
from app.schemas.api import InvoiceCorrection, InvoiceOut
from app.validation.cross_check import cross_check
from app.validation.rules import validate_invoice
from app.worker.pipeline import save_issues

router = APIRouter(prefix="/invoices", tags=["invoices"])


def _get_invoice(invoice_id: uuid.UUID, db: Session) -> Invoice:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    if invoice.document.status in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is being processed")
    return invoice


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: uuid.UUID, db: Session = Depends(get_db)) -> Invoice:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return invoice


@router.patch("/{invoice_id}", response_model=InvoiceOut)
def correct_invoice(invoice_id: uuid.UUID, correction: InvoiceCorrection, db: Session = Depends(get_db)) -> Invoice:
    """Apply manual corrections, keep an audit trail, and re-run validation."""
    invoice = _get_invoice(invoice_id, db)
    changes = correction.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No fields to update")

    audit = {}
    confidence = dict(invoice.field_confidence or {})
    for field, new_value in changes.items():
        old_value = getattr(invoice, field)
        if field == "line_items":
            new_value = [item.model_dump(mode="json") for item in correction.line_items or []]
        setattr(invoice, field, new_value)
        confidence[field] = 1.0  # a human confirmed this value
        audit[field] = {"old": _jsonable(old_value), "new": _jsonable(new_value)}
    invoice.field_confidence = confidence
    invoice.invoice_number_norm = normalize_invoice_number(invoice.invoice_number)
    invoice.is_corrected = True

    db.add(
        ProcessingEvent(
            document_id=invoice.document_id,
            stage="correction",
            status="ok",
            message=f"Manual correction of invoice {invoice.invoice_number or invoice.id}",
            details={"invoice_id": str(invoice.id), "changes": audit},
        )
    )
    revalidate(db, invoice)
    db.commit()
    db.refresh(invoice)
    return invoice


@router.post("/{invoice_id}/approve", response_model=InvoiceOut)
def approve_invoice(invoice_id: uuid.UUID, db: Session = Depends(get_db)) -> Invoice:
    """A reviewer accepts the invoice as-is (e.g. a genuine supplier error was confirmed)."""
    invoice = _get_invoice(invoice_id, db)
    invoice.needs_review = False
    db.add(
        ProcessingEvent(
            document_id=invoice.document_id,
            stage="review",
            status="ok",
            message="Invoice approved by reviewer",
            details={"invoice_id": str(invoice.id), "approved_at": datetime.now(UTC).isoformat()},
        )
    )
    refresh_document_status(db, invoice.document)
    db.commit()
    db.refresh(invoice)
    return invoice


def revalidate(db: Session, invoice: Invoice) -> None:
    settings = get_settings()
    db.execute(delete(ValidationIssue).where(ValidationIssue.invoice_id == invoice.id))
    db.flush()
    issues = validate_invoice(invoice_to_data(invoice), settings.amount_tolerance, settings.review_confidence_threshold)
    issues += cross_check(db, invoice, invoice.document)
    save_issues(db, invoice.document, invoice, issues)
    db.flush()
    db.expire(invoice.document, ["issues"])
    refresh_document_status(db, invoice.document)


def refresh_document_status(db: Session, doc: Document) -> None:
    db.flush()
    db.refresh(doc, ["invoices", "issues"])
    doc_level_errors = any(i.invoice_id is None and i.severity == "error" for i in doc.issues)
    review = doc_level_errors or any(inv.needs_review for inv in doc.invoices)
    doc.status = DocumentStatus.NEEDS_REVIEW if review else DocumentStatus.COMPLETED


def _jsonable(value):
    if value is None or isinstance(value, (str, int, float, bool, list, dict)):
        return value
    return str(value)
