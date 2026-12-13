"""Build a labelled evaluation dataset: files + manifest.json with ground truth."""

import json
import random
from pathlib import Path

from samplegen import render
from samplegen.invoices import InvoiceSpec, random_invoice


def build_dataset(out_dir: Path, seed: int = 42) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    counter = iter(range(10_000))
    entries: list[dict] = []

    def new(inject: str | None = None) -> InvoiceSpec:
        return random_invoice(rng, next(counter), inject)

    def add(path: Path, category: str, specs: list[InvoiceSpec], expect_failure: bool = False) -> None:
        truths = [s.truth() for s in specs]
        if "register" in category:  # registers list invoice totals only, no line items are printed
            for truth in truths:
                truth["line_items"] = []
        entries.append(
            {
                "file": path.name,
                "category": category,
                "expect_failure": expect_failure,
                "invoices": truths,
                "injected_errors": [s.injected_error for s in specs if s.injected_error],
            }
        )

    # Digital PDFs (two with a deliberate arithmetic error the validator must catch).
    digital_specs = []
    for i in range(15):
        spec = new("TOTAL_MISMATCH" if i in (3, 9) else None)
        path = out_dir / f"digital_{i:02d}.pdf"
        render.write_pdf([spec], path)
        add(path, "digital_pdf", [spec])
        digital_specs.append(spec)

    # One multi-invoice batch PDF: 4 invoices x 2 pages each.
    batch = [new() for _ in range(4)]
    path = out_dir / "batch_multi_invoice.pdf"
    render.write_pdf(batch, path, pages_per_invoice=2)
    add(path, "digital_pdf_multi", batch)

    # Scanned images and image-only PDFs at different quality levels.
    # (format, degradation, scan DPI); the last group is deliberately hard: heavy noise at low resolution.
    scans = (
        [("png", "medium", 200)] * 6
        + [("jpg", "light", 200)] * 2
        + [("jpg", "medium", 200)] * 2
        + [("tiff", "medium", 200)] * 3
        + [("png", "heavy", 150)] * 3
        + [("jpg", "heavy", 120)] * 2
    )
    for i, (ext, quality, dpi) in enumerate(scans):
        spec = new()
        if i == len(scans) - 1:
            spec.customer_name = None  # one invoice without a customer: must stay null, not be invented
        tmp = out_dir / f"_tmp_{i}.pdf"
        render.write_pdf([spec], tmp)
        image = render.degrade(render.pdf_to_image(tmp, dpi=dpi), rng, quality)
        tmp.unlink()
        path = out_dir / f"scan_{quality}_{i:02d}.{ext}"
        render.write_image(image, path)
        add(path, f"scanned_{ext}", [spec])

    for i, quality in enumerate(["light", "medium", "medium", "heavy"]):
        spec = new()
        tmp = out_dir / f"_tmp_s{i}.pdf"
        render.write_pdf([spec], tmp)
        image = render.degrade(render.pdf_to_image(tmp), rng, quality)
        tmp.unlink()
        path = out_dir / f"scanned_pdf_{quality}_{i:02d}.pdf"
        render.write_scanned_pdf([image], path)
        add(path, "scanned_pdf", [spec])

    # Spreadsheets: single-invoice sheets and registers.
    for i in range(4):
        spec = new()
        path = out_dir / f"invoice_sheet_{i:02d}.xlsx"
        render.write_xlsx({"Invoice": render.single_invoice_rows(spec)}, path)
        add(path, "xlsx_single", [spec])

    # Excel register of the first 8 digital PDFs -> enables PDF-vs-Excel cross-verification.
    register_specs = digital_specs[:8]
    path = out_dir / "register_q1.xlsx"
    render.write_xlsx(
        {
            "Register": [render.REGISTER_HEADER] + render.register_rows(register_specs),
            "Notes": [["Exported from ERP"], ["Contains invoices received in Q1"]],
        },
        path,
    )
    add(path, "xlsx_register", register_specs)

    xls_specs = [new() for _ in range(5)]
    path = out_dir / "register_legacy.xls"
    render.write_xls({"Invoices": [render.REGISTER_HEADER] + render.register_rows(xls_specs)}, path)
    add(path, "xls_register", xls_specs)

    for i in range(3):
        spec = new()
        path = out_dir / f"invoice_{i:02d}.csv"
        render.write_csv(render.single_invoice_rows(spec), path)
        add(path, "csv_single", [spec])

    csv_specs = [new() for _ in range(5)]
    path = out_dir / "register_export.csv"
    render.write_csv([render.REGISTER_HEADER] + render.register_rows(csv_specs), path)
    add(path, "csv_register", csv_specs)

    # Corrupted files must fail cleanly.
    for path in render.corrupted_files(out_dir, out_dir / "digital_00.pdf"):
        add(path, "corrupted", [], expect_failure=True)

    manifest = {"seed": seed, "files": entries}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest
