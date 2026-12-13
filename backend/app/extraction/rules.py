"""Deterministic, regex-based invoice extractor.

Used as (1) the fallback when no LLM is configured or the LLM call fails and
(2) a gap-filler for fields the LLM left empty. Every value it returns was read
directly from the text, so it can never hallucinate.
"""

import re

from app.extraction.normalize import (
    AMOUNT_PATTERN,
    clean_name,
    detect_currency,
    find_amounts,
    parse_amount,
    parse_date,
)
from app.extraction.schema import InvoiceData, LineItem

LABELED, HEURISTIC, AMBIGUOUS = 0.9, 0.5, 0.55

_SEP = r"\s*[:#\-]?\s*"
INVOICE_NUMBER_RE = re.compile(
    r"\b(?:invoice|inv|bill)\.?\s*(?:no\.?|number|num|#|id)" + _SEP + r"([A-Z0-9][A-Z0-9\-/_.]*\d[A-Z0-9\-/_]*)",
    re.IGNORECASE,
)
# "Invoice INV-001" with no "No"/"#" label (common in compact headers); token must contain a digit.
_BARE_INVOICE_NUMBER_RE = re.compile(r"\binvoice[ \t]+([A-Z0-9][A-Z0-9\-/_.]*\d[A-Z0-9\-/_]*)", re.IGNORECASE)
_INVOICE_DATE_RE = re.compile(r"\b(?:invoice\s*date|date\s*of\s*issue|issue\s*date|billing\s*date)" + _SEP, re.I)
_GENERIC_DATE_RE = re.compile(r"(?<!due )(?<!due)\bdate" + _SEP, re.I)
_DATE_VALUE_RE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"  # 2026-12-13
    r"|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}"  # 13/12/2026
    r"|\d{1,2}[\s\-]+[A-Za-z]{3,9}\.?[\s\-,]+\d{4}"  # 13 Dec 2026
    r"|[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}"  # December 13, 2026
)
_SUPPLIER_RE = re.compile(r"\b(?:from|supplier|vendor|seller|issued\s*by|sold\s*by)\s*[:\-]\s*", re.I)
_CUSTOMER_RE = re.compile(r"\b(?:bill(?:ed)?\s*to|customer|client|sold\s*to|buyer)\s*[:\-]?\s*", re.I)

# Any label that may follow a value on the same visual line (two-column layouts).
_NEXT_LABEL_RE = re.compile(
    r"\s+(?:invoice|inv\s*(?:no|#)|date|due\s*date|bill(?:ed)?\s*to|ship\s*to|"
    r"customer|client|from|supplier|vendor|seller|sold\s*to|buyer|po\s*(?:no|number)|terms)\b",
    re.I,
)

_SUBTOTAL_RE = re.compile(r"^\s*(?:sub\s*-?\s*total|net\s*(?:amount|total))\b", re.I)
_TAX_RE = re.compile(r"^\s*(?:tax|vat|gst|sales\s*tax)\b(?!\s*invoice)", re.I)
_TOTAL_RE = re.compile(
    r"^\s*(?:grand\s*total|total\s*(?:amount\s*)?due|amount\s*due|balance\s*due|invoice\s*total|total)\b", re.I
)
_SUMMARY_WORDS = re.compile(r"\b(?:sub\s*total|total|tax|vat|gst|amount\s*due|balance|discount|shipping)\b", re.I)
_LINE_ITEM_RE = re.compile(
    r"^(?:\d{1,3}[.)]?\s+)?(?P<desc>.*?[A-Za-z].*?)\s+(?P<qty>\d+(?:[.,]\d+)?)\s+"
    rf"(?P<unit>{AMOUNT_PATTERN})\s+(?P<amount>{AMOUNT_PATTERN})\s*$"
)
_HEADER_SKIP_RE = re.compile(r"^(?:tax\s+)?invoice$|^page\s+\d|^\W*$", re.I)


def extract_invoice_number(text: str) -> str | None:
    match = INVOICE_NUMBER_RE.search(text) or _BARE_INVOICE_NUMBER_RE.search(text)
    return match.group(1).rstrip(".-/") if match else None


class RuleBasedExtractor:
    method = "rules"

    def extract(self, text: str) -> InvoiceData:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        data = InvoiceData(method=self.method)

        data.set("invoice_number", extract_invoice_number(text), LABELED)
        self._extract_date(lines, data)
        self._extract_parties(lines, data)
        self._extract_amounts(lines, data)
        data.set("currency", detect_currency(text), LABELED)
        data.line_items = self._extract_line_items(lines)
        if data.line_items:
            data.field_confidence["line_items"] = LABELED
        return data

    # --- fields -----------------------------------------------------------------

    def _extract_date(self, lines: list[str], data: InvoiceData) -> None:
        for pattern in (_INVOICE_DATE_RE, _GENERIC_DATE_RE):
            for i, line in enumerate(lines):
                if pattern is _GENERIC_DATE_RE and re.search(r"\bdue\b", line, re.I):
                    continue
                match = pattern.search(line)
                if not match:
                    continue
                candidates = line[match.end() :] + " " + (lines[i + 1] if i + 1 < len(lines) else "")
                value = _DATE_VALUE_RE.search(candidates)
                if value:
                    parsed, ambiguous = parse_date(value.group())
                    if parsed:
                        data.set("invoice_date", parsed, AMBIGUOUS if ambiguous else LABELED)
                        if ambiguous:
                            data.notes.append(f"Date '{value.group()}' is ambiguous (day/month order)")
                        return

    def _extract_parties(self, lines: list[str], data: InvoiceData) -> None:
        supplier = _labeled_value(lines, _SUPPLIER_RE)
        if supplier:
            data.set("supplier_name", supplier, LABELED)
        else:
            # Most invoices print the issuer's name as the first line of the header.
            for line in lines[:5]:
                if not _HEADER_SKIP_RE.search(line) and not re.search(r"\d{3,}|:", line):
                    data.set("supplier_name", clean_name(line), HEURISTIC)
                    data.notes.append("Supplier taken from document header (no explicit label)")
                    break
        data.set("customer_name", _labeled_value(lines, _CUSTOMER_RE), LABELED)

    def _extract_amounts(self, lines: list[str], data: InvoiceData) -> None:
        for field, pattern in (("subtotal", _SUBTOTAL_RE), ("tax", _TAX_RE), ("total", _TOTAL_RE)):
            # Summary lines sit at the bottom, so the last match is the most reliable.
            for line in reversed(lines):
                if field == "total" and _SUBTOTAL_RE.search(line):
                    continue
                if pattern.search(line):
                    amounts = find_amounts(pattern.sub("", line, count=1))
                    if amounts:
                        data.set(field, amounts[-1], LABELED)
                        break

    def _extract_line_items(self, lines: list[str]) -> list[LineItem]:
        items = []
        for line in lines:
            match = _LINE_ITEM_RE.match(line)
            if not match or _SUMMARY_WORDS.search(match.group("desc")):
                continue
            items.append(
                LineItem(
                    description=clean_name(match.group("desc")),
                    quantity=parse_amount(match.group("qty")),
                    unit_price=parse_amount(match.group("unit")),
                    amount=parse_amount(match.group("amount")),
                )
            )
        return items


def _labeled_value(lines: list[str], label: re.Pattern) -> str | None:
    """Value after a label on the same line, else the next line; cut at the next label."""
    for i, line in enumerate(lines):
        match = label.search(line)
        if not match:
            continue
        value = line[match.end() :]
        if not value.strip() and i + 1 < len(lines):
            value = lines[i + 1]
        cut = _NEXT_LABEL_RE.search(" " + value)
        if cut:
            value = (" " + value)[: cut.start()]
        value = clean_name(value)
        if value:
            return value
    return None
