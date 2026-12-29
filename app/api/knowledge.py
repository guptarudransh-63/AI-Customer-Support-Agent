"""Versioned REST API endpoints for knowledge-base ingestion, search, preview, and deletion."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_agent, require_role
from app.core.exceptions import NotFoundError
from app.core.security import AgentRole
from app.db.session import get_db
from app.models import Agent, DocumentChunkMetadata, KnowledgeDocument
from app.schemas.common import MessageResponse
from app.schemas.knowledge import (
    DocumentChunkRead,
    KnowledgeDocumentRead,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    SeedSamplesResponse,
)
from app.services import document_service

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base"])


@router.post("/upload", response_model=KnowledgeDocumentRead, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    category: str = Form(default="General"),
    source: str = Form(default="upload"),
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.AGENT)),
) -> KnowledgeDocumentRead:
    content = await file.read()
    doc, _ = document_service.ingest_document(
        db,
        filename=file.filename or "document.txt",
        content=content,
        title=title,
        category=category,
        source=source,
        uploaded_by=agent,
    )
    return KnowledgeDocumentRead.model_validate(doc)


@router.post("/seed-samples", response_model=SeedSamplesResponse)
def seed_samples_endpoint(
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.AGENT)),
) -> SeedSamplesResponse:
    seeded, skipped, errors = document_service.seed_sample_documents(db, actor=agent)
    return SeedSamplesResponse(
        seeded_count=len(seeded),
        skipped_count=skipped,
        errors=errors,
        documents=[KnowledgeDocumentRead.model_validate(d) for d in seeded],
    )


@router.post("/search", response_model=KnowledgeSearchResponse)
def search_knowledge_endpoint(
    payload: KnowledgeSearchRequest,
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> KnowledgeSearchResponse:
    results, emb_mode = document_service.search_knowledge(
        db,
        query=payload.query,
        top_k=payload.top_k,
        category=payload.category,
        min_score=payload.min_score,
    )
    return KnowledgeSearchResponse(
        query=payload.query,
        top_k=payload.top_k,
        embedding_mode=emb_mode,
        total_results=len(results),
        results=results,
    )


@router.get("/", response_model=list[KnowledgeDocumentRead])
def list_documents_endpoint(
    category: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> list[KnowledgeDocumentRead]:
    stmt = select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc())
    if category:
        stmt = stmt.where(KnowledgeDocument.category == category)
    docs = list(db.scalars(stmt).all())
    return [KnowledgeDocumentRead.model_validate(d) for d in docs]


@router.get("/{document_id}/chunks", response_model=list[DocumentChunkRead])
def list_document_chunks_endpoint(
    document_id: int,
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> list[DocumentChunkRead]:
    doc = db.get(KnowledgeDocument, document_id)
    if not doc:
        raise NotFoundError(f"Knowledge document {document_id} not found.")
    chunks = list(
        db.scalars(
            select(DocumentChunkMetadata)
            .where(DocumentChunkMetadata.document_id == document_id)
            .order_by(DocumentChunkMetadata.chunk_index)
        ).all()
    )
    return [DocumentChunkRead.model_validate(c) for c in chunks]


@router.post("/{document_id}/reindex", response_model=KnowledgeDocumentRead)
def reindex_document_endpoint(
    document_id: int,
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.AGENT)),
) -> KnowledgeDocumentRead:
    doc = document_service.reindex_document(db, document_id, actor=agent)
    return KnowledgeDocumentRead.model_validate(doc)


@router.delete("/{document_id}", response_model=MessageResponse)
def delete_document_endpoint(
    document_id: int,
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.LEAD)),
) -> MessageResponse:
    document_service.delete_document(db, document_id, actor=agent)
    return MessageResponse(message=f"Knowledge document {document_id} and associated vector chunks deleted.")
