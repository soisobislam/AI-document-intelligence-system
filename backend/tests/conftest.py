"""Shared fixtures.

Tests run against a real PostgreSQL + pgvector database (TEST_DATABASE_URL),
process documents inline (QUEUE_MODE=sync), never call an external LLM, and
use the deterministic hashing embedder.
"""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="docintel-tests-"))
os.environ.update(
    {
        "DATABASE_URL": os.getenv(
            "TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/docintel_test"
        ),
        "QUEUE_MODE": "sync",
        "LLM_PROVIDER": "none",
        "EMBEDDING_PROVIDER": "hash",
        "UPLOAD_DIR": str(_TMP / "uploads"),
        "API_KEY": "",
        "OCR_WORKERS": "2",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, get_engine, init_db  # noqa: E402
from samplegen.dataset import build_dataset  # noqa: E402


@pytest.fixture(scope="session")
def dataset() -> tuple[Path, dict]:
    """The labelled synthetic dataset, generated once per test session."""
    directory = _TMP / "dataset"
    manifest = build_dataset(directory, seed=7)
    return directory, manifest


@pytest.fixture(scope="session")
def sample(dataset):
    directory, manifest = dataset
    by_name = {entry["file"]: entry for entry in manifest["files"]}

    def get(name: str) -> tuple[Path, dict]:
        return directory / name, by_name[name]

    return get


@pytest.fixture(scope="session")
def database():
    init_db()
    yield
    get_engine().dispose()


@pytest.fixture
def clean_db(database):
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def client(clean_db):
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def upload(client):
    """Upload files and return the parsed response."""

    def _upload(*paths: Path, expected_status: int = 202) -> dict:
        handles = [p.open("rb") for p in paths]
        try:
            files = [("files", (p.name, h)) for p, h in zip(paths, handles)]
            response = client.post("/api/documents", files=files)
        finally:
            for h in handles:
                h.close()
        assert response.status_code == expected_status, response.text
        return response.json()

    return _upload


@pytest.fixture
def settings():
    return get_settings()
