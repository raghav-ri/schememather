"""Idempotent, re-runnable ingestion pipeline from SourceDocument -> SchemeChunk + VectorStore."""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Scheme, SchemeChunk, SourceDocument
from ingestion.chunker import chunk_pages
from ingestion.extractors import ExtractedPage, OcrProvider, extract_html_text, extract_pdf_pages
from ml.embeddings import EmbeddingProvider
from ml.vector_store import VectorRecord, VectorStore

logger = logging.getLogger("schemematch.ingestion")

OCR_CONFIDENCE_THRESHOLD = 0.70


@dataclass(slots=True)
class IngestionResult:
    """Outcome summary for ingesting a single SourceDocument."""

    source_document_id: str
    status: str  # indexed | skipped | failed
    chunks_created: int = 0
    ocr_confidence: float | None = None
    error: str | None = None


def _extract_pages_for_source(
    source_doc: SourceDocument,
    *,
    http_client: httpx.Client | None = None,
    ocr_provider: OcrProvider | None = None,
) -> tuple[list[ExtractedPage], float | None]:
    if source_doc.file_path:
        path = Path(source_doc.file_path)
        if not path.exists():
            raise FileNotFoundError(f"Source file not found: {path}")
        return extract_pdf_pages(path, ocr_provider=ocr_provider)

    if source_doc.source_url:
        own_client = http_client is None
        client = http_client or httpx.Client(timeout=15.0)
        try:
            resp = client.get(source_doc.source_url, follow_redirects=True)
            resp.raise_for_status()
            if source_doc.source_type == "pdf" or resp.headers.get("content-type", "").startswith(
                "application/pdf"
            ):
                # Save temporary bytes alongside uploads dir or parse via BytesIO
                import io
                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(resp.content))
                pages = []
                for idx, page in enumerate(reader.pages):
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        pages.append(ExtractedPage(page_no=idx + 1, text=txt))
                return pages, (0.0 if not pages else None)
            return extract_html_text(resp.text), None
        finally:
            if own_client:
                client.close()

    raise ValueError("SourceDocument has neither file_path nor source_url")


def ingest_source_document(
    db: Session,
    source_doc: SourceDocument,
    *,
    embedder: EmbeddingProvider,
    vector_store: VectorStore | None = None,
    http_client: httpx.Client | None = None,
    ocr_provider: OcrProvider | None = None,
    force: bool = False,
) -> IngestionResult:
    """Ingest a SourceDocument idempotently into scheme_chunks and the vector store."""
    scheme = db.execute(select(Scheme).where(Scheme.id == source_doc.scheme_id)).scalar_one_or_none()
    if scheme is None:
        return IngestionResult(
            source_document_id=str(source_doc.id),
            status="failed",
            error="Parent scheme not found",
        )

    try:
        pages, ocr_conf = _extract_pages_for_source(
            source_doc,
            http_client=http_client,
            ocr_provider=ocr_provider,
        )
        full_text = "\n\n".join(p.text for p in pages)
        if not full_text.strip():
            raise ValueError("No extractable text found in source document")

        text_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
        existing_chunks = (
            db.execute(
                select(SchemeChunk).where(SchemeChunk.source_document_id == source_doc.id)
            )
            .scalars()
            .all()
        )
        if (
            not force
            and source_doc.ingestion_status == "indexed"
            and source_doc.content_hash == text_hash
            and existing_chunks
        ):
            return IngestionResult(
                source_document_id=str(source_doc.id),
                status="skipped",
                chunks_created=0,
                ocr_confidence=source_doc.ocr_confidence,
            )

        chunks = chunk_pages(pages)
        embeddings = embedder.embed_passages([c.content for c in chunks])

        # Delete stale chunks for this source document before inserting new ones
        for old_chunk in existing_chunks:
            db.delete(old_chunk)
        db.flush()

        vector_records: list[VectorRecord] = []
        last_verified_iso = scheme.last_verified.isoformat() if scheme.last_verified else None
        source_url = source_doc.source_url or scheme.official_url

        for chunk, vec in zip(chunks, embeddings, strict=False):
            chunk_id = uuid.uuid4()
            metadata = {
                "scheme_id": str(scheme.id),
                "scheme_code": scheme.code,
                "scheme_name": scheme.name,
                "source_document_id": str(source_doc.id),
                "doc_title": source_doc.title,
                "page": chunk.page_no,
                "page_end": chunk.page_end,
                "url": source_url,
                "last_verified": last_verified_iso,
                "state": scheme.state,
                "level": scheme.level,
                "status": scheme.status,
            }
            db_chunk = SchemeChunk(
                id=chunk_id,
                scheme_id=scheme.id,
                source_document_id=source_doc.id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                page_no=chunk.page_no,
                token_count=chunk.token_count,
                metadata_json=metadata,
                embedding=vec,
            )
            db.add(db_chunk)
            vector_records.append(
                VectorRecord(
                    chunk_id=str(chunk_id),
                    scheme_id=str(scheme.id),
                    content=chunk.content,
                    embedding=vec,
                    metadata=metadata,
                )
            )

        source_doc.content_hash = text_hash
        source_doc.ocr_confidence = ocr_conf
        source_doc.fetched_at = source_doc.fetched_at or datetime.now(UTC)
        source_doc.ingestion_status = "indexed"
        source_doc.ingestion_error = None

        if ocr_conf is not None and ocr_conf < OCR_CONFIDENCE_THRESHOLD:
            scheme.low_confidence_ocr = True
            scheme.needs_review = True

        db.flush()
        if vector_store is not None:
            vector_store.upsert(vector_records)
        db.commit()

        return IngestionResult(
            source_document_id=str(source_doc.id),
            status="indexed",
            chunks_created=len(chunks),
            ocr_confidence=ocr_conf,
        )
    except Exception as exc:
        db.rollback()
        # Persist failure status cleanly without breaking the whole reindex batch
        failed_doc = db.execute(
            select(SourceDocument).where(SourceDocument.id == source_doc.id)
        ).scalar_one_or_none()
        if failed_doc is not None:
            failed_doc.ingestion_status = "failed"
            failed_doc.ingestion_error = str(exc)[:1000]
            db.commit()
        logger.warning("Ingestion failed for source_document=%s: %s", source_doc.id, exc)
        return IngestionResult(
            source_document_id=str(source_doc.id),
            status="failed",
            error=str(exc),
        )


def reindex_schemes(
    db: Session,
    *,
    embedder: EmbeddingProvider,
    vector_store: VectorStore | None = None,
    scheme_id: uuid.UUID | None = None,
    force: bool = False,
    http_client: httpx.Client | None = None,
    ocr_provider: OcrProvider | None = None,
) -> dict[str, int | list[dict[str, str]]]:
    """Reindex pending or all source documents across schemes."""
    stmt = select(SourceDocument)
    if scheme_id is not None:
        stmt = stmt.where(SourceDocument.scheme_id == scheme_id)
    docs = list(db.execute(stmt).scalars().all())

    indexed = 0
    skipped = 0
    failed = 0
    chunks_created = 0
    failures: list[dict[str, str]] = []

    for doc in docs:
        res = ingest_source_document(
            db,
            doc,
            embedder=embedder,
            vector_store=vector_store,
            http_client=http_client,
            ocr_provider=ocr_provider,
            force=force,
        )
        if res.status == "indexed":
            indexed += 1
            chunks_created += res.chunks_created
        elif res.status == "skipped":
            skipped += 1
        else:
            failed += 1
            failures.append(
                {
                    "source_document_id": res.source_document_id,
                    "error": res.error or "Unknown ingestion error",
                }
            )

    return {
        "processed": len(docs),
        "indexed": indexed,
        "skipped": skipped,
        "failed": failed,
        "chunks_created": chunks_created,
        "failures": failures,
    }
