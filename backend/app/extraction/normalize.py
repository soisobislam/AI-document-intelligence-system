"""Parsing helpers that turn messy text (incl. OCR output) into typed values."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from dateutil import parser as date_parser

CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "৳": "BDT", "¥": "JPY"}
CURRENCY_CODES = {
    "USD",
    "EUR",
    "GBP",
    "INR",
    "BDT",
    "JPY",
    "CNY",
    "AUD",
    "CAD",
    "CHF",
    "SGD",
    "AED",
    "SAR",
    "PKR",
    "MYR",
    "NZD",
    "SEK",
    "NOK",
    "DKK",
    "HKD",
}
_CURRENCY_CODE_RE = re.compile(r"\b(" + "|".join(sorted(CURRENCY_CODES)) + r")\b")
_TK_RE = re.compile(r"\b(?:Tk|Taka)\b", re.IGNORECASE)

_CENT = Decimal("0.01")
_OCR_DIGIT_FIXES = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5"})

# A monetary amount: optional sign/parentheses/currency, digits with separators, 1-2 decimals.
AMOUNT_PATTERN = r"\(?-?\s?(?:[$€£₹৳]\s?)?\d{1,3}(?:[,.]\d{3})*(?:[.,]\d{1,2})?\)?|\(?-?\d+(?:[.,]\d{1,2})?\)?"
AMOUNT_RE = re.compile(AMOUNT_PATTERN)


def parse_amount(value) -> Decimal | None:
    """'1,234.50', '1.234,50', '$ 99', '(12.00)', 42 -> Decimal with 2 decimals."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            return Decimal(str(value)).quantize(_CENT)
        except InvalidOperation:
            return None

    text = str(value).strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")") or text.startswith("-")
    text = re.sub(r"[^\d.,OolIS]", "", text)
    if not any(ch.isdigit() for ch in text):
        return None
    text = text.translate(_OCR_DIGIT_FIXES)

    # Work out which separator is the decimal point.
    last_dot, last_comma = text.rfind("."), text.rfind(",")
    if last_dot >= 0 and last_comma >= 0:
        decimal_sep = "." if last_dot > last_comma else ","
    elif last_comma >= 0:
        decimal_sep = "," if len(text) - last_comma - 1 in (1, 2) else None
    elif last_dot >= 0:
        decimal_sep = "." if len(text) - last_dot - 1 in (1, 2) else None
    else:
        decimal_sep = None

    if decimal_sep:
        whole, _, frac = text.rpartition(decimal_sep)
        whole = re.sub(r"[.,]", "", whole)
        text = f"{whole}.{frac}"
    else:
        text = re.sub(r"[.,]", "", text)

    try:
        amount = Decimal(text).quantize(_CENT)
    except InvalidOperation:
        return None
    return -amount if negative else amount


def find_amounts(text: str) -> list[Decimal]:
    amounts = []
    for match in AMOUNT_RE.finditer(text):
        amount = parse_amount(match.group())
        if amount is not None:
            amounts.append(amount)
    return amounts


_ISO_DATE_RE = re.compile(r"^\s*(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ].*)?$")
_NUMERIC_DATE_RE = re.compile(r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\s*$")


def parse_date(value, day_first: bool = True) -> tuple[date | None, bool]:
    """Return (date, ambiguous). '03/04/2026' is ambiguous (3 April or March 4)."""
    if value is None:
        return None, False
    if isinstance(value, date):
        return value, False
    text = str(value).strip().rstrip(".,")
    if not text or not re.search(r"\d", text):
        return None, False

    iso = _ISO_DATE_RE.match(text)
    if iso:
        try:
            parsed_iso = date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None, False
        return (parsed_iso, False) if 1990 <= parsed_iso.year <= 2100 else (None, False)

    ambiguous = False
    match = _NUMERIC_DATE_RE.match(text)
    if match:
        a, b = int(match.group(1)), int(match.group(2))
        ambiguous = a <= 12 and b <= 12 and a != b

    try:
        parsed = date_parser.parse(text, dayfirst=day_first)
    except (ValueError, OverflowError):
        return None, False
    if not 1990 <= parsed.year <= 2100:
        return None, False
    return parsed.date(), ambiguous


def detect_currency(text: str) -> str | None:
    """Explicit ISO code wins, then a currency symbol. Returns None if neither is present."""
    if not text:
        return None
    match = _CURRENCY_CODE_RE.search(text.upper())
    if match:
        return match.group(1)
    for symbol, code in CURRENCY_SYMBOLS.items():
        if symbol in text:
            return code
    if _TK_RE.search(text):
        return "BDT"
    return None


def normalize_invoice_number(value: str | None) -> str | None:
    """Canonical form used to match the same invoice across documents."""
    if not value:
        return None
    norm = re.sub(r"[^A-Z0-9]", "", value.upper())
    return norm or None


def clean_name(value: str | None) -> str | None:
    if not value:
        return None
    value = re.sub(r"\s{2,}", " ", value).strip(" :,-|\t")
    return value or None
