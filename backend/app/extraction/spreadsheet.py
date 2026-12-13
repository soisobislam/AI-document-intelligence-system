"""Deterministic extraction from spreadsheet grids (no LLM needed).

Two layouts are recognised per sheet:

* **Register** - a header row with an invoice-number column; every row (or
  group of rows sharing an invoice number) is one invoice. Typical for
  accounting exports and the "Excel" side of PDF-vs-Excel verification.
* **Single invoice** - key/value cells ("Invoice No | INV-1") around a
  line-item table.

Sheets that match neither are returned as None so the caller can fall back to
text extraction on the sheet's contents.
"""

import re
from collections.abc import Iterable

from app.extraction.normalize import clean_name, detect_currency, parse_amount, parse_date
from app.extraction.schema import InvoiceData, LineItem
from app.processing.content import SheetTable

CONFIDENCE = 0.95
_HEADER_SCAN_ROWS = 30

SYNONYMS: dict[str, set[str]] = {
    "invoice_number": {
        "invoice number",
        "invoice no",
        "invoice",
        "invoice id",
        "inv no",
        "inv number",
        "invoice num",
        "bill no",
        "bill number",
        "invoice ref",
        "invoice reference",
    },
    "invoice_date": {"invoice date", "date", "inv date", "issue date", "bill date", "date of issue"},
    "supplier_name": {"supplier", "supplier name", "vendor", "vendor name", "seller", "from", "issued by"},
    "customer_name": {"customer", "customer name", "client", "client name", "buyer", "bill to", "billed to", "sold to"},
    "subtotal": {"subtotal", "sub total", "net amount", "net total", "net"},
    "tax": {"tax", "vat", "gst", "tax amount", "vat amount", "sales tax"},
    "total": {"total", "grand total", "amount due", "total amount", "invoice total", "gross amount", "total due"},
    "currency": {"currency", "ccy", "currency code"},
    "description": {"description", "item", "item description", "product", "service", "details", "particulars"},
    "quantity": {"qty", "quantity", "units", "qty."},
    "unit_price": {"unit price", "price", "rate", "unit cost", "price per unit"},
    "amount": {"amount", "line total", "line amount", "ext price", "extended price", "item total"},
}
_LOOKUP = {syn: field for field, syns in SYNONYMS.items() for syn in syns}
_INVOICE_FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
)
_ITEM_FIELDS = ("description", "quantity", "unit_price", "amount")


def _norm(cell: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", cell.lower().replace("#", " no "))).strip()


def _field_for(cell: str) -> str | None:
    return _LOOKUP.get(_norm(cell))


def extract_from_sheet(sheet: SheetTable) -> list[InvoiceData] | None:
    header_index, columns = _find_header(sheet.rows)
    kv = _key_values(sheet.rows[:header_index] if header_index is not None else sheet.rows)

    if header_index is not None and "invoice_number" in columns:
        return _register(sheet, header_index, columns, kv)
    if header_index is not None and "description" in columns:
        # Totals usually sit in key/value rows below the item table, so scan the whole sheet.
        return [_single_invoice(sheet, header_index, columns, _key_values(sheet.rows))]
    if kv:
        data = InvoiceData(method="spreadsheet", source_ref=f"sheet {sheet.name}")
        _apply(data, kv)
        return [data] if data.found_fields() >= 2 else None
    return None


def _find_header(rows: list[list[str]]) -> tuple[int | None, dict[str, int]]:
    best_index, best_columns = None, {}
    for i, row in enumerate(rows[:_HEADER_SCAN_ROWS]):
        columns: dict[str, int] = {}
        for j, cell in enumerate(row):
            field = _field_for(cell) if cell else None
            if field and field not in columns:
                columns[field] = j
        # A key/value row ("Invoice No | INV-1") is not a header: headers have several labels.
        if len(columns) >= 3 and len(columns) > len(best_columns):
            best_index, best_columns = i, columns
    return best_index, best_columns


def _key_values(rows: Iterable[list[str]]) -> dict[str, str]:
    """Rows shaped like ["Invoice No:", "INV-1"] -> {"invoice_number": "INV-1"}."""
    found: dict[str, str] = {}
    for row in rows:
        cells = [c for c in row if c]
        for k in range(len(cells) - 1):
            field = _field_for(cells[k])
            if field in _INVOICE_FIELDS and field not in found and _field_for(cells[k + 1]) is None:
                found[field] = cells[k + 1]
    return found


def _apply(data: InvoiceData, values: dict[str, str]) -> None:
    for field, raw in values.items():
        if not raw:
            continue
        if field in ("subtotal", "tax", "total"):
            data.set(field, parse_amount(raw), CONFIDENCE)
        elif field == "invoice_date":
            parsed, ambiguous = parse_date(raw)
            data.set(field, parsed, 0.55 if ambiguous else CONFIDENCE)
        elif field == "currency":
            data.set(field, detect_currency(raw), CONFIDENCE)
        elif field in ("supplier_name", "customer_name", "invoice_number"):
            data.set(field, clean_name(raw), CONFIDENCE)


def _cell(row: list[str], columns: dict[str, int], field: str) -> str:
    j = columns.get(field)
    return row[j] if j is not None and j < len(row) else ""


def _line_item(row: list[str], columns: dict[str, int]) -> LineItem | None:
    item = LineItem(
        description=clean_name(_cell(row, columns, "description")),
        quantity=parse_amount(_cell(row, columns, "quantity")),
        unit_price=parse_amount(_cell(row, columns, "unit_price")),
        amount=parse_amount(_cell(row, columns, "amount")),
    )
    return item if item.description or item.amount is not None else None


def _register(sheet: SheetTable, header: int, columns: dict[str, int], kv: dict[str, str]) -> list[InvoiceData]:
    groups: dict[str, list[tuple[int, list[str]]]] = {}
    for offset, row in enumerate(sheet.rows[header + 1 :], start=header + 2):
        number = _cell(row, columns, "invoice_number")
        if number and not _field_for(number):
            groups.setdefault(number, []).append((offset, row))

    has_items = any(f in columns for f in ("description", "quantity", "unit_price"))
    invoices = []
    for rows in groups.values():
        first, last = rows[0][0], rows[-1][0]
        data = InvoiceData(method="spreadsheet", source_ref=f"sheet {sheet.name} rows {first}-{last}")
        values = dict(kv)  # sheet-level defaults such as a supplier written above the table
        for field in _INVOICE_FIELDS:
            cell = next((v for _, r in rows if (v := _cell(r, columns, field))), "")
            if cell:
                values[field] = cell
        _apply(data, values)
        if has_items:
            data.line_items = [item for _, r in rows if (item := _line_item(r, columns))]
            if data.line_items:
                data.field_confidence["line_items"] = CONFIDENCE
        invoices.append(data)
    return invoices


def _single_invoice(sheet: SheetTable, header: int, columns: dict[str, int], kv: dict[str, str]) -> InvoiceData:
    data = InvoiceData(method="spreadsheet", source_ref=f"sheet {sheet.name}")
    _apply(data, kv)
    for row in sheet.rows[header + 1 :]:
        first_cell = next((c for c in row if c), "")
        if _field_for(first_cell) in _INVOICE_FIELDS:
            break  # reached the totals block
        item = _line_item(row, columns)
        if item:
            data.line_items.append(item)
    if data.line_items:
        data.field_confidence["line_items"] = CONFIDENCE
    if not data.currency:
        data.set("currency", detect_currency(sheet.to_text()), CONFIDENCE)
    return data
