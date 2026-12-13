"""Document endpoints: upload, list/filter, status, detail, reprocess, delete."""

import hashlib
import logging
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_document_or_404
from app.config import get_settings
from app.db import get_db
from app.models.document import Document, DocumentStatus, Invoice, ProcessingEvent, ValidationIssue
from app.processing.detect import MIME_TYPES, extension_of
from app.processing.errors import UnsupportedFileError
from app.schemas.api import (
    DocumentDetail,
    DocumentPage,
    DocumentStatusOut,
    DocumentSummary,
    ReprocessResponse,
    UploadRejected,
    UploadResponse,
)
from app.search.queries import DocumentFilters, search_documents
from app.worker.queue import enqueue_document

log = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["documents"])
_CHUNK = 1024 * 1024


# Sync handler on purpose: FastAPI runs it in a thread pool, so blocking file and DB I/O
# never stalls the event loop.
@router.post("", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
def upload_documents(files: list[UploadFile] = File(...), db: Session = Depends(get_db)) -> UploadResponse:
    settings = get_settings()
    if len(files) > settings.max_files_per_request:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"At most {settings.max_files_per_request} files per request")
    settings.upload_dir.mkdir(parents=True, exist_ok=True)

    accepted: list[Document] = []
    rejected: list[UploadRejected] = []
    for upload in files:
        filename = Path(upload.filename or "unnamed").name[:255]  # strip any client-supplied path
        try:
            file_type = extension_of(filename)
            doc = _store_upload(upload, filename, file_type, settings)
        except (UnsupportedFileError, ValueError) as exc:
            rejected.append(UploadRejected(filename=filename, reason=str(exc)))
            continue
        db.add(doc)
        db.add(
            ProcessingEvent(
                document_id=doc.id,
                stage="upload",
                status="ok",
                details={"size_bytes": doc.size_bytes, "sha256": doc.sha256},
            )
        )
        accepted.append(doc)
    db.commit()

    for doc in accepted:
        enqueue_document(doc.id)
    for doc in accepted:
        db.refresh(doc)
    return UploadResponse(accepted=[DocumentStatusOut.model_validate(d) for d in accepted], rejected=rejected)


def _store_upload(upload: UploadFile, filename: str, file_type: str, settings) -> Document:
    """Stream to disk (constant memory) while hashing and enforcing the size limit."""
    doc_id = uuid.uuid4()
    path = settings.upload_dir / f"{doc_id}.{file_type}"
    limit = settings.max_upload_mb * 1024 * 1024
    digest, size = hashlib.sha256(), 0
    try:
        with path.open("wb") as out:
            while chunk := upload.file.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise ValueError(f"File exceeds the {settings.max_upload_mb} MB limit")
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise ValueError("File is empty")
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return Document(
        id=doc_id,
        filename=filename,
        file_type=file_type,
        mime_type=MIME_TYPES[file_type],
        size_bytes=size,
        sha256=digest.hexdigest(),
        storage_path=str(path),
        status=DocumentStatus.QUEUED,
    )


@router.get("", response_model=DocumentPage)
def list_documents(
    db: Session = Depends(get_db),
    q: str | None = Query(None, description="Keyword / full-text query"),
    status_: DocumentStatus | None = Query(None, alias="status"),
    needs_review: bool | None = None,
    file_type: str | None = None,
    supplier: str | None = None,
    invoice_number: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_total: Decimal | None = None,
    max_total: Decimal | None = None,
    limit: int = Query(25, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> DocumentPage:
    filters = DocumentFilters(
        q=q,
        status=status_,
        needs_review=needs_review,
        file_type=file_type,
        supplier=supplier,
        invoice_number=invoice_number,
        date_from=date_from,
        date_to=date_to,
        min_total=min_total,
        max_total=max_total,
    )
    docs, total = search_documents(db, filters, limit, offset)
    return DocumentPage(items=summarize(db, docs), total=total, limit=limit, offset=offset)


def summarize(db: Session, docs: list[Document]) -> list[DocumentSummary]:
    """Build summaries with invoice/issue counts in two grouped queries (no N+1)."""
    ids = [d.id for d in docs]
    if not ids:
        return []
    invoice_counts = dict(
        db.execute(
            select(Invoice.document_id, func.count()).where(Invoice.document_id.in_(ids)).group_by(Invoice.document_id)
        ).all()
    )
    issue_counts = dict(
        db.execute(
            select(ValidationIssue.document_id, func.count())
            .where(ValidationIssue.document_id.in_(ids), ValidationIssue.severity != "info")
            .group_by(ValidationIssue.document_id)
        ).all()
    )
    return [
        DocumentSummary.model_validate(d).model_copy(
            update={"invoice_count": invoice_counts.get(d.id, 0), "issue_count": issue_counts.get(d.id, 0)}
        )
        for d in docs
    ]


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(doc: Document = Depends(get_document_or_404)) -> DocumentDetail:
    detail = DocumentDetail.model_validate(doc)
    detail.invoice_count = len(doc.invoices)
    detail.issue_count = sum(i.severity != "info" for i in doc.issues)
    return detail


@router.get("/{document_id}/status", response_model=DocumentStatusOut)
def get_status(doc: Document = Depends(get_document_or_404)) -> Document:
    return doc


@router.get("/{document_id}/text")
def get_text(doc: Document = Depends(get_document_or_404)) -> dict:
    return {"id": doc.id, "extraction_mode": doc.extraction_mode, "text": doc.extracted_text or ""}


@router.get("/{document_id}/file")
def download_file(doc: Document = Depends(get_document_or_404)) -> FileResponse:
    path = Path(doc.storage_path)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stored file is missing")
    return FileResponse(path, media_type=doc.mime_type, filename=doc.filename)


@router.post("/{document_id}/reprocess", response_model=DocumentStatusOut, status_code=status.HTTP_202_ACCEPTED)
def reprocess(doc: Document = Depends(get_document_or_404), db: Session = Depends(get_db)) -> Document:
    if doc.status in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is already queued or processing")
    _requeue(db, doc)
    db.commit()
    enqueue_document(doc.id)
    db.refresh(doc)
    return doc


@router.post("/reprocess-failed", response_model=ReprocessResponse, status_code=status.HTTP_202_ACCEPTED)
def reprocess_failed(db: Session = Depends(get_db)) -> ReprocessResponse:
    failed = db.scalars(select(Document).where(Document.status == DocumentStatus.FAILED)).all()
    for doc in failed:
        _requeue(db, doc)
    db.commit()
    for doc in failed:
        enqueue_document(doc.id)
    return ReprocessResponse(requeued=[d.id for d in failed])


def _requeue(db: Session, doc: Document) -> None:
    doc.status = DocumentStatus.QUEUED
    doc.progress = 0
    db.add(ProcessingEvent(document_id=doc.id, stage="reprocess", status="queued"))


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(doc: Document = Depends(get_document_or_404), db: Session = Depends(get_db)) -> None:
    path = Path(doc.storage_path)
    db.delete(doc)
    db.commit()
    path.unlink(missing_ok=True)
