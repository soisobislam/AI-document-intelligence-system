"""Split a multi-page document into per-invoice page ranges."""

from dataclasses import dataclass

from app.extraction.normalize import normalize_invoice_number
from app.extraction.rules import extract_invoice_number
from app.processing.content import PageContent


@dataclass(slots=True)
class Segment:
    first_page: int
    last_page: int
    text: str
    ocr_confidence: float | None

    @property
    def source_ref(self) -> str:
        if self.first_page == self.last_page:
            return f"page {self.first_page}"
        return f"pages {self.first_page}-{self.last_page}"


def segment_pages(pages: list[PageContent]) -> list[Segment]:
    """Start a new invoice whenever a page shows a different invoice number.

    Continuation pages (no number, or the same number) are appended to the
    current invoice, so a 1000-page batch PDF becomes N invoices.
    """
    groups: list[list[PageContent]] = []
    current_number: str | None = None
    for page in pages:
        number = normalize_invoice_number(extract_invoice_number(page.text))
        if not groups or (number and current_number and number != current_number):
            groups.append([page])
        else:
            groups[-1].append(page)
        current_number = number or current_number

    segments = []
    for group in groups:
        scores = [p.confidence for p in group if p.confidence is not None]
        segments.append(
            Segment(
                first_page=group[0].number,
                last_page=group[-1].number,
                text="\n\n".join(p.text for p in group),
                ocr_confidence=round(sum(scores) / len(scores), 1) if scores else None,
            )
        )
    return segments
