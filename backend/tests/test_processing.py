"""Document processing: type detection, digital PDFs, OCR, multi-page and corrupted files."""

import random

import cv2
import numpy as np
import pytest

from app.extraction.segment import segment_pages
from app.processing.content import PageContent
from app.processing.detect import detect_file_type
from app.processing.errors import CorruptedFileError, UnsupportedFileError
from app.processing.ocr import ocr_image
from app.processing.parser import parse_document
from samplegen import render
from samplegen.invoices import random_invoice


def test_detects_every_supported_type(sample):
    for name, expected in [
        ("digital_00.pdf", "pdf"),
        ("scan_medium_00.png", "png"),
        ("scan_light_06.jpg", "jpg"),
        ("scan_medium_10.tiff", "tiff"),
        ("register_q1.xlsx", "xlsx"),
        ("register_legacy.xls", "xls"),
        ("invoice_00.csv", "csv"),
    ]:
        path, _ = sample(name)
        assert detect_file_type(path, path.name) == expected


def test_rejects_unsupported_extension(tmp_path):
    path = tmp_path / "malware.exe"
    path.write_bytes(b"MZ....")
    with pytest.raises(UnsupportedFileError):
        detect_file_type(path, path.name)


def test_rejects_content_that_does_not_match_extension(sample, tmp_path):
    pdf, _ = sample("digital_00.pdf")
    disguised = tmp_path / "invoice.png"
    disguised.write_bytes(pdf.read_bytes())
    with pytest.raises(CorruptedFileError, match="does not match"):
        detect_file_type(disguised, disguised.name)


def test_empty_file_is_corrupted(tmp_path):
    path = tmp_path / "empty.pdf"
    path.write_bytes(b"")
    with pytest.raises(CorruptedFileError, match="empty"):
        parse_document(path, path.name)


def test_digital_pdf_uses_text_layer(sample):
    path, entry = sample("digital_00.pdf")
    parsed = parse_document(path, path.name)
    assert parsed.mode == "digital"
    assert parsed.ocr_confidence is None
    assert entry["invoices"][0]["invoice_number"] in parsed.text


@pytest.mark.parametrize(
    "name", ["scanned_pdf_light_00.pdf", "scan_medium_00.png", "scan_light_06.jpg", "scan_medium_10.tiff"]
)
def test_scanned_documents_are_ocred(sample, name):
    path, entry = sample(name)
    parsed = parse_document(path, path.name)
    assert parsed.mode == "ocr"
    assert parsed.ocr_confidence > 60
    truth = entry["invoices"][0]
    assert truth["supplier_name"].split()[0] in parsed.text
    assert f"{float(truth['subtotal']):,.2f}" in parsed.text


def test_ocr_straightens_rotated_scans(tmp_path):
    spec = random_invoice(random.Random(3), 1)
    pdf = tmp_path / "invoice.pdf"
    render.write_pdf([spec], pdf)
    image = render.pdf_to_image(pdf, dpi=200)
    h, w = image.shape
    rotated = cv2.warpAffine(image, cv2.getRotationMatrix2D((w / 2, h / 2), 3.0, 1.0), (w, h), borderValue=255)
    text, confidence = ocr_image(rotated)
    assert confidence > 70
    # Each table row must come out on a single line, which only happens if deskewing worked.
    first_item = spec.items[0]
    row = next(line for line in text.splitlines() if first_item.description.split()[0] in line)
    assert f"{first_item.amount:,.2f}" in row


def test_multi_page_pdf_is_split_into_invoices(sample):
    path, entry = sample("batch_multi_invoice.pdf")
    parsed = parse_document(path, path.name)
    assert len(parsed.pages) == 8
    segments = segment_pages(parsed.pages)
    assert [s.source_ref for s in segments] == ["pages 1-2", "pages 3-4", "pages 5-6", "pages 7-8"]


def test_segmentation_keeps_continuation_pages_together():
    pages = [
        PageContent(1, "Invoice No: A-1", "digital"),
        PageContent(2, "terms", "digital"),
        PageContent(3, "Invoice No: A-1 (continued)", "digital"),
        PageContent(4, "Invoice No: B-2", "digital"),
    ]
    assert [(s.first_page, s.last_page) for s in segment_pages(pages)] == [(1, 3), (4, 4)]


@pytest.mark.parametrize(
    "name, message",
    [
        ("corrupted_truncated.pdf", "Cannot open PDF|no pages"),
        ("corrupted_fake.png", "Cannot decode image"),
        ("corrupted_broken.xlsx", "does not match"),
    ],
)
def test_corrupted_files_raise_clean_errors(sample, name, message):
    path, _ = sample(name)
    with pytest.raises(CorruptedFileError, match=message):
        parse_document(path, path.name)


def test_password_protected_pdf_is_reported(tmp_path):
    import pymupdf

    path = tmp_path / "locked.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 50), "secret invoice")
    doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    doc.close()
    with pytest.raises(CorruptedFileError, match="password"):
        parse_document(path, path.name)


def test_blank_image_returns_empty_text():
    text, confidence = ocr_image(np.full((800, 600), 255, dtype=np.uint8))
    assert text == ""
    assert confidence == 0.0
