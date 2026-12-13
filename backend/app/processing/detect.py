"""File-type detection from magic bytes (never trust the extension alone)."""

import zipfile
from pathlib import Path

from app.processing.errors import CorruptedFileError, UnsupportedFileError

ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "tif", "tiff", "xlsx", "xls", "csv"}
_CANONICAL = {"jpeg": "jpg", "tif": "tiff"}

MIME_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "png": "image/png",
    "tiff": "image/tiff",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xls": "application/vnd.ms-excel",
    "csv": "text/csv",
}


def extension_of(filename: str) -> str:
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in ALLOWED_EXTENSIONS:
        raise UnsupportedFileError(f"Unsupported file extension '.{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}")
    return _CANONICAL.get(ext, ext)


def detect_file_type(path: Path, filename: str) -> str:
    """Return the canonical type, checking that the content matches the extension."""
    claimed = extension_of(filename)
    with path.open("rb") as fh:
        head = fh.read(2048)

    if not head:
        raise CorruptedFileError("File is empty")

    if head.startswith(b"%PDF"):
        actual = "pdf"
    elif head.startswith(b"\x89PNG\r\n\x1a\n"):
        actual = "png"
    elif head.startswith(b"\xff\xd8\xff"):
        actual = "jpg"
    elif head[:4] in (b"II*\x00", b"MM\x00*"):
        actual = "tiff"
    elif head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):  # OLE2 compound file (legacy .xls)
        actual = "xls"
    elif head.startswith(b"PK\x03\x04"):
        actual = "xlsx" if _is_xlsx(path) else "zip"
    elif _looks_like_text(head):
        actual = "csv"
    else:
        actual = "unknown"

    if actual != claimed:
        # A file whose bytes don't match its extension is either corrupted or disguised.
        raise CorruptedFileError(f"File content does not match its .{claimed} extension (detected: {actual})")
    return actual


def _is_xlsx(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as zf:
            return any(name.startswith("xl/") for name in zf.namelist())
    except zipfile.BadZipFile:
        return False


def _looks_like_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            head.decode(encoding)
            return True
        except UnicodeDecodeError:
            continue
    return False
