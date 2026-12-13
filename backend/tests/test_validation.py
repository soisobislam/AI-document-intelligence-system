"""Validation rules."""

from datetime import date, timedelta
from decimal import Decimal

from app.extraction.schema import InvoiceData, LineItem
from app.validation.rules import requires_review, validate_invoice


def valid_invoice(**overrides) -> InvoiceData:
    data = InvoiceData(
        invoice_number="INV-1",
        invoice_date=date(2026, 3, 1),
        supplier_name="Acme",
        customer_name="Contoso",
        subtotal=Decimal("100.00"),
        tax=Decimal("10.00"),
        total=Decimal("110.00"),
        currency="USD",
        line_items=[
            LineItem(description="Widget", quantity=Decimal("4"), unit_price=Decimal("25.00"), amount=Decimal("100.00"))
        ],
        field_confidence={f: 0.9 for f in ("invoice_number", "invoice_date", "supplier_name", "total")},
    )
    return data.model_copy(update=overrides)


def codes(data: InvoiceData) -> set[str]:
    return {i.code for i in validate_invoice(data)}


def test_valid_invoice_has_no_issues():
    issues = validate_invoice(valid_invoice())
    assert issues == []
    assert not requires_review(issues)


def test_missing_required_field_is_an_error():
    issues = validate_invoice(valid_invoice(total=None))
    missing = [i for i in issues if i.code == "MISSING_FIELD"]
    assert [(i.field, i.severity) for i in missing] == [("total", "error")]
    assert requires_review(issues)


def test_missing_optional_field_is_a_warning():
    issues = validate_invoice(valid_invoice(customer_name=None))
    assert [(i.code, i.severity) for i in issues] == [("MISSING_FIELD", "warning")]
    assert not requires_review(issues)


def test_total_mismatch():
    issues = validate_invoice(valid_invoice(total=Decimal("120.00")))
    assert {i.code for i in issues} == {"TOTAL_MISMATCH"}
    assert issues[0].details == {"expected": "110.00", "actual": "120.00"}


def test_rounding_within_tolerance_is_accepted():
    assert "TOTAL_MISMATCH" not in codes(valid_invoice(total=Decimal("110.01")))


def test_line_items_must_add_up_to_subtotal():
    assert "LINE_ITEMS_MISMATCH" in codes(valid_invoice(subtotal=Decimal("90.00"), total=Decimal("100.00")))


def test_line_items_checked_against_total_when_no_subtotal():
    assert "LINE_ITEMS_MISMATCH" in codes(valid_invoice(subtotal=None, total=Decimal("200.00")))
    assert "LINE_ITEMS_MISMATCH" not in codes(valid_invoice(subtotal=None))


def test_line_item_arithmetic():
    bad = LineItem(description="Widget", quantity=Decimal("4"), unit_price=Decimal("20.00"), amount=Decimal("100.00"))
    assert "LINE_ITEM_MATH" in codes(valid_invoice(line_items=[bad]))


def test_negative_amounts():
    assert "NEGATIVE_AMOUNT" in codes(valid_invoice(tax=Decimal("-10.00"), total=Decimal("90.00")))


def test_unusual_tax_rate_warning():
    assert "UNUSUAL_TAX_RATE" in codes(valid_invoice(tax=Decimal("60.00"), total=Decimal("160.00")))


def test_future_date_warning():
    assert "FUTURE_DATE" in codes(valid_invoice(invoice_date=date.today() + timedelta(days=30)))


def test_low_confidence_requires_review():
    issues = validate_invoice(valid_invoice(field_confidence={"supplier_name": 0.4}))
    assert [i.code for i in issues] == ["LOW_CONFIDENCE"]
    assert requires_review(issues)


def test_missing_line_items_warning():
    assert "MISSING_LINE_ITEMS" in codes(valid_invoice(line_items=[]))
