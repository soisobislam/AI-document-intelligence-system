"""Cross-document checks: duplicates, PDF-vs-PDF and PDF-vs-Excel verification.

Two invoices are considered the *same invoice* when their normalised invoice
numbers match and their suppliers do not clearly differ (invoice numbers are
only unique per supplier).

* identical file hash                      -> DUPLICATE_FILE   (error)
* same invoice, conflicting field values   -> CROSS_MISMATCH   (error)
* same invoice, two non-spreadsheet docs   -> DUPLICATE_INVOICE (error, e.g. paid twice)
* same invoice, spreadsheet vs PDF/image   -> CROSS_VERIFIED   (info, values agree)
"""

from decimal import Decimal
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.document import Document, DocumentStatus, Invoice
from app.validation.issues import ERROR, INFO, Issue

SPREADSHEET_TYPES = {"xlsx", "xls", "csv"}
_NAME_MATCH = 80
_COMPARED_FIELDS = ("invoice_date", "subtotal", "tax", "total", "currency", "customer_name")


def _same_name(a: str | None, b: str | None) -> bool:
    return not a or not b or fuzz.token_sort_ratio(a.lower(), b.lower()) >= _NAME_MATCH


def is_same_invoice(a: Invoice, b: Invoice) -> bool:
    return (
        bool(a.invoice_number_norm)
        and a.invoice_number_norm == b.invoice_number_norm
        and _same_name(a.supplier_name, b.supplier_name)
    )


def compare_invoices(a: Invoice, b: Invoice, tolerance: Decimal = Decimal("0.02")) -> dict[str, dict[str, Any]]:
    """Fields where both invoices have a value and the values disagree."""
    mismatches = {}
    for field in _COMPARED_FIELDS:
        va, vb = getattr(a, field), getattr(b, field)
        if va is None or vb is None:
            continue
        if isinstance(va, Decimal):
            differs = abs(va - vb) > tolerance
        elif field == "customer_name":
            differs = not _same_name(va, vb)
        else:
            differs = va != vb
        if differs:
            mismatches[field] = {"this": str(va), "other": str(vb)}
    return mismatches


def cross_check(session: Session, invoice: Invoice, document: Document) -> list[Issue]:
    if not invoice.invoice_number_norm:
        return []
    candidates = session.scalars(
        select(Invoice)
        .join(Document)
        .options(joinedload(Invoice.document))
        .where(
            Invoice.invoice_number_norm == invoice.invoice_number_norm,
            Invoice.document_id != document.id,
            Document.status != DocumentStatus.FAILED,
        )
        .order_by(Document.created_at)
    ).all()

    issues = []
    for other in candidates:
        if not is_same_invoice(invoice, other):
            continue
        ref = {
            "other_document_id": str(other.document_id),
            "other_filename": other.document.filename,
            "other_invoice_id": str(other.id),
        }
        if other.document.sha256 == document.sha256:
            message = f"Identical file already uploaded as '{other.document.filename}'"
            issues.append(Issue("DUPLICATE_FILE", ERROR, message, "invoice_number", ref))
            continue
        mismatches = compare_invoices(invoice, other)
        if mismatches:
            fields = ", ".join(mismatches)
            issues.append(
                Issue(
                    "CROSS_MISMATCH",
                    ERROR,
                    f"Values differ from '{other.document.filename}' for: {fields}",
                    None,
                    {**ref, "fields": mismatches},
                )
            )
        elif document.file_type in SPREADSHEET_TYPES or other.document.file_type in SPREADSHEET_TYPES:
            issues.append(
                Issue("CROSS_VERIFIED", INFO, f"Matches the record in '{other.document.filename}'", None, ref)
            )
        else:
            issues.append(
                Issue(
                    "DUPLICATE_INVOICE",
                    ERROR,
                    f"Invoice {invoice.invoice_number} also appears in '{other.document.filename}'",
                    "invoice_number",
                    ref,
                )
            )
    return issues


def cross_verify_documents(source: Document, target: Document) -> dict[str, Any]:
    """Explicit comparison of two documents (e.g. a PDF batch against an Excel register)."""
    matched, unmatched_source = [], []
    remaining = list(target.invoices)
    for inv in source.invoices:
        partner = next((t for t in remaining if is_same_invoice(inv, t)), None)
        if partner is None:
            unmatched_source.append(_summary(inv))
            continue
        remaining.remove(partner)
        mismatches = compare_invoices(inv, partner)
        matched.append(
            {
                "invoice_number": inv.invoice_number,
                "source_invoice_id": str(inv.id),
                "target_invoice_id": str(partner.id),
                "status": "mismatch" if mismatches else "match",
                "mismatches": mismatches,
            }
        )
    return {
        "source_document_id": str(source.id),
        "target_document_id": str(target.id),
        "matched": matched,
        "only_in_source": unmatched_source,
        "only_in_target": [_summary(t) for t in remaining],
        "summary": {
            "matches": sum(m["status"] == "match" for m in matched),
            "mismatches": sum(m["status"] == "mismatch" for m in matched),
            "only_in_source": len(unmatched_source),
            "only_in_target": len(remaining),
        },
    }


def _summary(inv: Invoice) -> dict[str, Any]:
    return {
        "invoice_id": str(inv.id),
        "invoice_number": inv.invoice_number,
        "total": str(inv.total) if inv.total is not None else None,
    }
