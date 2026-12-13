"""OCR with Tesseract, preceded by OpenCV clean-up for noisy scans and photos."""

import os

# Pages are OCRed in parallel by our own thread pool; Tesseract's internal OpenMP
# threads on top of that would oversubscribe the CPU and slow every page down.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pytesseract  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.processing.layout import Word, words_to_lines  # noqa: E402

_MIN_WIDTH = 1600  # upscale small images; Tesseract works best around 300 DPI
_MAX_DESKEW_DEGREES = 5
_DESKEW_WIDTH = 800


def preprocess(image: np.ndarray) -> np.ndarray:
    """Grayscale -> upscale -> denoise -> deskew -> binarise."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image

    height, width = gray.shape
    if width < _MIN_WIDTH:
        scale = _MIN_WIDTH / width
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    gray = cv2.medianBlur(gray, 3)  # removes salt-and-pepper scanner noise
    gray = _deskew(gray)
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary


def _deskew(gray: np.ndarray) -> np.ndarray:
    """Straighten rotated scans with a projection-profile search.

    Text rows produce sharp peaks in the horizontal projection only when the
    page is level, so the angle that maximises the profile's "peakiness" wins.
    Done on a downscaled copy, so it costs a few milliseconds per page.
    """
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    scale = _DESKEW_WIDTH / mask.shape[1]
    small = cv2.resize(mask, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    if cv2.countNonZero(small) < 200:
        return gray

    def score(angle: float) -> float:
        h, w = small.shape
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        rotated = cv2.warpAffine(small, matrix, (w, h), flags=cv2.INTER_NEAREST)
        profile = rotated.sum(axis=1, dtype=np.float64)
        return float(np.sum(np.diff(profile) ** 2))

    coarse = max(np.arange(-_MAX_DESKEW_DEGREES, _MAX_DESKEW_DEGREES + 0.01, 0.5), key=score)
    angle = max(np.arange(coarse - 0.5, coarse + 0.51, 0.1), key=score)
    if abs(angle) < 0.15:
        return gray

    h, w = gray.shape
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), float(angle), 1.0)
    return cv2.warpAffine(gray, matrix, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)


def ocr_image(image: np.ndarray) -> tuple[str, float]:
    """Return (text, mean word confidence 0-100) for a BGR or grayscale image."""
    settings = get_settings()
    processed = preprocess(image)
    data = pytesseract.image_to_data(
        processed,
        lang=settings.ocr_language,
        config="--oem 1 --psm 6",
        output_type=pytesseract.Output.DICT,
    )

    words: list[Word] = []
    confidences: list[float] = []
    for text, conf, left, top, width, height in zip(
        data["text"], data["conf"], data["left"], data["top"], data["width"], data["height"]
    ):
        conf = float(conf)
        if conf < 0 or not text.strip():
            continue
        words.append(Word(left, top, left + width, top + height, text))
        confidences.append(conf)

    mean_conf = round(sum(confidences) / len(confidences), 1) if confidences else 0.0
    return words_to_lines(words), mean_conf
