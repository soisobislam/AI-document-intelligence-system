"""Orchestrates extraction: LLM first (if configured), grounded, with rule-based backup."""

import logging
from datetime import date
from decimal import Decimal

from pydantic import ValidationError

from app.config import Settings
from app.extraction.grounding import ground
from app.extraction.llm import LLMClient, LLMError
from app.extraction.normalize import clean_name, parse_amount, parse_date
from app.extraction.prompts import build_user_prompt
from app.extraction.rules import RuleBasedExtractor
from app.extraction.schema import SCALAR_FIELDS, InvoiceData, LineItem
from app.extraction.segment import segment_pages
from app.extraction.spreadsheet import extract_from_sheet
from app.processing.content import ParsedDocument

log = logging.getLogger(__name__)

LLM_CONFIDENCE, LLM_UNCERTAIN = 0.9, 0.5
GAP_FILL_FACTOR = 0.9  # rule-based values used to fill LLM gaps are slightly less trusted
OCR_PENALTY_BELOW = 85.0


class InvoiceExtractor:
    def __init__(self, settings: Settings, llm: LLMClient | None = None):
        self.settings = settings
        self.llm = llm
        self.rules = RuleBasedExtractor()

    def extract_document(self, parsed: ParsedDocument) -> list[InvoiceData]:
        """Return one InvoiceData per invoice found in the document."""
        if parsed.tables:
            invoices: list[InvoiceData] = []
            for sheet in parsed.tables:
                found = extract_from_sheet(sheet)
                if found is None:  # unrecognised layout: treat the sheet as free text
                    data = self.extract_text(sheet.to_text())
                    data.source_ref = f"sheet {sheet.name}"
                    # Only keep it if it looks like an invoice, not a notes/cover sheet.
                    found = [data] if data.invoice_number or data.total is not None else []
                invoices.extend(found)
            return invoices

        invoices = []
        for segment in segment_pages(parsed.pages):
            data = self.extract_text(segment.text, segment.ocr_confidence)
            data.source_ref = segment.source_ref
            invoices.append(data)
        return invoices

    def extract_text(self, text: str, ocr_confidence: float | None = None) -> InvoiceData:
        rules_result = self.rules.extract(text)
        result = rules_result
        if self.llm is not None and text.strip():
            try:
                result = self._extract_with_llm(text)
                _fill_gaps(result, rules_result)
            except LLMError as exc:
                log.warning("LLM extraction failed, using rule-based result: %s", exc)
                rules_result.notes.append(f"LLM unavailable ({exc}); rule-based extraction used")
                result = rules_result

        if ocr_confidence is not None and ocr_confidence < OCR_PENALTY_BELOW:
            factor = max(ocr_confidence, 30.0) / 100
            result.field_confidence = {k: round(v * factor, 2) for k, v in result.field_confidence.items()}
            result.notes.append(f"Confidence reduced: low OCR quality ({ocr_confidence:.0f}/100)")
        return result

    def _extract_with_llm(self, text: str) -> InvoiceData:
        raw = self.llm.extract_json(build_user_prompt(text, self.settings.llm_max_input_chars))
        data = _from_llm_payload(raw, method=self.llm.name)
        return ground(data, text)


def _from_llm_payload(raw: dict, method: str) -> InvoiceData:
    """Validate and normalise the LLM's JSON into InvoiceData (bad values -> None)."""
    uncertain = {str(f) for f in raw.get("uncertain_fields") or []}
    data = InvoiceData(method=method)

    def conf(field: str) -> float:
        return LLM_UNCERTAIN if field in uncertain else LLM_CONFIDENCE

    data.set("invoice_number", clean_name(_as_str(raw.get("invoice_number"))), conf("invoice_number"))
    data.set("supplier_name", clean_name(_as_str(raw.get("supplier_name"))), conf("supplier_name"))
    data.set("customer_name", clean_name(_as_str(raw.get("customer_name"))), conf("customer_name"))
    for field in ("subtotal", "tax", "total"):
        data.set(field, parse_amount(raw.get(field)), conf(field))

    parsed_date, _ = parse_date(_as_str(raw.get("invoice_date")), day_first=False)
    data.set("invoice_date", parsed_date, conf("invoice_date"))

    currency = (_as_str(raw.get("currency")) or "").upper()
    if len(currency) == 3 and currency.isalpha():
        data.set("currency", currency, conf("currency"))

    for item in raw.get("line_items") or []:
        if not isinstance(item, dict):
            continue
        try:
            line = LineItem(
                description=clean_name(_as_str(item.get("description"))),
                quantity=parse_amount(item.get("quantity")),
                unit_price=parse_amount(item.get("unit_price")),
                amount=parse_amount(item.get("amount")),
            )
        except ValidationError:
            continue
        if line.description or line.amount is not None:
            data.line_items.append(line)
    if data.line_items:
        data.field_confidence["line_items"] = conf("line_items")
    if uncertain:
        data.notes.append(f"LLM marked as uncertain: {', '.join(sorted(uncertain))}")
    return data


def _fill_gaps(primary: InvoiceData, backup: InvoiceData) -> None:
    for field in SCALAR_FIELDS:
        value: str | Decimal | date | None = getattr(backup, field)
        if getattr(primary, field) is None and value is not None:
            primary.set(field, value, backup.field_confidence.get(field, 0.5) * GAP_FILL_FACTOR)
            primary.notes.append(f"{field} filled by rule-based extractor")
    if not primary.line_items and backup.line_items:
        primary.line_items = backup.line_items
        primary.field_confidence["line_items"] = backup.field_confidence.get("line_items", 0.5) * GAP_FILL_FACTOR


def _as_str(value) -> str | None:
    if value is None:
        return None
    return str(value).strip() or None
