"""The structured result of invoice extraction, shared by every extractor."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

SCALAR_FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
)
REQUIRED_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "total")
AMOUNT_FIELDS = ("subtotal", "tax", "total")


class LineItem(BaseModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None


class InvoiceData(BaseModel):
    """Every field is optional: an unknown value stays None, it is never guessed."""

    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    line_items: list[LineItem] = Field(default_factory=list)

    # Per-field confidence in [0, 1]; a missing key means the field was not found.
    field_confidence: dict[str, float] = Field(default_factory=dict)
    method: str = "rules"
    notes: list[str] = Field(default_factory=list)
    source_ref: str | None = None

    def set(self, field: str, value, confidence: float) -> None:
        """Assign a value with its confidence (ignores None)."""
        if value is None or value == "":
            return
        setattr(self, field, value)
        self.field_confidence[field] = round(confidence, 2)

    def clear(self, field: str, note: str) -> None:
        setattr(self, field, None)
        self.field_confidence.pop(field, None)
        self.notes.append(note)

    def found_fields(self) -> int:
        return sum(getattr(self, f) is not None for f in SCALAR_FIELDS)
