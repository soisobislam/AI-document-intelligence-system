"""Keyword filtering and semantic (vector) search over processed documents."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import Select, and_, func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk, DocumentStatus, Invoice
from app.search.embeddings import Embedder


@dataclass(slots=True)
class DocumentFilters:
    q: str | None = None  # full-text query (websearch syntax: "quoted phrase", -exclude, OR)
    status: DocumentStatus | None = None
    needs_review: bool | None = None
    file_type: str | None = None
    supplier: str | None = None
    invoice_number: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    min_total: Decimal | None = None
    max_total: Decimal | None = None


_ENGLISH = literal_column("'english'::regconfig")


def fulltext_vector():
    """Literal SQL (no bind parameters) so it matches the GIN expression index."""
    return func.to_tsvector(_ENGLISH, func.coalesce(Document.extracted_text, literal_column("''::text")))


def build_document_query(filters: DocumentFilters) -> Select:
    query = select(Document)
    if filters.status:
        query = query.where(Document.status == filters.status)
    if filters.file_type:
        query = query.where(Document.file_type == filters.file_type.lower())
    if filters.needs_review is not None:
        review = Document.status == DocumentStatus.NEEDS_REVIEW
        query = query.where(review if filters.needs_review else ~review)

    invoice_conditions = []
    if filters.supplier:
        invoice_conditions.append(Invoice.supplier_name.ilike(f"%{filters.supplier}%"))
    if filters.invoice_number:
        invoice_conditions.append(Invoice.invoice_number.ilike(f"%{filters.invoice_number}%"))
    if filters.date_from:
        invoice_conditions.append(Invoice.invoice_date >= filters.date_from)
    if filters.date_to:
        invoice_conditions.append(Invoice.invoice_date <= filters.date_to)
    if filters.min_total is not None:
        invoice_conditions.append(Invoice.total >= filters.min_total)
    if filters.max_total is not None:
        invoice_conditions.append(Invoice.total <= filters.max_total)
    if invoice_conditions:
        query = query.where(Document.invoices.any(and_(*invoice_conditions)))

    if filters.q:
        ts_query = func.websearch_to_tsquery(_ENGLISH, filters.q)
        query = query.where(
            or_(
                fulltext_vector().op("@@")(ts_query),
                Document.filename.ilike(f"%{filters.q}%"),
                Document.invoices.any(
                    or_(Invoice.invoice_number.ilike(f"%{filters.q}%"), Invoice.supplier_name.ilike(f"%{filters.q}%"))
                ),
            )
        )
        rank = func.ts_rank(fulltext_vector(), ts_query)
        return query.order_by(rank.desc(), Document.created_at.desc())
    return query.order_by(Document.created_at.desc())


def search_documents(session: Session, filters: DocumentFilters, limit: int, offset: int) -> tuple[list[Document], int]:
    query = build_document_query(filters)
    total = session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    items = session.scalars(query.limit(limit).offset(offset)).all()
    return list(items), total or 0


@dataclass(slots=True)
class SemanticHit:
    document: Document
    score: float  # cosine similarity, 1 = identical
    snippet: str


def semantic_search(session: Session, embedder: Embedder, query: str, limit: int = 10) -> list[SemanticHit]:
    vector = embedder.embed([query])[0]
    distance = DocumentChunk.embedding.cosine_distance(vector).label("distance")
    # Over-fetch chunks, then keep the best chunk per document.
    rows = session.execute(select(DocumentChunk, distance).order_by(distance).limit(limit * 5)).all()

    best: dict = {}
    for chunk, dist in rows:
        if chunk.document_id not in best:
            best[chunk.document_id] = (chunk, dist)
    hits = []
    for chunk, dist in list(best.values())[:limit]:
        hits.append(SemanticHit(document=chunk.document, score=round(1 - float(dist), 4), snippet=chunk.content[:300]))
    return hits
