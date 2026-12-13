"""Rebuild reading-order text lines from positioned words (PDF text layer or OCR boxes)."""

from collections.abc import Iterable
from statistics import median
from typing import NamedTuple


class Word(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float
    text: str


def words_to_lines(words: Iterable[Word]) -> str:
    """Group words whose vertical centres are close into lines, left-to-right.

    Words sitting on the same visual row (e.g. a table row drawn as separate
    cells) end up on one line, which keeps "Qty  Price  Amount" rows intact for
    the downstream regexes.
    """
    words = [w for w in words if w.text.strip()]
    if not words:
        return ""

    tolerance = max(median(w.y1 - w.y0 for w in words) * 0.5, 1.0)
    words.sort(key=lambda w: ((w.y0 + w.y1) / 2, w.x0))

    lines: list[list[Word]] = []
    current: list[Word] = []
    current_y = None
    for w in words:
        y = (w.y0 + w.y1) / 2
        if current and abs(y - current_y) > tolerance:
            lines.append(current)
            current = []
        if not current:
            current_y = y
        current.append(w)
    lines.append(current)

    return "\n".join(" ".join(w.text for w in sorted(line, key=lambda w: w.x0)) for line in lines)
