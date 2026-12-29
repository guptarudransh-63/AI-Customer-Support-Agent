"""Tests for document extraction, chunking, embeddings, ChromaDB indexing, retrieval, and deletion."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.core.exceptions import ConflictError, FileValidationError
from app.services import document_service, vector_store
from app.services.embedding_service import EmbeddingService, local_deterministic_embedding
from app.utils.text_utils import chunk_pages


def test_chunk_pages_with_overlap():
    text = " ".join(f"Sentence number {i} explains webhook HMAC signatures." for i in range(60))
    chunks = chunk_pages([(1, text)], chunk_size=300, chunk_overlap=80)
    assert len(chunks) > 2
    assert all(c.page_number == 1 for c in chunks)
    # Overlap guarantees shared words across consecutive chunks
    words_0 = set(chunks[0].content.split())
    words_1 = set(chunks[1].content.split())
    assert len(words_0 & words_1) >= 3


def test_local_embedding_determinism_and_similarity():
    v1 = local_deterministic_embedding("API rate limit HTTP 429 Retry-After")
    v2 = local_deterministic_embedding("API rate limit HTTP 429 Retry-After")
    v3 = local_deterministic_embedding("quantum satellite lattice encryption hardware")
    assert v1 == v2
    sim_same = sum(a * b for a, b in zip(v1, v2))
    sim_diff = sum(a * b for a, b in zip(v1, v3))
    assert sim_same == pytest.approx(1.0, abs=1e-4)
    assert sim_diff < 0.5


def test_mocked_openai_embeddings(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-mock-valid-key-1234567890")
    from app.core.config import get_settings

    get_settings.cache_clear()
    svc = EmbeddingService()

    fake_resp = MagicMock()
    item0 = MagicMock(index=0, embedding=[0.1, 0.2, 0.3])
    fake_resp.data = [item0]
    fake_client = MagicMock()
    fake_client.embeddings.create.return_value = fake_resp

    with patch.object(svc, "_get_openai_client", return_value=fake_client):
        vecs, mode = svc.embed_texts(["test query"])

    assert mode == "openai"
    assert vecs == [[0.1, 0.2, 0.3]]
    get_settings.cache_clear()


def test_document_ingest_search_dedup_and_delete(db_session):
    md_bytes = (
        b"# Webhook Security Guide\n\n"
        b"Verify every webhook payload using the X-CloudNova-Signature-256 HMAC-SHA256 header. "
        b"Failed deliveries retry up to 6 times over 24 hours."
    )
    doc, skipped = document_service.ingest_document(
        db_session,
        filename="webhook_guide.md",
        content=md_bytes,
        title="Webhook Security Guide",
        category="Technical Support",
        source="unit_test",
    )
    assert not skipped
    assert doc.status == "indexed"
    assert doc.chunk_count >= 1
    assert vector_store.vector_store.collection_count("local_deterministic") >= 1

    # Duplicate content should raise ConflictError when allow_duplicate_skip=False
    with pytest.raises(ConflictError):
        document_service.ingest_document(
            db_session,
            filename="webhook_guide_copy.md",
            content=md_bytes,
            category="Technical Support",
        )

    # Semantic search should retrieve our indexed doc
    results, mode = document_service.search_knowledge(
        db_session,
        query="How do I verify HMAC webhook signatures?",
        top_k=3,
    )
    assert mode == "local_deterministic"
    assert len(results) >= 1
    assert results[0].document_title == "Webhook Security Guide"
    assert results[0].relevance_score > 0.35

    # Deletion must remove ChromaDB vectors too
    document_service.delete_document(db_session, doc.id)
    assert vector_store.vector_store.collection_count("local_deterministic") == 0


def test_pdf_extraction_and_validation(db_session):
    sample_pdf = Path(__file__).resolve().parent.parent / "data" / "documents" / "security_and_escalation_handbook.pdf"
    assert sample_pdf.exists()
    doc, skipped = document_service.ingest_document(
        db_session,
        filename=sample_pdf.name,
        content=sample_pdf.read_bytes(),
        category="Account Access",
    )
    assert not skipped
    assert doc.file_type == "pdf"
    assert doc.page_count == 2
    assert doc.chunk_count >= 2

    # Invalid fake PDF header must be rejected
    with pytest.raises(FileValidationError):
        document_service.ingest_document(
            db_session,
            filename="fake.pdf",
            content=b"not actually a pdf file",
        )

    # Unsupported extension must be rejected
    with pytest.raises(FileValidationError):
        document_service.ingest_document(
            db_session,
            filename="malware.exe",
            content=b"MZ",
        )
