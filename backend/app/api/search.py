"""Search, cross-verification and dashboard statistics endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.documents import summarize
from app.config import get_settings
from app.db import get_db
from app.models.document import Document, DocumentStatus, Invoice, ValidationIssue
from app.schemas.api import CrossVerifyRequest, SemanticHitOut, StatsOut
from app.search.embeddings import get_embedder
from app.search.queries import semantic_search
from app.validation.cross_check import cross_verify_documents

router = APIRouter(tags=["search"])


@router.get("/search/semantic", response_model=list[SemanticHitOut])
def semantic(
    q: str = Query(..., min_length=2, max_length=500),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[SemanticHitOut]:
    hits = semantic_search(db, get_embedder(get_settings()), q, limit)
    summaries = summarize(db, [h.document for h in hits])
    return [SemanticHitOut(document=s, score=h.score, snippet=h.snippet) for s, h in zip(summaries, hits)]


@router.post("/cross-verify")
def cross_verify(body: CrossVerifyRequest, db: Session = Depends(get_db)) -> dict:
    source = db.get(Document, body.source_document_id)
    target = db.get(Document, body.target_document_id)
    if source is None or target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    if source.id == target.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose two different documents")
    return cross_verify_documents(source, target)


@router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db)) -> StatsOut:
    by_status = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    return StatsOut(
        documents_by_status={s.value: by_status.get(s, 0) for s in DocumentStatus},
        invoices=db.scalar(select(func.count()).select_from(Invoice)) or 0,
        invoices_needing_review=db.scalar(select(func.count()).where(Invoice.needs_review.is_(True))) or 0,
        open_errors=db.scalar(select(func.count()).where(ValidationIssue.severity == "error")) or 0,
        avg_processing_ms=db.scalar(select(func.avg(Document.processing_ms)).where(Document.processing_ms.isnot(None))),
    )
