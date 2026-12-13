"""Entry point of the parsing stage: dispatch a file to the right parser."""

from pathlib import Path

from app.processing.content import ParsedDocument
from app.processing.detect import detect_file_type
from app.processing.image import parse_image
from app.processing.pdf import parse_pdf
from app.processing.spreadsheet import parse_spreadsheet


def parse_document(path: Path, filename: str) -> ParsedDocument:
    file_type = detect_file_type(path, filename)
    if file_type == "pdf":
        return ParsedDocument(file_type, pages=parse_pdf(path))
    if file_type in ("png", "jpg", "tiff"):
        return ParsedDocument(file_type, pages=parse_image(path))
    return ParsedDocument(file_type, tables=parse_spreadsheet(path, file_type))
