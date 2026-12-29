"""Document ingestion, extraction, chunking, indexing, search, and lifecycle management."""

from __future__ import annotations

import io
import uuid
from pathlib import Path
from typing import Optional

from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, FileValidationError, NotFoundError
from app.core.logging import get_logger
from app.db.base import utc_now
from app.models import Agent, DocumentChunkMetadata, KnowledgeDocument
from app.schemas.knowledge import KnowledgeSearchResult
from app.services.audit_service import record_audit
from app.services.embedding_service import embedding_service
from app.services.vector_store import vector_store
from app.utils.text_utils import chunk_pages, clean_text, compute_sha256, tokenize_keywords
from app.utils.validators import validate_upload_file

logger = get_logger(__name__)


def extract_document_pages(file_type: str, content: bytes) -> list[tuple[int | None, str]]:
    """Extract text split into (page_number, text) tuples for PDF, TXT, or MD files."""
    if file_type == "pdf":
        try:
            reader = PdfReader(io.BytesIO(content))
            pages: list[tuple[int | None, str]] = []
            for idx, page in enumerate(reader.pages, start=1):
                extracted = page.extract_text() or ""
                cleaned = clean_text(extracted)
                if cleaned:
                    pages.append((idx, cleaned))
            if not pages:
                raise FileValidationError("PDF contains no extractable text.")
            return pages
        except FileValidationError:
            raise
        except Exception as exc:
            raise FileValidationError(f"Failed to parse PDF document: {exc}") from exc

    if file_type in {"txt", "md"}:
        try:
            decoded = content.decode("utf-8")
        except UnicodeDecodeError:
            decoded = content.decode("latin-1", errors="replace")
        cleaned = clean_text(decoded)
        if not cleaned:
            raise FileValidationError("Document contains no readable text.")
        return [(1, cleaned)]

    raise FileValidationError(f"Unsupported file type: {file_type}")


def _infer_title(filename: str, fallback_title: Optional[str]) -> str:
    if fallback_title and fallback_title.strip():
        return fallback_title.strip()[:255]
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    return stem.title()[:255] or filename


def ingest_document(
    db: Session,
    *,
    filename: str,
    content: bytes,
    title: Optional[str] = None,
    category: str = "General",
    source: str = "upload",
    uploaded_by: Optional[Agent] = None,
    is_demo: bool = False,
    allow_duplicate_skip: bool = False,
) -> tuple[KnowledgeDocument, bool]:
    """Validate, extract, chunk, embed, and index a document. Returns (doc, was_skipped)."""
    settings = get_settings()
    safe_name, file_type = validate_upload_file(filename, content, settings.max_upload_size_bytes)
    content_hash = compute_sha256(content)

    existing = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.content_hash == content_hash))
    if existing:
        if allow_duplicate_skip:
            return existing, True
        raise ConflictError(
            f"Duplicate document detected. Content matches existing document '{existing.title}' (ID {existing.id})."
        )

    pages = extract_document_pages(file_type, content)
    text_chunks = chunk_pages(
        pages,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    if not text_chunks:
        raise FileValidationError("Document produced zero indexable text chunks.")

    # Save raw file safely inside uploads_dir
    doc_uid = f"doc_{uuid.uuid4().hex[:12]}"
    upload_path = Path(settings.uploads_dir) / f"{doc_uid}_{safe_name}"
    upload_path.parent.mkdir(parents=True, exist_ok=True)
    upload_path.write_bytes(content)

    doc_title = _infer_title(safe_name, title)
    upload_timestamp = utc_now().isoformat()

    doc = KnowledgeDocument(
        doc_uid=doc_uid,
        title=doc_title,
        filename=safe_name,
        file_type=file_type,
        content_hash=content_hash,
        file_size_bytes=len(content),
        source=source,
        category=category,
        page_count=len(pages),
        chunk_count=len(text_chunks),
        status="indexing",
        embedding_mode=embedding_service.active_mode,
        stored_path=str(upload_path),
        uploaded_by_agent_id=uploaded_by.id if uploaded_by else None,
        is_demo=is_demo,
    )
    db.add(doc)
    db.flush()

    try:
        chunk_contents = [c.content for c in text_chunks]
        embeddings, emb_mode = embedding_service.embed_texts(chunk_contents)

        chunk_ids: list[str] = []
        metadatas: list[dict] = []
        for c in text_chunks:
            cid = f"{doc_uid}_c{c.index:04d}"
            chunk_ids.append(cid)
            meta = {
                "document_id": doc.id,
                "doc_uid": doc_uid,
                "document_title": doc_title,
                "filename": safe_name,
                "category": category,
                "source": source,
                "page_number": c.page_number if c.page_number is not None else 1,
                "chunk_id": cid,
                "chunk_index": c.index,
                "upload_timestamp": upload_timestamp,
                "embedding_mode": emb_mode,
            }
            metadatas.append(meta)
            db.add(
                DocumentChunkMetadata(
                    document_id=doc.id,
                    chunk_id=cid,
                    chunk_index=c.index,
                    page_number=c.page_number,
                    content=c.content,
                    content_preview=c.content[:295],
                    token_estimate=c.token_estimate,
                    char_count=c.char_count,
                    metadata_json=meta,
                    embedding_mode=emb_mode,
                )
            )

        vector_store.upsert_chunks(
            chunk_ids=chunk_ids,
            contents=chunk_contents,
            embeddings=embeddings,
            metadatas=metadatas,
            embedding_mode=emb_mode,
        )

        doc.status = "indexed"
        doc.embedding_mode = emb_mode
        doc.error_message = None

        record_audit(
            db,
            entity_type="knowledge_document",
            entity_id=doc.id,
            action="document_indexed",
            actor_type="agent" if uploaded_by else "system",
            actor_id=uploaded_by.id if uploaded_by else None,
            actor_email=uploaded_by.email if uploaded_by else None,
            details={
                "filename": safe_name,
                "chunks": len(text_chunks),
                "embedding_mode": emb_mode,
                "category": category,
            },
        )
        db.commit()
        db.refresh(doc)
        return doc, False
    except Exception as exc:
        doc.status = "failed"
        doc.error_message = str(exc)[:1000]
        vector_store.delete_document(doc.id)
        db.commit()
        logger.error("Document indexing failed", extra={"structured": {"doc_id": doc.id, "error": str(exc)[:200]}})
        raise


def reindex_document(db: Session, document_id: int, actor: Optional[Agent] = None) -> KnowledgeDocument:
    """Re-extract (or re-chunk stored text) and re-embed a document into ChromaDB."""
    doc = db.get(KnowledgeDocument, document_id)
    if not doc:
        raise NotFoundError(f"Knowledge document {document_id} not found.")

    settings = get_settings()
    vector_store.delete_document(doc.id)
    for chunk in list(doc.chunks):
        db.delete(chunk)
    db.flush()

    if doc.stored_path and Path(doc.stored_path).exists():
        content = Path(doc.stored_path).read_bytes()
        pages = extract_document_pages(doc.file_type, content)
    else:
        raise NotFoundError("Original stored file not available for re-indexing.")

    text_chunks = chunk_pages(pages, chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap)
    chunk_contents = [c.content for c in text_chunks]
    embeddings, emb_mode = embedding_service.embed_texts(chunk_contents)

    upload_timestamp = utc_now().isoformat()
    chunk_ids: list[str] = []
    metadatas: list[dict] = []
    for c in text_chunks:
        cid = f"{doc.doc_uid}_c{c.index:04d}"
        chunk_ids.append(cid)
        meta = {
            "document_id": doc.id,
            "doc_uid": doc.doc_uid,
            "document_title": doc.title,
            "filename": doc.filename,
            "category": doc.category,
            "source": doc.source,
            "page_number": c.page_number if c.page_number is not None else 1,
            "chunk_id": cid,
            "chunk_index": c.index,
            "upload_timestamp": upload_timestamp,
            "embedding_mode": emb_mode,
        }
        metadatas.append(meta)
        db.add(
            DocumentChunkMetadata(
                document_id=doc.id,
                chunk_id=cid,
                chunk_index=c.index,
                page_number=c.page_number,
                content=c.content,
                content_preview=c.content[:295],
                token_estimate=c.token_estimate,
                char_count=c.char_count,
                metadata_json=meta,
                embedding_mode=emb_mode,
            )
        )

    vector_store.upsert_chunks(
        chunk_ids=chunk_ids,
        contents=chunk_contents,
        embeddings=embeddings,
        metadatas=metadatas,
        embedding_mode=emb_mode,
    )
    doc.page_count = len(pages)
    doc.chunk_count = len(text_chunks)
    doc.embedding_mode = emb_mode
    doc.status = "indexed"
    doc.error_message = None

    record_audit(
        db,
        entity_type="knowledge_document",
        entity_id=doc.id,
        action="document_reindexed",
        actor_type="agent" if actor else "system",
        actor_id=actor.id if actor else None,
        actor_email=actor.email if actor else None,
        details={"chunks": len(text_chunks), "embedding_mode": emb_mode},
    )
    db.commit()
    db.refresh(doc)
    return doc


def delete_document(db: Session, document_id: int, actor: Optional[Agent] = None) -> None:
    """Remove a document from ChromaDB, SQLite/PostgreSQL, and local upload storage."""
    doc = db.get(KnowledgeDocument, document_id)
    if not doc:
        raise NotFoundError(f"Knowledge document {document_id} not found.")

    vector_store.delete_document(doc.id)
    stored_path = doc.stored_path
    title = doc.title

    record_audit(
        db,
        entity_type="knowledge_document",
        entity_id=doc.id,
        action="document_deleted",
        actor_type="agent" if actor else "system",
        actor_id=actor.id if actor else None,
        actor_email=actor.email if actor else None,
        details={"title": title, "filename": doc.filename},
    )
    db.delete(doc)
    db.commit()

    if stored_path and Path(stored_path).exists():
        try:
            Path(stored_path).unlink()
        except OSError:
            pass


def search_knowledge(
    db: Session,
    *,
    query: str,
    top_k: int = 4,
    category: Optional[str] = None,
    min_score: Optional[float] = None,
) -> tuple[list[KnowledgeSearchResult], str]:
    """Perform semantic vector search with lexical hybrid boost for offline precision."""
    query_vec, emb_mode = embedding_service.embed_query(query)
    # Retrieve slightly larger pool when using local fallback so keyword tie-breaking is sharp
    candidate_k = top_k if emb_mode == "openai" else max(top_k * 3, 12)
    matches = vector_store.query(
        query_embedding=query_vec,
        embedding_mode=emb_mode,
        top_k=candidate_k,
        category=category,
    )

    q_tokens = tokenize_keywords(query)
    results: list[KnowledgeSearchResult] = []
    for match in matches:
        score = match.relevance_score
        if emb_mode == "local_deterministic" and q_tokens:
            doc_tokens = tokenize_keywords(f"{match.metadata.get('document_title', '')} {match.content}")
            overlap_count = len(q_tokens & doc_tokens)
            overlap_ratio = overlap_count / max(1, len(q_tokens))
            # Scale cosine signal + token recall so strong documented hits reach ~0.72-0.90
            # while unrelated missing-knowledge queries remain <0.25.
            scaled_cosine = min(1.0, max(0.0, score) * 1.45)
            lexical_signal = min(1.0, overlap_ratio * 1.25)
            if overlap_count >= 2:
                score = round(min(0.95, 0.42 * scaled_cosine + 0.58 * lexical_signal + 0.12), 4)
            elif overlap_count == 1:
                score = round(min(0.55, 0.50 * scaled_cosine + 0.50 * lexical_signal), 4)
            else:
                score = round(min(0.22, score * 0.65), 4)

        if min_score is not None and score < min_score:
            continue

        meta = match.metadata
        results.append(
            KnowledgeSearchResult(
                chunk_id=match.chunk_id,
                document_id=int(meta.get("document_id", 0)),
                doc_uid=str(meta.get("doc_uid", "")),
                document_title=str(meta.get("document_title", "Untitled Document")),
                filename=str(meta.get("filename", "")),
                category=str(meta.get("category", "General")),
                source=str(meta.get("source", "upload")),
                page_number=int(meta["page_number"]) if meta.get("page_number") is not None else None,
                relevance_score=score,
                content=match.content,
                embedding_mode=emb_mode,
            )
        )

    results.sort(key=lambda r: r.relevance_score, reverse=True)
    return results[:top_k], emb_mode


def seed_sample_documents(db: Session, actor: Optional[Agent] = None) -> tuple[list[KnowledgeDocument], int, list[str]]:
    """Index all sample PDF/TXT/MD documents inside data/documents idempotently."""
    settings = get_settings()
    docs_dir = Path(settings.sample_documents_dir)
    if not docs_dir.exists():
        return [], 0, [f"Sample documents directory not found: {docs_dir}"]

    category_map = {
        "billing": "Billing",
        "refund": "Billing",
        "sso": "Account Access",
        "access": "Account Access",
        "mfa": "Account Access",
        "api": "Technical Support",
        "webhook": "Technical Support",
        "troubleshoot": "Technical Support",
        "security": "Account Access",
        "compliance": "General",
        "sla": "Product Inquiry",
        "pricing": "Product Inquiry",
        "bug": "Bug Report",
        "release": "Bug Report",
    }

    seeded: list[KnowledgeDocument] = []
    skipped = 0
    errors: list[str] = []

    for path in sorted(docs_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".pdf", ".txt", ".md"}:
            continue
        lower_name = path.name.lower()
        inferred_category = "General"
        for kw, cat in category_map.items():
            if kw in lower_name:
                inferred_category = cat
                break
        try:
            doc, was_skipped = ingest_document(
                db,
                filename=path.name,
                content=path.read_bytes(),
                category=inferred_category,
                source="sample_knowledge_base",
                uploaded_by=actor,
                is_demo=True,
                allow_duplicate_skip=True,
            )
            if was_skipped:
                skipped += 1
            else:
                seeded.append(doc)
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")

    return seeded, skipped, errors
