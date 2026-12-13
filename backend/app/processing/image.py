"""Image parsing (JPG, PNG, single- or multi-page TIFF) via OCR."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageSequence, UnidentifiedImageError

from app.config import get_settings
from app.processing.content import PageContent
from app.processing.errors import CorruptedFileError
from app.processing.ocr import ocr_image

Image.MAX_IMAGE_PIXELS = 200_000_000  # guard against decompression bombs, but allow large scans


def parse_image(path: Path) -> list[PageContent]:
    frames = _load_frames(path)
    workers = max(1, min(get_settings().ocr_workers, len(frames)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(ocr_image, frames))
    return [
        PageContent(number=i + 1, text=text, method="ocr", confidence=conf) for i, (text, conf) in enumerate(results)
    ]


def _load_frames(path: Path) -> list[np.ndarray]:
    try:
        with Image.open(path) as img:
            # convert("L") also flattens palettes/alpha; grayscale is all OCR needs.
            frames = [np.array(frame.convert("L")) for frame in ImageSequence.Iterator(img)]
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise CorruptedFileError(f"Cannot decode image: {exc}") from exc
    if not frames:
        raise CorruptedFileError("Image has no frames")
    return frames
