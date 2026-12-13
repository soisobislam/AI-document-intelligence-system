"""End-to-end API tests: upload -> background processing (inline) -> results, search, review."""

from decimal import Decimal

import pytest


def detail(client, doc_id: str) -> dict:
    response = client.get(f"/api/documents/{doc_id}")
    assert response.status_code == 200
    return response.json()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_upload_multiple_formats_and_process(client, upload, sample):
    names = ["digital_01.pdf", "scan_light_06.jpg", "invoice_sheet_01.xlsx", "invoice_01.csv", "register_legacy.xls"]
    body = upload(*(sample(n)[0] for n in names))
    assert len(body["accepted"]) == 5 and body["rejected"] == []

    for accepted, name in zip(body["accepted"], names):
        doc = detail(client, accepted["id"])
        truth = sample(name)[1]["invoices"]
        assert doc["status"] in ("completed", "needs_review"), doc["error_message"]
        assert doc["progress"] == 100
        assert len(doc["invoices"]) == len(truth)
        assert doc["invoices"][0]["invoice_number"] == truth[0]["invoice_number"]
        assert Decimal(doc["invoices"][0]["total"]) == Decimal(truth[0]["total"])
        stages = [e["stage"] for e in doc["events"]]
        assert stages[:2] == ["upload", "processing"] and {"parse", "extract", "validate", "index"} <= set(stages)


def test_clean_invoice_is_completed_without_errors(client, upload, sample):
    doc_id = upload(sample("digital_00.pdf")[0])["accepted"][0]["id"]
    doc = detail(client, doc_id)
    assert doc["status"] == "completed"
    assert not [i for i in doc["issues"] if i["severity"] == "error"]
    assert doc["extraction_mode"] == "digital"


def test_status_and_text_endpoints(client, upload, sample):
    doc_id = upload(sample("digital_02.pdf")[0])["accepted"][0]["id"]
    status = client.get(f"/api/documents/{doc_id}/status").json()
    assert status["status"] in ("completed", "needs_review") and status["progress"] == 100
    text = client.get(f"/api/documents/{doc_id}/text").json()
    assert sample("digital_02.pdf")[1]["invoices"][0]["invoice_number"] in text["text"]
    assert client.get(f"/api/documents/{doc_id}/file").status_code == 200


def test_unknown_document_returns_404(client):
    assert client.get("/api/documents/00000000-0000-0000-0000-000000000000").status_code == 404


def test_unsupported_and_empty_files_are_rejected(client, upload, tmp_path):
    exe = tmp_path / "virus.exe"
    exe.write_bytes(b"MZ")
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    body = upload(exe, empty)
    assert body["accepted"] == []
    assert {r["filename"] for r in body["rejected"]} == {"virus.exe", "empty.pdf"}


def test_upload_size_limit(client, upload, tmp_path, settings, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    big = tmp_path / "big.csv"
    big.write_text("a,b\n1,2\n")
    body = upload(big)
    assert "limit" in body["rejected"][0]["reason"]


def test_corrupted_file_fails_and_can_be_reprocessed(client, upload, sample):
    doc_id = upload(sample("corrupted_truncated.pdf")[0])["accepted"][0]["id"]
    doc = detail(client, doc_id)
    assert doc["status"] == "failed"
    assert doc["error_message"].startswith("parse:")
    assert any(e["status"] == "failed" for e in doc["events"])

    response = client.post("/api/documents/reprocess-failed")
    assert response.status_code == 202
    assert response.json()["requeued"] == [doc_id]
    doc = detail(client, doc_id)
    assert doc["status"] == "failed" and doc["attempts"] == 2  # still corrupted, but retried and logged


def test_reprocess_single_document_is_idempotent(client, upload, sample):
    doc_id = upload(sample("digital_03.pdf")[0])["accepted"][0]["id"]
    first = detail(client, doc_id)
    response = client.post(f"/api/documents/{doc_id}/reprocess")
    assert response.status_code == 202
    second = detail(client, doc_id)
    assert len(second["invoices"]) == len(first["invoices"]) == 1
    assert len(second["issues"]) == len(first["issues"])
    assert second["attempts"] == 2


def test_injected_total_error_is_flagged_and_corrected(client, upload, sample, dataset):
    _, manifest = dataset
    entry = next(e for e in manifest["files"] if e["injected_errors"] and e["category"] == "digital_pdf")
    doc_id = upload(sample(entry["file"])[0])["accepted"][0]["id"]
    doc = detail(client, doc_id)
    assert doc["status"] == "needs_review"
    assert "TOTAL_MISMATCH" in {i["code"] for i in doc["issues"]}

    invoice = doc["invoices"][0]
    correct_total = str(Decimal(invoice["subtotal"]) + Decimal(invoice["tax"]))
    response = client.patch(f"/api/invoices/{invoice['id']}", json={"total": correct_total})
    assert response.status_code == 200, response.text
    corrected = response.json()
    assert corrected["is_corrected"] and corrected["field_confidence"]["total"] == 1.0
    assert not corrected["needs_review"]

    doc = detail(client, doc_id)
    assert doc["status"] == "completed"
    assert "TOTAL_MISMATCH" not in {i["code"] for i in doc["issues"]}
    audit = next(e for e in doc["events"] if e["stage"] == "correction")
    assert audit["details"]["changes"]["total"]["new"] == correct_total


def test_correction_validation(client, upload, sample):
    doc = detail(client, upload(sample("digital_04.pdf")[0])["accepted"][0]["id"])
    invoice_id = doc["invoices"][0]["id"]
    assert client.patch(f"/api/invoices/{invoice_id}", json={}).status_code == 400
    assert client.patch(f"/api/invoices/{invoice_id}", json={"currency": "DOLLARS"}).status_code == 422
    assert client.patch(f"/api/invoices/{invoice_id}", json={"unknown": 1}).status_code == 422


def test_approve_invoice_clears_review(client, upload, sample, dataset):
    _, manifest = dataset
    entry = next(e for e in manifest["files"] if e["injected_errors"])
    doc = detail(client, upload(sample(entry["file"])[0])["accepted"][0]["id"])
    response = client.post(f"/api/invoices/{doc['invoices'][0]['id']}/approve")
    assert response.status_code == 200 and response.json()["needs_review"] is False
    assert detail(client, doc["id"])["status"] == "completed"


def test_duplicate_file_is_detected(client, upload, sample):
    path = sample("digital_05.pdf")[0]
    upload(path)
    second = upload(path)["accepted"][0]["id"]
    doc = detail(client, second)
    assert doc["status"] == "needs_review"
    assert "DUPLICATE_FILE" in {i["code"] for i in doc["issues"]}


def test_same_invoice_in_two_pdfs_is_a_duplicate(client, upload, sample, tmp_path):
    original = sample("digital_06.pdf")[0]
    rescanned = tmp_path / "digital_06_copy.pdf"
    rescanned.write_bytes(original.read_bytes() + b"\n%% re-saved")  # same content, different hash
    upload(original)
    doc = detail(client, upload(rescanned)["accepted"][0]["id"])
    assert "DUPLICATE_INVOICE" in {i["code"] for i in doc["issues"]}


def test_pdf_vs_excel_cross_verification(client, upload, sample, dataset):
    """The Excel register lists the first 8 digital PDFs; two of them have wrong printed totals."""
    pdf_ids = [upload(sample(f"digital_{i:02d}.pdf")[0])["accepted"][0]["id"] for i in range(8)]
    register_id = upload(sample("register_q1.xlsx")[0])["accepted"][0]["id"]

    register = detail(client, register_id)
    codes = {i["code"] for i in register["issues"]}
    assert "CROSS_VERIFIED" in codes
    assert "DUPLICATE_INVOICE" not in codes  # PDF vs register is verification, not duplication

    report = client.post(
        "/api/cross-verify", json={"source_document_id": register_id, "target_document_id": pdf_ids[0]}
    ).json()
    assert report["summary"] == {"matches": 1, "mismatches": 0, "only_in_source": 7, "only_in_target": 0}


def test_cross_verification_reports_mismatches(client, upload, sample, tmp_path):
    from samplegen import render

    path, entry = sample("digital_07.pdf")
    truth = entry["invoices"][0]
    pdf_id = upload(path)["accepted"][0]["id"]
    sheet = tmp_path / "erp_export.xlsx"
    render.write_xlsx(
        {"Register": [["Invoice No", "Supplier", "Total"], [truth["invoice_number"], truth["supplier_name"], 1.00]]},
        sheet,
    )
    sheet_doc = detail(client, upload(sheet)["accepted"][0]["id"])
    mismatch = next(i for i in sheet_doc["issues"] if i["code"] == "CROSS_MISMATCH")
    assert mismatch["details"]["fields"]["total"] == {"this": "1.00", "other": truth["total"]}

    report = client.post(
        "/api/cross-verify", json={"source_document_id": pdf_id, "target_document_id": sheet_doc["id"]}
    ).json()
    assert report["matched"][0]["status"] == "mismatch"


def test_cross_verify_validation(client, upload, sample):
    doc_id = upload(sample("digital_08.pdf")[0])["accepted"][0]["id"]
    same = client.post("/api/cross-verify", json={"source_document_id": doc_id, "target_document_id": doc_id})
    assert same.status_code == 400
    missing = client.post(
        "/api/cross-verify",
        json={"source_document_id": doc_id, "target_document_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert missing.status_code == 404


def test_multi_invoice_pdf(client, upload, sample):
    doc = detail(client, upload(sample("batch_multi_invoice.pdf")[0])["accepted"][0]["id"])
    assert doc["page_count"] == 8
    assert [i["source_ref"] for i in doc["invoices"]] == ["pages 1-2", "pages 3-4", "pages 5-6", "pages 7-8"]


def test_keyword_search_and_filters(client, upload, sample):
    names = ["digital_00.pdf", "digital_01.pdf", "invoice_sheet_00.xlsx"]
    upload(*(sample(n)[0] for n in names))
    truth0 = sample("digital_00.pdf")[1]["invoices"][0]

    by_number = client.get("/api/documents", params={"q": truth0["invoice_number"]}).json()
    assert by_number["items"][0]["filename"] == "digital_00.pdf"

    supplier_word = truth0["supplier_name"].split()[0]
    by_text = client.get("/api/documents", params={"q": supplier_word}).json()
    assert "digital_00.pdf" in {d["filename"] for d in by_text["items"]}

    by_supplier = client.get("/api/documents", params={"supplier": truth0["supplier_name"]}).json()
    assert "digital_00.pdf" in {d["filename"] for d in by_supplier["items"]}

    total = Decimal(truth0["total"])
    ranged = client.get("/api/documents", params={"min_total": str(total), "max_total": str(total)}).json()
    assert "digital_00.pdf" in {d["filename"] for d in ranged["items"]}

    xlsx = client.get("/api/documents", params={"file_type": "xlsx"}).json()
    assert [d["filename"] for d in xlsx["items"]] == ["invoice_sheet_00.xlsx"]

    paged = client.get("/api/documents", params={"limit": 2}).json()
    assert paged["total"] == 3 and len(paged["items"]) == 2
    assert paged["items"][0]["invoice_count"] == 1


def test_semantic_search(client, upload, sample):
    upload(sample("digital_00.pdf")[0], sample("digital_01.pdf")[0])
    truth = sample("digital_01.pdf")[1]["invoices"][0]
    query = f"invoice from {truth['supplier_name']} for {truth['line_items'][0]['description']}"
    hits = client.get("/api/search/semantic", params={"q": query}).json()
    assert hits[0]["document"]["filename"] == "digital_01.pdf"
    assert 0 < hits[0]["score"] <= 1
    assert hits[0]["snippet"]


def test_stats(client, upload, sample):
    upload(sample("digital_00.pdf")[0], sample("corrupted_fake.png")[0])
    stats = client.get("/api/stats").json()
    assert stats["documents_by_status"]["failed"] == 1
    assert stats["invoices"] == 1


def test_delete_document(client, upload, sample):
    doc_id = upload(sample("digital_09.pdf")[0])["accepted"][0]["id"]
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    assert client.get(f"/api/documents/{doc_id}").status_code == 404


def test_api_key_is_enforced_when_configured(client, settings, monkeypatch):
    monkeypatch.setattr(settings, "api_key", "s3cret")
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/api/documents", headers={"X-API-Key": "s3cret"}).status_code == 200
    assert client.get("/health").status_code == 200


@pytest.mark.parametrize("name", ["scanned_pdf_light_00.pdf", "scan_medium_10.tiff"])
def test_scanned_documents_end_to_end(client, upload, sample, name):
    path, entry = sample(name)
    doc = detail(client, upload(path)["accepted"][0]["id"])
    assert doc["extraction_mode"] == "ocr" and doc["ocr_confidence"] > 60
    assert Decimal(doc["invoices"][0]["total"]) == Decimal(entry["invoices"][0]["total"])
