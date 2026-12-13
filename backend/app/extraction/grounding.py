"""Anti-hallucination guard: drop LLM values that do not appear in the source text."""

import re

from rapidfuzz import fuzz

from app.extraction.normalize import CURRENCY_SYMBOLS, find_amounts, normalize_invoice_number
from app.extraction.schema import AMOUNT_FIELDS, InvoiceData

_NAME_MATCH_THRESHOLD = 85


def ground(data: InvoiceData, source_text: str) -> InvoiceData:
    """Remove every value the LLM returned that cannot be found in the document."""
    lower_text = source_text.lower()
    compact_text = re.sub(r"[^A-Z0-9]", "", source_text.upper())
    amounts = set(find_amounts(source_text))

    if data.invoice_number and normalize_invoice_number(data.invoice_number) not in compact_text:
        data.clear("invoice_number", f"Discarded invoice_number '{data.invoice_number}': not found in document")

    for field in ("supplier_name", "customer_name"):
        value = getattr(data, field)
        if value and fuzz.partial_ratio(value.lower(), lower_text) < _NAME_MATCH_THRESHOLD:
            data.clear(field, f"Discarded {field} '{value}': not found in document")

    for field in AMOUNT_FIELDS:
        value = getattr(data, field)
        if value is not None and value not in amounts and -value not in amounts:
            data.clear(field, f"Discarded {field} {value}: amount not printed in document")

    if (
        data.invoice_date
        and str(data.invoice_date.year) not in source_text
        and f"{data.invoice_date.year % 100:02d}" not in source_text
    ):
        data.clear("invoice_date", f"Discarded invoice_date {data.invoice_date}: year not found in document")

    if (
        data.currency
        and data.currency not in source_text.upper()
        and not any(symbol in source_text for symbol, code in CURRENCY_SYMBOLS.items() if code == data.currency)
        and not (data.currency == "BDT" and re.search(r"\b(?:tk|taka)\b", lower_text))
    ):
        data.clear("currency", f"Discarded currency {data.currency}: no symbol or code in document")

    kept = [item for item in data.line_items if item.amount is None or item.amount in amounts]
    if len(kept) != len(data.line_items):
        data.notes.append(f"Discarded {len(data.line_items) - len(kept)} line item(s) with amounts not in document")
        data.line_items = kept
    return data
