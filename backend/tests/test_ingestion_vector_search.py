"""Unit and integration tests for Phase 3: Ingestion, embeddings, vector stores, and hybrid retrieval."""

from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Scheme, SchemeChunk, SourceDocument, User, UserRole
from app.services.cache_service import CacheService
from ingestion.chunker import chunk_pages
from ingestion.extractors import ExtractedPage, OcrProvider, extract_html_text
from ingestion.pipeline import ingest_source_document, reindex_schemes
from ml.embeddings import EmbeddingUnavailableError, HashingMultilingualEmbedder
from ml.retrieval import ChunkCandidate, hybrid_retrieve_schemes
from ml.vector_store import ChromaVectorStore, FAISSVectorStore, VectorRecord, build_vector_store


class _LowConfidenceMockOcr(OcrProvider):
    def ocr_pdf_page(self, file_path: Path, page_index: int) -> tuple[str, float]:
        return "Scanned text about Punjab dairy subsidy loan scheme.", 0.52


class _BrokenEmbedder(HashingMultilingualEmbedder):
    def embed_query(self, text: str) -> list[float]:
        raise EmbeddingUnavailableError("Simulated embedding outage")


def _make_admin_headers(client: TestClient, db_session: Session) -> dict[str, str]:
    admin = User(
        email="ingest_admin@example.com",
        full_name="Ingest Admin",
        password_hash=hash_password("StrongPass@123"),
        role=UserRole.ADMIN.value,
        consent_at=datetime.now(UTC),
    )
    db_session.add(admin)
    db_session.commit()
    res = client.post(
        "/api/v1/auth/login",
        json={"identifier": "ingest_admin@example.com", "password": "StrongPass@123"},
    )
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_chunker_token_window_overlap_and_page_tracking() -> None:
    pages = [
        ExtractedPage(page_no=1, text=" ".join(f"p1w{i}" for i in range(450))),
        ExtractedPage(page_no=2, text=" ".join(f"p2w{i}" for i in range(450))),
    ]
    chunks = chunk_pages(pages, target_tokens=400, min_tokens=300, max_tokens=500, overlap_tokens=50)
    assert len(chunks) >= 2
    assert chunks[0].page_no == 1
    assert 300 <= chunks[0].token_count <= 500
    assert chunks[1].page_end == 2
    # Verify 50-token overlap between chunk 0 tail and chunk 1 head
    tail_0 = chunks[0].content.split()[-50:]
    head_1 = chunks[1].content.split()[:50]
    assert tail_0 == head_1

    short = chunk_pages([ExtractedPage(page_no=1, text="short scheme note")])
    assert len(short) == 1
    assert short[0].token_count == 3


def test_html_extractor_strips_scripts_and_nav() -> None:
    html = """
    <html><body>
      <nav>Home | Login</nav>
      <script>alert('xss')</script>
      <main><h1>PMEGP Margin Money</h1><p>Manufacturing and service enterprises.</p></main>
      <footer>Copyright Gov</footer>
    </body></html>
    """
    pages = extract_html_text(html)
    assert len(pages) == 1
    assert "PMEGP Margin Money" in pages[0].text
    assert "alert" not in pages[0].text
    assert "Home | Login" not in pages[0].text


def test_swappable_vector_stores_faiss_and_chroma() -> None:
    embedder = HashingMultilingualEmbedder(dim=384)
    p1 = "Punjab food processing subsidy for women micro entrepreneurs"
    p2 = "Central artisan tool kit financial grant Vishwakarma"
    vecs = embedder.embed_passages([p1, p2])

    records = [
        VectorRecord(
            chunk_id="c1",
            scheme_id="s1",
            content=p1,
            embedding=vecs[0],
            metadata={"state": "Punjab", "level": "state", "status": "active"},
        ),
        VectorRecord(
            chunk_id="c2",
            scheme_id="s2",
            content=p2,
            embedding=vecs[1],
            metadata={"state": None, "level": "central", "status": "active"},
        ),
    ]

    for store in (FAISSVectorStore(dim=384), ChromaVectorStore()):
        store.upsert(records)
        q = embedder.embed_query("Punjab women food processing subsidy")
        hits = store.search(q, top_k=5, filters={"state": "Punjab", "status": "active"})
        assert len(hits) == 2
        assert hits[0].scheme_id == "s1"

        central_only = store.search(q, top_k=5, filters={"level": "central", "status": "active"})
        assert [h.scheme_id for h in central_only] == ["s2"]

        store.delete_by_scheme("s1")
        after_del = store.search(q, top_k=5, filters={"status": "active"})
        assert [h.scheme_id for h in after_del] == ["s2"]


def test_pdf_ocr_fallback_flags_low_confidence_and_idempotency(
    db_session: Session,
    tmp_path: Path,
) -> None:
    scheme = Scheme(
        code="PB_DAIRY",
        name="Punjab Dairy Entrepreneurship Support",
        level="state",
        state="Punjab",
        status="active",
        official_url="https://example.gov.in/pb-dairy",
    )
    db_session.add(scheme)
    db_session.flush()

    # Blank PDF triggers OCR fallback
    pdf_path = tmp_path / "scanned.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with pdf_path.open("wb") as f:
        writer.write(f)

    src = SourceDocument(
        scheme_id=scheme.id,
        title="Scanned Dairy Circular",
        source_type="pdf",
        file_path=str(pdf_path),
        ingestion_status="pending",
    )
    db_session.add(src)
    db_session.commit()

    embedder = HashingMultilingualEmbedder(dim=384)
    vstore = build_vector_store("pgvector", db=db_session)

    first = ingest_source_document(
        db_session,
        src,
        embedder=embedder,
        vector_store=vstore,
        ocr_provider=_LowConfidenceMockOcr(),
    )
    assert first.status == "indexed"
    assert first.chunks_created == 1
    assert first.ocr_confidence == 0.52

    db_session.refresh(scheme)
    assert scheme.low_confidence_ocr is True
    assert scheme.needs_review is True

    # Re-running without changes skips cleanly (idempotent)
    second = ingest_source_document(
        db_session,
        src,
        embedder=embedder,
        vector_store=vstore,
        ocr_provider=_LowConfidenceMockOcr(),
    )
    assert second.status == "skipped"


def test_hybrid_retrieval_multilingual_and_fault_degradation() -> None:
    embedder = HashingMultilingualEmbedder(dim=384)
    chunks = [
        ChunkCandidate(
            chunk_id="1",
            scheme_id="s_textile",
            content="Punjab textile weaving micro unit loan and capital subsidy for women entrepreneurs.",
            metadata={"state": "Punjab", "level": "state", "status": "active", "page": 1},
        ),
        ChunkCandidate(
            chunk_id="2",
            scheme_id="s_artisan",
            content="विश्वकर्मा कारीगर योजना हस्तशिल्प प्रशिक्षण और टूलकिट सहायता।",
            metadata={"state": None, "level": "central", "status": "active", "page": 1},
        ),
    ]
    vstore = FAISSVectorStore(dim=384)
    vecs = embedder.embed_passages([c.content for c in chunks])
    vstore.upsert(
        [
            VectorRecord(
                chunk_id=c.chunk_id,
                scheme_id=c.scheme_id,
                content=c.content,
                embedding=v,
                metadata=c.metadata,
            )
            for c, v in zip(chunks, vecs, strict=False)
        ]
    )

    hits, degraded = hybrid_retrieve_schemes(
        "कारीगर हस्तशिल्प टूलकिट",
        embedder=embedder,
        vector_store=vstore,
        bm25_corpus=chunks,
        filters={"status": "active"},
        enable_bm25=True,
    )
    assert degraded is False
    assert "s_artisan" in hits
    assert hits["s_artisan"].semantic_score > 0

    # Fault injection: broken embedder falls back to BM25 cleanly with degraded=True
    degraded_hits, degraded_flag = hybrid_retrieve_schemes(
        "Punjab textile subsidy",
        embedder=_BrokenEmbedder(dim=384),
        vector_store=vstore,
        bm25_corpus=chunks,
        filters={"status": "active"},
        enable_bm25=True,
    )
    assert degraded_flag is True
    assert "s_textile" in degraded_hits


def test_reindex_and_semantic_search_endpoints_exclude_inactive_schemes(
    client: TestClient,
    db_session: Session,
) -> None:
    headers = _make_admin_headers(client, db_session)

    active_scheme = client.post(
        "/api/v1/admin/schemes",
        headers=headers,
        json={
            "code": "ACTIVE_FOOD",
            "name": "Food Processing Support",
            "level": "state",
            "state": "Punjab",
            "official_url": "https://gov.in/food",
        },
    ).json()
    inactive_scheme = client.post(
        "/api/v1/admin/schemes",
        headers=headers,
        json={
            "code": "INACTIVE_FOOD",
            "name": "Old Closed Food Scheme",
            "level": "state",
            "state": "Punjab",
            "status": "inactive",
            "official_url": "https://gov.in/old-food",
        },
    ).json()

    # Attach HTML sources and missing-file broken source to test partial batch resilience
    s1 = SourceDocument(
        scheme_id=Scheme.__table__.c.id.type.python_type(active_scheme["id"]),
        title="Food Guidelines",
        source_type="html",
        source_url="https://mock.gov.in/food.html",
        ingestion_status="pending",
    )
    s2 = SourceDocument(
        scheme_id=Scheme.__table__.c.id.type.python_type(inactive_scheme["id"]),
        title="Old Food Guidelines",
        source_type="html",
        source_url="https://mock.gov.in/old.html",
        ingestion_status="pending",
    )
    s_bad = SourceDocument(
        scheme_id=Scheme.__table__.c.id.type.python_type(active_scheme["id"]),
        title="Missing PDF",
        source_type="pdf",
        file_path="/nonexistent/missing.pdf",
        ingestion_status="pending",
    )
    db_session.add_all([s1, s2, s_bad])
    db_session.commit()

    def _mock_http(request: httpx.Request) -> httpx.Response:
        if "old" in str(request.url):
            return httpx.Response(200, text="<p>Old food processing bakery subsidy scheme.</p>")
        return httpx.Response(200, text="<p>Punjab food processing bakery cold storage loan subsidy.</p>")

    embedder = HashingMultilingualEmbedder(dim=384)
    vstore = build_vector_store("pgvector", db=db_session)
    with httpx.Client(transport=httpx.MockTransport(_mock_http)) as http_client:
        summary = reindex_schemes(
            db_session,
            embedder=embedder,
            vector_store=vstore,
            http_client=http_client,
        )

    assert summary["processed"] == 3
    assert summary["indexed"] == 2
    assert summary["failed"] == 1
    assert len(db_session.execute(select(SchemeChunk)).scalars().all()) == 2

    # Semantic search endpoint only returns active scheme
    search_res = client.post(
        "/api/v1/schemes/search",
        json={"query": "food processing bakery subsidy", "state": "Punjab", "enable_bm25": True},
    )
    assert search_res.status_code == 200
    body = search_res.json()
    assert body["degraded"] is False
    returned_ids = [r["scheme_id"] for r in body["results"]]
    assert active_scheme["id"] in returned_ids
    assert inactive_scheme["id"] not in returned_ids

    # CacheService round-trip check
    cache = CacheService(redis_url="redis://127.0.0.1:6399/0")
    cache.set_json("test:key", {"ok": True})
    assert cache.get_json("test:key") == {"ok": True}

    # Reindex API endpoint runs cleanly
    reindex_res = client.post("/api/v1/admin/reindex", headers=headers)
    assert reindex_res.status_code == 200
