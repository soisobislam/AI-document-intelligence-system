"""Prompt and output schema for LLM-based invoice extraction."""

SYSTEM_PROMPT = """You are an invoice data extraction engine.
Extract fields ONLY from the document text you are given.

Rules:
- Never guess or compute a value that is not printed in the document. If a field is
  absent, unreadable or you are unsure, return null and list the field in "uncertain_fields".
- Do not calculate a subtotal, tax or total yourself; copy the printed figure.
- invoice_date: convert the printed invoice/issue date to YYYY-MM-DD. If day/month order is
  ambiguous, still convert it but add "invoice_date" to "uncertain_fields". Ignore due dates.
- supplier_name is the company that issued the invoice; customer_name is the billed party.
- Amounts are plain numbers without currency symbols or thousands separators.
- currency: ISO 4217 code only if a symbol or code appears in the document, else null.
- line_items: one entry per printed item row; use null for any column that is not printed.
- The text may contain OCR errors; fix obvious character confusions (O/0, l/1) only when certain."""

USER_PROMPT_TEMPLATE = """Extract the invoice fields from this document text.

<document>
{text}
</document>"""

_NULLABLE_STRING = {"type": "string", "nullable": True}
_NULLABLE_NUMBER = {"type": "number", "nullable": True}

# OpenAPI-style schema (the subset accepted by Gemini's responseSchema).
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "invoice_number": _NULLABLE_STRING,
        "invoice_date": _NULLABLE_STRING,
        "supplier_name": _NULLABLE_STRING,
        "customer_name": _NULLABLE_STRING,
        "subtotal": _NULLABLE_NUMBER,
        "tax": _NULLABLE_NUMBER,
        "total": _NULLABLE_NUMBER,
        "currency": _NULLABLE_STRING,
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": _NULLABLE_STRING,
                    "quantity": _NULLABLE_NUMBER,
                    "unit_price": _NULLABLE_NUMBER,
                    "amount": _NULLABLE_NUMBER,
                },
            },
        },
        "uncertain_fields": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["invoice_number", "invoice_date", "supplier_name", "total", "line_items", "uncertain_fields"],
}


def to_json_schema(schema: dict) -> dict:
    """Convert the OpenAPI 'nullable' style to standard JSON Schema (used by Ollama)."""
    out = {k: v for k, v in schema.items() if k != "nullable"}
    if schema.get("nullable"):
        out["type"] = [schema["type"], "null"]
    if "properties" in schema:
        out["properties"] = {k: to_json_schema(v) for k, v in schema["properties"].items()}
    if "items" in schema:
        out["items"] = to_json_schema(schema["items"])
    return out


def build_user_prompt(text: str, max_chars: int) -> str:
    if len(text) > max_chars:
        # Keep the head (parties, number, date) and the tail (totals) of long documents.
        half = max_chars // 2
        text = text[:half] + "\n...[content truncated]...\n" + text[-half:]
    return USER_PROMPT_TEMPLATE.format(text=text)
