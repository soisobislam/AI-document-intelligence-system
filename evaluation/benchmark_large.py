"""Throughput benchmark for the "~1000-page PDF" scenario.

Builds (1) a 1000-page digital PDF holding 500 two-page invoices and (2) a
scanned, image-only PDF, then times parse + segmentation + extraction.

    python evaluation/benchmark_large.py [--scanned-pages 40]
"""

import argparse
import json
import random
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for candidate in (ROOT.parent / "backend", ROOT.parent):
    if (candidate / "app").is_dir():
        sys.path.insert(0, str(candidate))
        break

from app.config import get_settings  # noqa: E402
from app.extraction.service import InvoiceExtractor  # noqa: E402
from app.processing.parser import parse_document  # noqa: E402
from samplegen import render  # noqa: E402
from samplegen.invoices import random_invoice  # noqa: E402


def run(path: Path, specs: list, label: str) -> dict:
    extractor = InvoiceExtractor(get_settings(), None)  # rule-based: measures our pipeline, not LLM latency
    start = time.perf_counter()
    parsed = parse_document(path, path.name)
    parse_s = time.perf_counter() - start
    invoices = extractor.extract_document(parsed)
    total_s = time.perf_counter() - start
    correct = sum(
        1 for got, spec in zip(invoices, specs) if got.invoice_number == spec.invoice_number and got.total == spec.total
    )
    return {
        "label": label,
        "pages": len(parsed.pages),
        "invoices_expected": len(specs),
        "invoices_found": len(invoices),
        "invoices_fully_correct": correct,
        "parse_seconds": round(parse_s, 2),
        "total_seconds": round(total_s, 2),
        "pages_per_second": round(len(parsed.pages) / total_s, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scanned-pages", type=int, default=40)
    args = parser.parse_args()
    rng = random.Random(1)
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        specs = [random_invoice(rng, i) for i in range(500)]
        digital = tmp / "digital_1000_pages.pdf"
        render.write_pdf(specs, digital, pages_per_invoice=2)
        results.append(run(digital, specs, "digital PDF, 1000 pages"))

        scanned_specs = [random_invoice(rng, 1000 + i) for i in range(args.scanned_pages)]
        images = []
        for spec in scanned_specs:
            page = tmp / "page.pdf"
            render.write_pdf([spec], page)
            images.append(render.degrade(render.pdf_to_image(page, dpi=200), rng, "medium"))
        scanned = tmp / "scanned.pdf"
        render.write_scanned_pdf(images, scanned)
        results.append(run(scanned, scanned_specs, f"scanned PDF, {args.scanned_pages} pages (OCR)"))

    settings = get_settings()
    report = {"ocr_workers": settings.ocr_workers, "ocr_dpi": settings.ocr_dpi, "results": results}
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / "benchmark_large.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
