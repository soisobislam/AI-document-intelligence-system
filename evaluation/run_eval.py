"""Evaluate extraction + validation on the labelled dataset.

Usage (from the repository root):
    python evaluation/generate_samples.py            # writes evaluation/dataset/
    python evaluation/run_eval.py                    # rule-based extractor (no API key)
    LLM_PROVIDER=gemini GEMINI_API_KEY=... python evaluation/run_eval.py --label gemini

It runs the same parse -> extract -> validate code as the worker (no database
needed) and writes evaluation/results/<label>.json and .md.
"""

import argparse
import json
import statistics
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Works both from the repo root (backend/ next to evaluation/) and inside the backend container (/app).
for candidate in (ROOT.parent / "backend", ROOT.parent):
    if (candidate / "app").is_dir():
        sys.path.insert(0, str(candidate))
        break

from app.config import get_settings  # noqa: E402
from app.extraction.llm import build_llm_client  # noqa: E402
from app.extraction.normalize import normalize_invoice_number  # noqa: E402
from app.extraction.service import InvoiceExtractor  # noqa: E402
from app.processing.errors import DocumentProcessingError  # noqa: E402
from app.processing.parser import parse_document  # noqa: E402
from app.validation.rules import validate_invoice  # noqa: E402

FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"]


def _norm(field: str, value) -> str | None:
    if value is None or value == "":
        return None
    if field in ("subtotal", "tax", "total"):
        return str(Decimal(str(value)).quantize(Decimal("0.01")))
    if field == "invoice_number":
        return normalize_invoice_number(str(value))
    return " ".join(str(value).lower().split())


def _match_invoices(expected: list[dict], predicted: list) -> list[tuple[dict, object | None]]:
    """Pair each expected invoice with the predicted one with the same number (or same position)."""
    by_number = {normalize_invoice_number(p.invoice_number): p for p in predicted if p.invoice_number}
    pairs = []
    for i, exp in enumerate(expected):
        pred = by_number.get(normalize_invoice_number(exp["invoice_number"]))
        if pred is None and i < len(predicted):
            pred = predicted[i]
        pairs.append((exp, pred))
    return pairs


def evaluate(dataset: Path, label: str) -> dict:
    settings = get_settings()
    extractor = InvoiceExtractor(settings, build_llm_client(settings))
    manifest = json.loads((dataset / "manifest.json").read_text())

    field_hits = {f: 0 for f in FIELDS}
    field_total = {f: 0 for f in FIELDS}
    items_exact = items_total = 0
    per_category: dict[str, dict] = {}
    timings: list[float] = []
    files_out = []
    injected = detected = false_review = clean_invoices = 0
    succeeded = failed = expected_failures_caught = unexpected_failures = 0

    for entry in manifest["files"]:
        path = dataset / entry["file"]
        cat = per_category.setdefault(
            entry["category"], {"files": 0, "fields_correct": 0, "fields_total": 0, "seconds": []}
        )
        cat["files"] += 1
        start = time.perf_counter()
        try:
            parsed = parse_document(path, path.name)
            predicted = extractor.extract_document(parsed)
            error = None
        except DocumentProcessingError as exc:
            predicted, error = [], str(exc)
        elapsed = time.perf_counter() - start
        timings.append(elapsed)
        cat["seconds"].append(elapsed)

        record = {
            "file": entry["file"],
            "category": entry["category"],
            "seconds": round(elapsed, 3),
            "error": error,
            "fields": {},
        }
        if entry["expect_failure"]:
            expected_failures_caught += error is not None
            record["outcome"] = "failed as expected" if error else "UNEXPECTED SUCCESS"
            files_out.append(record)
            continue
        if error:
            failed += 1
            unexpected_failures += 1
            record["outcome"] = "FAILED"
            for _ in entry["invoices"]:
                for f in FIELDS:
                    field_total[f] += 1
                    cat["fields_total"] += 1
            files_out.append(record)
            continue

        succeeded += 1
        record["outcome"] = "ok"
        for exp, pred in _match_invoices(entry["invoices"], predicted):
            for f in FIELDS:
                field_total[f] += 1
                cat["fields_total"] += 1
                got = _norm(f, getattr(pred, f) if pred else None)
                ok = got == _norm(f, exp[f])
                field_hits[f] += ok
                cat["fields_correct"] += ok
                if not ok:
                    record["fields"].setdefault(exp["invoice_number"], {})[f] = {"expected": exp[f], "got": got}
            items_total += 1
            exp_amounts = sorted(_norm("total", i["amount"]) for i in exp["line_items"])
            got_amounts = sorted(_norm("total", i.amount) for i in (pred.line_items if pred else []))
            items_exact += exp_amounts == got_amounts
            cat["items_exact"] = cat.get("items_exact", 0) + (exp_amounts == got_amounts)
            cat["items_total"] = cat.get("items_total", 0) + 1

            if pred is not None:
                issues = validate_invoice(pred, settings.amount_tolerance, settings.review_confidence_threshold)
                codes = {i.code for i in issues if i.severity == "error"}
                is_injected = exp["total"] != str(Decimal(exp["subtotal"]) + Decimal(exp["tax"]))
                if is_injected:
                    injected += 1
                    detected += "TOTAL_MISMATCH" in codes
                else:
                    clean_invoices += 1
                    false_review += bool(codes)
        files_out.append(record)

    valid_files = succeeded + failed
    total_fields = sum(field_total.values())
    report = {
        "label": label,
        "llm_provider": settings.llm_provider if extractor.llm else "none (rule-based)",
        "files": len(manifest["files"]),
        "invoices_expected": sum(len(e["invoices"]) for e in manifest["files"]),
        "document_success_rate": round(succeeded / valid_files, 4) if valid_files else None,
        "document_failure_rate": round(failed / valid_files, 4) if valid_files else None,
        "corrupted_files_rejected": f"{expected_failures_caught}/{sum(e['expect_failure'] for e in manifest['files'])}",
        "overall_field_accuracy": round(sum(field_hits.values()) / total_fields, 4) if total_fields else None,
        "field_accuracy": {f: round(field_hits[f] / field_total[f], 4) for f in FIELDS if field_total[f]},
        "line_items_exact_match": round(items_exact / items_total, 4) if items_total else None,
        "validation": {
            "injected_total_errors_detected": f"{detected}/{injected}",
            "clean_invoices_flagged_with_errors": f"{false_review}/{clean_invoices}",
        },
        "processing_seconds": {
            "mean": round(statistics.mean(timings), 3),
            "median": round(statistics.median(timings), 3),
            "p95": round(sorted(timings)[int(0.95 * (len(timings) - 1))], 3),
            "max": round(max(timings), 3),
            "total": round(sum(timings), 2),
        },
        "by_category": {
            name: {
                "files": c["files"],
                "field_accuracy": round(c["fields_correct"] / c["fields_total"], 4) if c["fields_total"] else None,
                "line_items_exact": round(c["items_exact"] / c["items_total"], 4) if c.get("items_total") else None,
                "mean_seconds": round(statistics.mean(c["seconds"]), 3),
            }
            for name, c in per_category.items()
        },
        "per_file": files_out,
    }
    return report


def to_markdown(r: dict) -> str:
    lines = [
        f"# Evaluation results: {r['label']}",
        "",
        f"- Extractor: **{r['llm_provider']}**",
        f"- Files: {r['files']} ({r['invoices_expected']} labelled invoices)",
        f"- Document success rate: **{r['document_success_rate']:.1%}** "
        f"(failure rate {r['document_failure_rate']:.1%})",
        f"- Corrupted files rejected cleanly: {r['corrupted_files_rejected']}",
        f"- Overall field accuracy: **{r['overall_field_accuracy']:.1%}**",
        f"- Line items exact match: {r['line_items_exact_match']:.1%}",
        f"- Injected total errors detected: {r['validation']['injected_total_errors_detected']}",
        f"- Clean invoices wrongly flagged with errors: {r['validation']['clean_invoices_flagged_with_errors']}",
        "",
        "| Field | Accuracy |",
        "|---|---|",
    ]
    lines += [f"| {f} | {a:.1%} |" for f, a in r["field_accuracy"].items()]
    lines += ["", "| Category | Files | Field accuracy | Line items exact | Mean seconds |", "|---|---|---|---|---|"]
    pct = lambda v: f"{v:.1%}" if v is not None else "n/a"  # noqa: E731
    for name, c in r["by_category"].items():
        lines.append(
            f"| {name} | {c['files']} | {pct(c['field_accuracy'])} | {pct(c['line_items_exact'])} "
            f"| {c['mean_seconds']} |"
        )
    p = r["processing_seconds"]
    lines += [
        "",
        f"Processing time per file: mean {p['mean']}s, median {p['median']}s, p95 {p['p95']}s, "
        f"max {p['max']}s, total {p['total']}s",
        "",
    ]
    misses = [(f["file"], inv, d) for f in r["per_file"] for inv, d in f["fields"].items()]
    if misses:
        lines += ["## Field errors", "", "| File | Invoice | Field | Expected | Got |", "|---|---|---|---|---|"]
        for file, inv, fields in misses:
            for field, v in fields.items():
                lines.append(f"| {file} | {inv} | {field} | {v['expected']} | {v['got']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=ROOT / "dataset")
    parser.add_argument("--label", default="rules")
    args = parser.parse_args()
    if not (args.dataset / "manifest.json").exists():
        sys.exit("Dataset not found. Run: python evaluation/generate_samples.py")
    report = evaluate(args.dataset, args.label)
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / f"{args.label}.json").write_text(json.dumps(report, indent=2))
    (out / f"{args.label}.md").write_text(to_markdown(report))
    print(to_markdown(report))


if __name__ == "__main__":
    main()
