"""PDF parsing: use the embedded text layer when present, OCR pages that have none."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from app.config import get_settings
from app.processing.content import PageContent
from app.processing.errors import CorruptedFileError
from app.processing.layout import Word, words_to_lines
from app.processing.ocr import ocr_image


def parse_pdf(path: Path) -> list[PageContent]:
    settings = get_settings()
    doc = _open(path)
    try:
        pages: list[PageContent] = []
        scanned: list[int] = []  # 0-based indexes of pages that need OCR
        for index, page in enumerate(doc):
            text = words_to_lines(Word(*w[:5]) for w in page.get_text("words"))
            if len(text.strip()) >= settings.min_text_chars_per_page:
                pages.append(PageContent(index + 1, text, "digital"))
            else:
                pages.append(PageContent(index + 1, "", "ocr"))
                scanned.append(index)
    finally:
        doc.close()

    if scanned:
        # Tesseract runs as a subprocess, so threads give real parallelism here.
        # Each worker opens its own handle because pymupdf.Document is not thread-safe.
        workers = max(1, min(settings.ocr_workers, len(scanned)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for index, (text, conf) in zip(scanned, pool.map(lambda i: _ocr_page(path, i), scanned)):
                pages[index].text = text
                pages[index].confidence = conf

    return pages


def _open(path: Path) -> pymupdf.Document:
    try:
        doc = pymupdf.open(path, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several exception types for broken files
        raise CorruptedFileError(f"Cannot open PDF: {exc}") from exc
    if doc.needs_pass:
        doc.close()
        raise CorruptedFileError("PDF is password protected")
    if doc.page_count == 0:
        doc.close()
        raise CorruptedFileError("PDF has no pages")
    return doc


def _ocr_page(path: Path, index: int) -> tuple[str, float]:
    with pymupdf.open(path, filetype="pdf") as doc:
        pix = doc[index].get_pixmap(dpi=get_settings().ocr_dpi, colorspace=pymupdf.csGRAY)
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    return ocr_image(image)


def render_page_bgr(path: Path, index: int, dpi: int = 150) -> np.ndarray:
    """Helper used by tests/samples to rasterise a page."""
    with pymupdf.open(path, filetype="pdf") as doc:
        pix = doc[index].get_pixmap(dpi=dpi)
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return cv2.cvtColor(image, cv2.COLOR_RGB2BGR) if pix.n == 3 else image
