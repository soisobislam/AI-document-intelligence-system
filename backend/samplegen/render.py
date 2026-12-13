"""Render InvoiceSpecs to PDF, scanned images, XLSX, XLS and CSV."""

import csv
import random
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from samplegen.invoices import InvoiceSpec, money

_FONT, _BOLD = "Helvetica", "Helvetica-Bold"
_DEJAVU = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
if _DEJAVU.exists():  # a Unicode font so €/£ render correctly
    pdfmetrics.registerFont(TTFont("DejaVu", str(_DEJAVU)))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(_DEJAVU.with_name("DejaVuSans-Bold.ttf"))))
    _FONT, _BOLD = "DejaVu", "DejaVu-Bold"


def _draw_invoice(c: canvas.Canvas, spec: InvoiceSpec) -> None:
    width, height = A4
    y = height - 60
    date_text = spec.invoice_date.strftime(spec.date_format)

    if spec.layout == "labeled":
        c.setFont(_BOLD, 20)
        c.drawString(50, y, "INVOICE")
        c.setFont(_FONT, 11)
        y -= 35
        c.drawString(50, y, f"From: {spec.supplier_name}")
        c.drawString(340, y, f"Invoice No: {spec.invoice_number}")
        y -= 18
        c.drawString(50, y, "12 Commerce Street, Dhaka 1212")
        c.drawString(340, y, f"Invoice Date: {date_text}")
        y -= 18
        due = spec.invoice_date.strftime("%Y-%m-%d")
        c.drawString(340, y, f"Due Date: {due}")
        y -= 30
        if spec.customer_name:
            c.drawString(50, y, f"Bill To: {spec.customer_name}")
        y -= 18
    elif spec.layout == "header":
        c.setFont(_BOLD, 18)
        c.drawString(50, y, spec.supplier_name)
        c.setFont(_FONT, 10)
        y -= 16
        c.drawString(50, y, "45 Industrial Avenue, Chattogram")
        y -= 30
        c.setFont(_BOLD, 14)
        c.drawString(50, y, "TAX INVOICE")
        c.setFont(_FONT, 11)
        y -= 22
        c.drawString(50, y, f"Invoice #: {spec.invoice_number}")
        y -= 18
        c.drawString(50, y, f"Date: {date_text}")
        y -= 28
        if spec.customer_name:
            c.drawString(50, y, "Bill To:")
            y -= 16
            c.drawString(50, y, spec.customer_name)
        y -= 18
    else:  # compact
        c.setFont(_BOLD, 16)
        c.drawString(50, y, f"Invoice {spec.invoice_number}")
        c.setFont(_FONT, 11)
        y -= 24
        c.drawString(50, y, f"Supplier: {spec.supplier_name}")
        y -= 18
        if spec.customer_name:
            c.drawString(50, y, f"Customer: {spec.customer_name}")
        y -= 18
        c.drawString(50, y, f"Issue Date: {date_text}")
        y -= 18

    y -= 20
    cols = (50, 320, 390, 480)
    c.setFont(_BOLD, 11)
    for x, label in zip(cols, ("Description", "Qty", "Unit Price", "Amount")):
        c.drawString(x, y, label)
    c.line(50, y - 5, width - 50, y - 5)
    c.setFont(_FONT, 11)
    for item in spec.items:
        y -= 20
        c.drawString(cols[0], y, item.description)
        c.drawString(cols[1], y, str(item.quantity))
        c.drawString(cols[2], y, f"{item.unit_price:,.2f}")
        c.drawString(cols[3], y, f"{item.amount:,.2f}")
    y -= 12
    c.line(50, y, width - 50, y)

    total = spec.printed.get("total", spec.total)
    rate = f"{spec.tax_rate * 100:g}%"
    for label, value in (("Subtotal:", spec.subtotal), (f"Tax ({rate}):", spec.tax), ("Total:", total)):
        y -= 20
        c.setFont(_BOLD if label == "Total:" else _FONT, 11)
        c.drawString(370, y, label)
        c.drawString(470, y, money(spec, value))
    y -= 40
    c.setFont(_FONT, 9)
    c.drawString(50, y, f"All amounts in {spec.currency}. Thank you for your business.")


def write_pdf(specs: list[InvoiceSpec], path: Path, pages_per_invoice: int = 1) -> None:
    """One invoice per page; optional continuation pages simulate multi-page invoices."""
    c = canvas.Canvas(str(path), pagesize=A4)
    for spec in specs:
        _draw_invoice(c, spec)
        c.showPage()
        for extra in range(1, pages_per_invoice):
            c.setFont(_FONT, 11)
            c.drawString(50, 780, f"Terms and conditions (page {extra + 1})")
            c.drawString(50, 760, "Payment is due within 30 days. Late payments incur a 2% monthly fee.")
            c.showPage()
    c.save()


def pdf_to_image(pdf_path: Path, dpi: int = 200, page: int = 0) -> np.ndarray:
    with pymupdf.open(pdf_path) as doc:
        pix = doc[page].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()


def degrade(image: np.ndarray, rng: random.Random, quality: str = "medium") -> np.ndarray:
    """Simulate a scan/photo: rotation, blur, noise, contrast loss."""
    angle, blur, noise = {"light": (0.8, 1, 6), "medium": (1.8, 3, 14), "heavy": (3.0, 3, 28)}[quality]
    h, w = image.shape
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-angle, angle), 1.0)
    out = cv2.warpAffine(image, matrix, (w, h), borderValue=255)
    if blur > 1:
        out = cv2.GaussianBlur(out, (blur, blur), 0)
    np_rng = np.random.default_rng(rng.randint(0, 2**31))
    out = out.astype(np.int16) + np_rng.normal(0, noise, out.shape).astype(np.int16)
    out = (out * 0.85 + 30).clip(0, 255).astype(np.uint8)  # washed-out contrast
    return out


def write_image(image: np.ndarray, path: Path) -> None:
    params = [cv2.IMWRITE_JPEG_QUALITY, 70] if path.suffix.lower() in (".jpg", ".jpeg") else []
    if not cv2.imwrite(str(path), image, params):
        raise OSError(f"Could not write {path}")


def write_scanned_pdf(images: list[np.ndarray], path: Path) -> None:
    """Image-only PDF (no text layer), like the output of an office scanner."""
    doc = pymupdf.open()
    for image in images:
        ok, png = cv2.imencode(".png", image)
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=png.tobytes())
    doc.save(path)
    doc.close()


# --- spreadsheets -------------------------------------------------------------------------

REGISTER_HEADER = ["Invoice No", "Invoice Date", "Supplier", "Customer", "Currency", "Subtotal", "Tax", "Total"]


def register_rows(specs: list[InvoiceSpec]) -> list[list]:
    return [
        [
            s.invoice_number,
            s.invoice_date.isoformat(),
            s.supplier_name,
            s.customer_name or "",
            s.currency,
            float(s.subtotal),
            float(s.tax),
            float(s.printed.get("total", s.total)),
        ]
        for s in specs
    ]


def single_invoice_rows(spec: InvoiceSpec) -> list[list]:
    rows = [
        ["Invoice Number", spec.invoice_number],
        ["Invoice Date", spec.invoice_date.isoformat()],
        ["Supplier", spec.supplier_name],
        ["Customer", spec.customer_name or ""],
        ["Currency", spec.currency],
        [],
        ["Description", "Qty", "Unit Price", "Amount"],
    ]
    rows += [[i.description, i.quantity, float(i.unit_price), float(i.amount)] for i in spec.items]
    rows += [
        [],
        ["", "", "Subtotal", float(spec.subtotal)],
        ["", "", "Tax", float(spec.tax)],
        ["", "", "Total", float(spec.printed.get("total", spec.total))],
    ]
    return rows


def write_xlsx(sheets: dict[str, list[list]], path: Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(path)


def write_xls(sheets: dict[str, list[list]], path: Path) -> None:
    import xlwt  # only needed to create legacy .xls samples

    wb = xlwt.Workbook()
    for name, rows in sheets.items():
        ws = wb.add_sheet(name)
        for r, row in enumerate(rows):
            for col, value in enumerate(row):
                ws.write(r, col, value)
    wb.save(str(path))


def write_csv(rows: list[list], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)


def corrupted_files(directory: Path, valid_pdf: Path) -> list[Path]:
    """Truncated PDF, garbage disguised as PNG, and a broken XLSX."""
    truncated = directory / "corrupted_truncated.pdf"
    data = valid_pdf.read_bytes()
    truncated.write_bytes(data[: len(data) // 3])
    fake_png = directory / "corrupted_fake.png"
    fake_png.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(random.Random(1).randbytes(2048)))
    broken_xlsx = directory / "corrupted_broken.xlsx"
    write_xlsx({"Sheet1": [["a", "b"]]}, broken_xlsx)
    raw = broken_xlsx.read_bytes()
    broken_xlsx.write_bytes(raw[:200])
    return [truncated, fake_png, broken_xlsx]
