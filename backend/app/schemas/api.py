"""Request/response models for the REST API."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.extraction.schema import LineItem
from app.models.document import DocumentStatus


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class IssueOut(ORMModel):
    id: int
    invoice_id: uuid.UUID | None
    code: str
    severity: str
    field: str | None
    message: str
    details: dict[str, Any]


class EventOut(ORMModel):
    id: int
    stage: str
    status: str
    message: str | None
    details: dict[str, Any]
    duration_ms: int | None
    created_at: datetime


class InvoiceOut(ORMModel):
    id: uuid.UUID
    document_id: uuid.UUID
    position: int
    source_ref: str | None
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    currency: str | None
    line_items: list[LineItem]
    field_confidence: dict[str, float]
    extraction_method: str
    extraction_notes: list[str]
    needs_review: bool
    is_corrected: bool


class DocumentSummary(ORMModel):
    id: uuid.UUID
    filename: str
    file_type: str
    size_bytes: int
    status: DocumentStatus
    progress: int
    error_message: str | None
    page_count: int | None
    extraction_mode: str | None
    processing_ms: int | None
    created_at: datetime
    processed_at: datetime | None
    invoice_count: int = 0
    issue_count: int = 0


class DocumentDetail(DocumentSummary):
    sha256: str
    ocr_confidence: float | None
    attempts: int
    invoices: list[InvoiceOut]
    issues: list[IssueOut]
    events: list[EventOut]


class DocumentStatusOut(ORMModel):
    id: uuid.UUID
    status: DocumentStatus
    progress: int
    error_message: str | None


class UploadRejected(BaseModel):
    filename: str
    reason: str


class UploadResponse(BaseModel):
    accepted: list[DocumentStatusOut]
    rejected: list[UploadRejected]


class DocumentPage(BaseModel):
    items: list[DocumentSummary]
    total: int
    limit: int
    offset: int


class InvoiceCorrection(BaseModel):
    """Only the fields present in the request body are changed."""

    model_config = ConfigDict(extra="forbid")

    invoice_number: str | None = Field(default=None, max_length=100)
    invoice_date: date | None = None
    supplier_name: str | None = Field(default=None, max_length=255)
    customer_name: str | None = Field(default=None, max_length=255)
    subtotal: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    tax: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    total: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    line_items: list[LineItem] | None = None

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, v: str | None) -> str | None:
        return v.upper() if v else v


class SemanticHitOut(BaseModel):
    document: DocumentSummary
    score: float
    snippet: str


class CrossVerifyRequest(BaseModel):
    source_document_id: uuid.UUID
    target_document_id: uuid.UUID


class ReprocessResponse(BaseModel):
    requeued: list[uuid.UUID]


class StatsOut(BaseModel):
    documents_by_status: dict[str, int]
    invoices: int
    invoices_needing_review: int
    open_errors: int
    avg_processing_ms: float | None
