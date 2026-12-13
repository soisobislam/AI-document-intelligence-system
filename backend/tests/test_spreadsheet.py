"""Spreadsheet parsing (XLSX/XLS/CSV) and deterministic spreadsheet extraction."""

from datetime import date
from decimal import Decimal

from app.extraction.spreadsheet import extract_from_sheet
from app.processing.content import SheetTable
from app.processing.parser import parse_document
from samplegen import render


def test_xlsx_reads_every_sheet(sample):
    path, _ = sample("register_q1.xlsx")
    parsed = parse_document(path, path.name)
    assert [t.name for t in parsed.tables] == ["Register", "Notes"]
    assert parsed.mode == "spreadsheet"
    assert "Exported from ERP" in parsed.text


def test_register_rows_become_invoices(sample):
    path, entry = sample("register_q1.xlsx")
    parsed = parse_document(path, path.name)
    invoices = extract_from_sheet(parsed.tables[0])
    assert len(invoices) == len(entry["invoices"]) == 8
    for got, truth in zip(invoices, entry["invoices"]):
        assert got.invoice_number == truth["invoice_number"]
        assert got.invoice_date == date.fromisoformat(truth["invoice_date"])
        assert got.total == Decimal(truth["total"])
        assert got.method == "spreadsheet"
    assert invoices[0].source_ref == "sheet Register rows 2-2"


def test_legacy_xls(sample):
    path, entry = sample("register_legacy.xls")
    parsed = parse_document(path, path.name)
    invoices = extract_from_sheet(parsed.tables[0])
    assert [i.invoice_number for i in invoices] == [t["invoice_number"] for t in entry["invoices"]]


def test_single_invoice_sheet_with_line_items(sample):
    path, entry = sample("invoice_sheet_00.xlsx")
    truth = entry["invoices"][0]
    [invoice] = extract_from_sheet(parse_document(path, path.name).tables[0])
    assert invoice.supplier_name == truth["supplier_name"]
    assert invoice.subtotal == Decimal(truth["subtotal"])
    assert invoice.total == Decimal(truth["total"])
    assert [str(i.amount) for i in invoice.line_items] == [i["amount"] for i in truth["line_items"]]


def test_ragged_csv(sample):
    path, entry = sample("invoice_00.csv")
    parsed = parse_document(path, path.name)
    [invoice] = extract_from_sheet(parsed.tables[0])
    assert invoice.invoice_number == entry["invoices"][0]["invoice_number"]
    assert len(invoice.line_items) == len(entry["invoices"][0]["line_items"])


def test_semicolon_csv_with_european_numbers(tmp_path):
    path = tmp_path / "register.csv"
    path.write_text(
        "Invoice No;Date;Vendor;Total\nA-1;2026-03-01;Acme GmbH;1.234,50\nA-2;2026-03-02;Acme GmbH;99,00\n",
        encoding="utf-8",
    )
    invoices = extract_from_sheet(parse_document(path, path.name).tables[0])
    assert [(i.invoice_number, i.total) for i in invoices] == [("A-1", Decimal("1234.50")), ("A-2", Decimal("99.00"))]
    assert invoices[0].supplier_name == "Acme GmbH"


def test_cp1252_csv_is_decoded(tmp_path):
    path = tmp_path / "latin.csv"
    path.write_bytes("Invoice No,Supplier,Total\nX-9,Café Société,10.00\n".encode("cp1252"))
    [invoice] = extract_from_sheet(parse_document(path, path.name).tables[0])
    assert invoice.supplier_name == "Café Société"


def test_register_groups_line_items_by_invoice_number():
    sheet = SheetTable(
        "Items",
        [
            ["Invoice No", "Supplier", "Description", "Qty", "Unit Price", "Amount", "Total"],
            ["A-1", "Acme", "Bolts", "2", "5.00", "10.00", "30.00"],
            ["A-1", "Acme", "Nuts", "4", "5.00", "20.00", "30.00"],
            ["B-2", "Acme", "Washers", "1", "7.00", "7.00", "7.00"],
        ],
    )
    invoices = extract_from_sheet(sheet)
    assert [len(i.line_items) for i in invoices] == [2, 1]
    assert invoices[0].total == Decimal("30.00")


def test_unrecognised_sheet_returns_none():
    assert extract_from_sheet(SheetTable("Notes", [["hello"], ["world"]])) is None


def test_empty_workbook_is_corrupted(tmp_path):
    import pytest

    from app.processing.errors import CorruptedFileError

    path = tmp_path / "empty.xlsx"
    render.write_xlsx({"Sheet1": []}, path)
    with pytest.raises(CorruptedFileError, match="no data"):
        parse_document(path, path.name)
