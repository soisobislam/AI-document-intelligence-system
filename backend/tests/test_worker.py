"""Background processing: queueing and failure handling of the worker pipeline."""

import pytest

from app.models.document import DocumentStatus
from app.worker import queue as queue_module


class FakeQueue:
    def __init__(self):
        self.jobs = []

    def enqueue(self, func, *args, **kwargs):
        self.jobs.append((func, args, kwargs))


def test_rq_mode_enqueues_instead_of_processing(client, upload, sample, settings, monkeypatch):
    fake = FakeQueue()
    monkeypatch.setattr(settings, "queue_mode", "rq")
    monkeypatch.setattr(queue_module, "get_queue", lambda: fake)

    body = upload(sample("digital_00.pdf")[0])
    doc_id = body["accepted"][0]["id"]
    assert body["accepted"][0]["status"] == "queued"
    func, args, kwargs = fake.jobs[0]
    assert func == "app.worker.pipeline.process_document" and args == (doc_id,)
    assert kwargs["retry"].max == 2

    assert client.post(f"/api/documents/{doc_id}/reprocess").status_code == 409  # still queued


def test_unexpected_error_marks_failed_and_reraises(client, upload, sample, monkeypatch):
    def boom(*_):
        raise RuntimeError("database exploded")

    monkeypatch.setattr("app.worker.pipeline.parse_document", boom)
    with pytest.raises(RuntimeError):
        upload(sample("digital_00.pdf")[0])

    monkeypatch.undo()
    docs = client.get("/api/documents").json()["items"]
    assert docs[0]["status"] == DocumentStatus.FAILED.value
    assert "database exploded" in docs[0]["error_message"]


def test_processing_missing_document_is_a_no_op(clean_db):
    from app.worker.pipeline import process_document

    process_document("00000000-0000-0000-0000-000000000000")  # must not raise
