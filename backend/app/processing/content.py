"""Plain data containers passed between the parsing and extraction stages."""

from dataclasses import dataclass, field


@dataclass(slots=True)
class PageContent:
    number: int  # 1-based
    text: str
    method: str  # "digital" or "ocr"
    confidence: float | None = None  # mean OCR word confidence (0-100), None for digital text


@dataclass(slots=True)
class SheetTable:
    name: str
    rows: list[list[str]]  # cell values as stripped strings, "" for empty cells

    def to_text(self) -> str:
        lines = [f"[Sheet: {self.name}]"]
        lines += [" | ".join(c for c in row if c) for row in self.rows if any(row)]
        return "\n".join(lines)


@dataclass(slots=True)
class ParsedDocument:
    file_type: str
    pages: list[PageContent] = field(default_factory=list)
    tables: list[SheetTable] = field(default_factory=list)

    @property
    def text(self) -> str:
        if self.tables:
            return "\n\n".join(t.to_text() for t in self.tables)
        return "\n\n".join(p.text for p in self.pages)

    @property
    def mode(self) -> str:
        if self.tables:
            return "spreadsheet"
        methods = {p.method for p in self.pages}
        return methods.pop() if len(methods) == 1 else "mixed"

    @property
    def ocr_confidence(self) -> float | None:
        scores = [p.confidence for p in self.pages if p.confidence is not None]
        return round(sum(scores) / len(scores), 1) if scores else None
