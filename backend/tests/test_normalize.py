from datetime import date
from decimal import Decimal

import pytest

from app.extraction.normalize import detect_currency, normalize_invoice_number, parse_amount, parse_date


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("1,234.56", "1234.56"),
        ("1.234,56", "1234.56"),
        ("$ 99", "99.00"),
        ("€1,000", "1000.00"),
        ("(12.50)", "-12.50"),
        ("-7.5", "-7.50"),
        ("1O0.00", "100.00"),  # OCR letter O inside a number
        (42, "42.00"),
        (19.999, "20.00"),
        ("12,5", "12.50"),
    ],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "n/a", "abc", True])
def test_parse_amount_rejects_non_numbers(raw):
    assert parse_amount(raw) is None


@pytest.mark.parametrize(
    "raw, expected, ambiguous",
    [
        ("2026-04-12", date(2026, 4, 12), False),
        ("12 Apr 2026", date(2026, 4, 12), False),
        ("April 12, 2026", date(2026, 4, 12), False),
        ("12.04.2026", date(2026, 4, 12), True),
        ("25/12/2026", date(2026, 12, 25), False),
        ("2026-04-12T10:00:00", date(2026, 4, 12), False),
    ],
)
def test_parse_date(raw, expected, ambiguous):
    assert parse_date(raw) == (expected, ambiguous)


@pytest.mark.parametrize("raw", ["", "no date here", "1850-01-01", "2026-13-45"])
def test_parse_date_invalid(raw):
    assert parse_date(raw)[0] is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Total: $10", "USD"),
        ("Amount 10 EUR", "EUR"),
        ("£5", "GBP"),
        ("Tk 500", "BDT"),
        ("Total 10", None),
    ],
)
def test_detect_currency(text, expected):
    assert detect_currency(text) == expected


def test_normalize_invoice_number():
    assert normalize_invoice_number("inv-2026/001") == normalize_invoice_number("INV 2026 001") == "INV2026001"
    assert normalize_invoice_number("--") is None
