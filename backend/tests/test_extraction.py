"""AI extraction: rule-based extractor, mocked Gemini/Ollama clients, grounding and fallbacks."""

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from app.config import Settings
from app.extraction.llm import GeminiClient, LLMError, OllamaClient, build_llm_client
from app.extraction.rules import RuleBasedExtractor
from app.extraction.service import InvoiceExtractor
from app.processing.parser import parse_document

INVOICE_TEXT = """Northwind Traders Ltd
45 Industrial Avenue
TAX INVOICE
Invoice #: INV-2026-0042
Date: 14 Mar 2026
Due Date: 13 Apr 2026
Bill To:
Contoso Pharmaceuticals
Description Qty Unit Price Amount
Toner Cartridge 2 45.00 90.00
Consulting Hours 3 150.00 450.00
Subtotal: $540.00
Tax (10%): $54.00
Total: $594.00
"""


def gemini_response(payload: dict) -> dict:
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}


GOOD_LLM_PAYLOAD = {
    "invoice_number": "INV-2026-0042",
    "invoice_date": "2026-03-14",
    "supplier_name": "Northwind Traders Ltd",
    "customer_name": "Contoso Pharmaceuticals",
    "subtotal": 540,
    "tax": 54,
    "total": 594,
    "currency": "USD",
    "line_items": [
        {"description": "Toner Cartridge", "quantity": 2, "unit_price": 45, "amount": 90},
        {"description": "Consulting Hours", "quantity": 3, "unit_price": 150, "amount": 450},
    ],
    "uncertain_fields": [],
}


def make_settings(**overrides) -> Settings:
    base = {"llm_provider": "gemini", "gemini_api_key": "test-key", "llm_max_retries": 3}
    return Settings(**{**base, **overrides})


def gemini_with(handler, **overrides) -> GeminiClient:
    settings = make_settings(**overrides)
    return GeminiClient(settings, client=httpx.Client(transport=httpx.MockTransport(handler)))


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr("app.extraction.llm.time.sleep", lambda _: None)


# --- rule-based ------------------------------------------------------------------------------


def test_rules_extract_all_fields():
    data = RuleBasedExtractor().extract(INVOICE_TEXT)
    assert data.invoice_number == "INV-2026-0042"
    assert data.invoice_date == date(2026, 3, 14)  # the due date is ignored
    assert data.supplier_name == "Northwind Traders Ltd"
    assert data.customer_name == "Contoso Pharmaceuticals"
    assert (data.subtotal, data.tax, data.total) == (Decimal("540.00"), Decimal("54.00"), Decimal("594.00"))
    assert data.currency == "USD"
    assert [i.amount for i in data.line_items] == [Decimal("90.00"), Decimal("450.00")]
    assert data.field_confidence["supplier_name"] < data.field_confidence["invoice_number"]  # heuristic header


def test_rules_never_invent_missing_values():
    data = RuleBasedExtractor().extract("Invoice No: A-77\nTotal: 10.00")
    assert data.invoice_number == "A-77"
    assert data.total == Decimal("10.00")
    for field in ("invoice_date", "customer_name", "subtotal", "tax", "currency"):
        assert getattr(data, field) is None
        assert field not in data.field_confidence


def test_rules_flag_ambiguous_dates():
    data = RuleBasedExtractor().extract("Invoice No: A-1\nInvoice Date: 03/04/2026\nTotal: 5.00")
    assert data.field_confidence["invoice_date"] < 0.6
    assert any("ambiguous" in n for n in data.notes)


def test_rules_on_every_digital_sample(dataset):
    directory, manifest = dataset
    extractor = InvoiceExtractor(make_settings(llm_provider="none"))
    for entry in manifest["files"]:
        if not entry["file"].startswith("digital_"):
            continue
        [got] = extractor.extract_document(parse_document(directory / entry["file"], entry["file"]))
        truth = entry["invoices"][0]
        assert got.invoice_number == truth["invoice_number"], entry["file"]
        assert str(got.total) == truth["total"], entry["file"]


# --- LLM clients (mocked HTTP) ---------------------------------------------------------------


def test_gemini_request_and_response_parsing():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-goog-api-key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=gemini_response(GOOD_LLM_PAYLOAD))

    result = gemini_with(handler).extract_json("prompt")
    assert result["invoice_number"] == "INV-2026-0042"
    assert seen["url"].endswith("gemini-2.5-flash:generateContent")
    assert seen["key"] == "test-key"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen["body"]["generationConfig"]["temperature"] == 0


def test_gemini_retries_on_rate_limit():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, json={"error": "quota"})
        return httpx.Response(200, json=gemini_response(GOOD_LLM_PAYLOAD))

    assert gemini_with(handler).extract_json("p")["total"] == 594
    assert len(calls) == 3


def test_gemini_gives_up_after_max_retries():
    client = gemini_with(lambda r: httpx.Response(503, text="overloaded"), llm_max_retries=2)
    with pytest.raises(LLMError, match="after 2 attempts"):
        client.extract_json("p")


def test_gemini_does_not_retry_client_errors():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, text="API key not valid")

    with pytest.raises(LLMError, match="400"):
        gemini_with(handler).extract_json("p")
    assert len(calls) == 1


def test_invalid_json_from_llm_raises():
    handler = lambda r: httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "not json"}]}}]})  # noqa: E731
    with pytest.raises(LLMError, match="invalid JSON"):
        gemini_with(handler).extract_json("p")


def test_ollama_client():
    def handler(request):
        body = json.loads(request.content)
        assert body["format"]["properties"]["total"]["type"] == ["number", "null"]
        return httpx.Response(200, json={"message": {"content": json.dumps(GOOD_LLM_PAYLOAD)}})

    settings = make_settings(llm_provider="ollama")
    client = OllamaClient(settings, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert client.extract_json("p")["supplier_name"] == "Northwind Traders Ltd"


def test_build_llm_client_without_key_falls_back_to_rules():
    assert build_llm_client(make_settings(gemini_api_key="")) is None
    assert build_llm_client(make_settings(llm_provider="none")) is None
    assert isinstance(build_llm_client(make_settings()), GeminiClient)


# --- extraction service ----------------------------------------------------------------------


class FakeLLM:
    name = "gemini"

    def __init__(self, payload=None, error=None):
        self.payload, self.error = payload, error

    def extract_json(self, prompt):
        if self.error:
            raise self.error
        return self.payload


def test_llm_result_is_used_when_valid():
    data = InvoiceExtractor(make_settings(), FakeLLM(GOOD_LLM_PAYLOAD)).extract_text(INVOICE_TEXT)
    assert data.method == "gemini"
    assert data.total == Decimal("594.00")
    assert data.field_confidence["supplier_name"] == 0.9
    assert len(data.line_items) == 2


def test_hallucinated_values_are_discarded():
    payload = {
        **GOOD_LLM_PAYLOAD,
        "customer_name": "Totally Made Up Inc",
        "total": 999.99,
        "invoice_number": "INV-9999",
        "currency": "EUR",
    }
    data = InvoiceExtractor(make_settings(), FakeLLM(payload)).extract_text(INVOICE_TEXT)
    # Grounding drops the invented values; the rule-based extractor then fills the real ones.
    assert data.customer_name == "Contoso Pharmaceuticals"
    assert data.total == Decimal("594.00")
    assert data.invoice_number == "INV-2026-0042"
    assert data.currency == "USD"
    assert any("Discarded customer_name" in n for n in data.notes)
    assert any("filled by rule-based extractor" in n for n in data.notes)


def test_values_absent_from_document_stay_null():
    text = "Invoice No: Q-1\nTotal: 50.00"
    payload = {
        "invoice_number": "Q-1",
        "invoice_date": "2026-01-01",
        "supplier_name": "Guess Corp",
        "total": 50,
        "currency": "USD",
        "line_items": [],
        "uncertain_fields": [],
    }
    data = InvoiceExtractor(make_settings(), FakeLLM(payload)).extract_text(text)
    assert data.supplier_name is None
    assert data.currency is None  # no symbol or code printed
    assert data.invoice_date is None
    assert data.total == Decimal("50.00")


def test_uncertain_fields_get_low_confidence():
    payload = {**GOOD_LLM_PAYLOAD, "uncertain_fields": ["invoice_date"]}
    data = InvoiceExtractor(make_settings(), FakeLLM(payload)).extract_text(INVOICE_TEXT)
    assert data.field_confidence["invoice_date"] == 0.5


def test_llm_failure_falls_back_to_rules():
    data = InvoiceExtractor(make_settings(), FakeLLM(error=LLMError("quota exceeded"))).extract_text(INVOICE_TEXT)
    assert data.method == "rules"
    assert data.invoice_number == "INV-2026-0042"
    assert any("quota exceeded" in n for n in data.notes)


def test_malformed_llm_values_are_ignored():
    payload = {
        **GOOD_LLM_PAYLOAD,
        "total": "lots",
        "invoice_date": "someday",
        "currency": "dollars",
        "line_items": ["junk", {"description": None, "amount": None}],
    }
    data = InvoiceExtractor(make_settings(), FakeLLM(payload)).extract_text(INVOICE_TEXT)
    assert data.total == Decimal("594.00")  # filled from the document by the rules
    assert data.invoice_date == date(2026, 3, 14)
    assert data.currency == "USD"


def test_low_ocr_confidence_reduces_field_confidence():
    data = InvoiceExtractor(make_settings(llm_provider="none")).extract_text(INVOICE_TEXT, ocr_confidence=50)
    assert data.field_confidence["invoice_number"] == pytest.approx(0.45)
    assert any("low OCR quality" in n for n in data.notes)
