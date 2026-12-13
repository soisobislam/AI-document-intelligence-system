"""Per-invoice validation rules (pure functions, no database access)."""

from datetime import date, timedelta
from decimal import Decimal

from app.extraction.schema import AMOUNT_FIELDS, REQUIRED_FIELDS, SCALAR_FIELDS, InvoiceData
from app.validation.issues import ERROR, INFO, WARNING, Issue

MAX_REASONABLE_TAX_RATE = Decimal("0.5")


def validate_invoice(data: InvoiceData, tolerance: float = 0.02, confidence_threshold: float = 0.6) -> list[Issue]:
    tol = Decimal(str(tolerance))
    issues: list[Issue] = []
    issues += _missing_fields(data)
    issues += _numeric_values(data)
    issues += _consistency(data, tol)
    issues += _line_items(data, tol)
    issues += _dates(data)
    issues += _confidence(data, confidence_threshold)
    return issues


def requires_review(issues: list[Issue]) -> bool:
    return any(i.severity == ERROR or i.code == "LOW_CONFIDENCE" for i in issues)


def _missing_fields(data: InvoiceData) -> list[Issue]:
    issues = []
    for field in SCALAR_FIELDS:
        if getattr(data, field) is None:
            required = field in REQUIRED_FIELDS
            issues.append(
                Issue(
                    "MISSING_FIELD",
                    ERROR if required else WARNING,
                    f"{'Required' if required else 'Optional'} field '{field}' was not found",
                    field,
                )
            )
    if not data.line_items:
        issues.append(Issue("MISSING_LINE_ITEMS", WARNING, "No line items were found", "line_items"))
    return issues


def _numeric_values(data: InvoiceData) -> list[Issue]:
    issues = []
    for field in AMOUNT_FIELDS:
        value = getattr(data, field)
        if value is not None and value < 0:
            issues.append(Issue("NEGATIVE_AMOUNT", ERROR, f"'{field}' is negative ({value})", field))
    if data.total == 0:
        issues.append(Issue("ZERO_TOTAL", WARNING, "Invoice total is zero", "total"))
    has_rate = data.subtotal is not None and data.subtotal > 0 and data.tax is not None
    if has_rate and data.tax / data.subtotal > MAX_REASONABLE_TAX_RATE:
        rate = data.tax / data.subtotal * 100
        issues.append(Issue("UNUSUAL_TAX_RATE", WARNING, f"Tax is {rate:.0f}% of subtotal", "tax"))
    for i, item in enumerate(data.line_items):
        for attr in ("quantity", "unit_price", "amount"):
            value = getattr(item, attr)
            if value is not None and value < 0:
                issues.append(
                    Issue("NEGATIVE_AMOUNT", ERROR, f"Line {i + 1} {attr} is negative", "line_items", {"line": i + 1})
                )
    return issues


def _consistency(data: InvoiceData, tol: Decimal) -> list[Issue]:
    issues = []
    if data.subtotal is not None and data.tax is not None and data.total is not None:
        expected = data.subtotal + data.tax
        if abs(expected - data.total) > tol:
            issues.append(
                Issue(
                    "TOTAL_MISMATCH",
                    ERROR,
                    f"Subtotal {data.subtotal} + tax {data.tax} = {expected}, but total is {data.total}",
                    "total",
                    {"expected": str(expected), "actual": str(data.total)},
                )
            )
    elif data.subtotal is not None and data.total is not None and data.tax is None and data.subtotal > data.total + tol:
        issues.append(Issue("TOTAL_MISMATCH", ERROR, f"Subtotal {data.subtotal} exceeds total {data.total}", "total"))

    amounts = [item.amount for item in data.line_items]
    if amounts and all(a is not None for a in amounts):
        items_sum = sum(amounts, Decimal("0"))
        reference, label = data.subtotal, "subtotal"
        if reference is None and data.total is not None:
            reference, label = data.total - (data.tax or Decimal("0")), "total minus tax"
        if reference is not None and abs(items_sum - reference) > tol:
            issues.append(
                Issue(
                    "LINE_ITEMS_MISMATCH",
                    ERROR,
                    f"Line items sum to {items_sum}, but {label} is {reference}",
                    "subtotal",
                    {"line_items_sum": str(items_sum), "expected": str(reference)},
                )
            )
    return issues


def _line_items(data: InvoiceData, tol: Decimal) -> list[Issue]:
    issues = []
    for i, item in enumerate(data.line_items, start=1):
        if item.quantity is not None and item.unit_price is not None and item.amount is not None:
            expected = (item.quantity * item.unit_price).quantize(Decimal("0.01"))
            if abs(expected - item.amount) > tol:
                issues.append(
                    Issue(
                        "LINE_ITEM_MATH",
                        ERROR,
                        f"Line {i}: {item.quantity} x {item.unit_price} = {expected}, but amount is {item.amount}",
                        "line_items",
                        {"line": i, "expected": str(expected), "actual": str(item.amount)},
                    )
                )
    return issues


def _dates(data: InvoiceData) -> list[Issue]:
    if data.invoice_date is None:
        return []
    if data.invoice_date > date.today() + timedelta(days=1):
        return [Issue("FUTURE_DATE", WARNING, f"Invoice date {data.invoice_date} is in the future", "invoice_date")]
    if data.invoice_date.year < 2000:
        return [Issue("OLD_DATE", WARNING, f"Invoice date {data.invoice_date} is unusually old", "invoice_date")]
    return []


def _confidence(data: InvoiceData, threshold: float) -> list[Issue]:
    low = {f: c for f, c in data.field_confidence.items() if c < threshold}
    if not low:
        return []
    fields = ", ".join(f"{f} ({c:.2f})" for f, c in sorted(low.items()))
    return [Issue("LOW_CONFIDENCE", WARNING, f"Low extraction confidence: {fields}", None, {"fields": low})]


def info(code: str, message: str, **details) -> Issue:
    return Issue(code, INFO, message, details=details)
