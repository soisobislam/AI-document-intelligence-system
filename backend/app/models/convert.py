"""Conversion between the ORM Invoice row and the InvoiceData value object."""

from app.extraction.normalize import normalize_invoice_number
from app.extraction.schema import SCALAR_FIELDS, InvoiceData, LineItem
from app.models.document import Invoice


def invoice_to_data(invoice: Invoice) -> InvoiceData:
    data = InvoiceData(
        **{f: getattr(invoice, f) for f in SCALAR_FIELDS},
        line_items=[LineItem(**item) for item in invoice.line_items or []],
        field_confidence=dict(invoice.field_confidence or {}),
        method=invoice.extraction_method,
        notes=list(invoice.extraction_notes or []),
        source_ref=invoice.source_ref,
    )
    return data


def apply_data_to_invoice(data: InvoiceData, invoice: Invoice) -> None:
    for field in SCALAR_FIELDS:
        setattr(invoice, field, getattr(data, field))
    invoice.invoice_number_norm = normalize_invoice_number(data.invoice_number)
    invoice.line_items = [item.model_dump(mode="json") for item in data.line_items]
    invoice.field_confidence = data.field_confidence
    invoice.extraction_method = data.method
    invoice.extraction_notes = data.notes
    invoice.source_ref = data.source_ref
