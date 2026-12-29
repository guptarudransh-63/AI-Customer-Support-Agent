"""Knowledge base document, chunk preview, and semantic search schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeDocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doc_uid: str
    title: str
    filename: str
    file_type: str
    content_hash: str
    file_size_bytes: int
    source: str
    category: str
    page_count: int
    chunk_count: int
    status: str
    error_message: Optional[str]
    embedding_mode: str
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class DocumentChunkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    chunk_id: str
    chunk_index: int
    page_number: Optional[int]
    content: str
    content_preview: str
    token_estimate: int
    char_count: int
    metadata_json: dict[str, Any]
    embedding_mode: str
    created_at: datetime


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=4, ge=1, le=20)
    category: Optional[str] = None
    min_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class KnowledgeSearchResult(BaseModel):
    chunk_id: str
    document_id: int
    doc_uid: str
    document_title: str
    filename: str
    category: str
    source: str
    page_number: Optional[int]
    relevance_score: float
    content: str
    embedding_mode: str


class KnowledgeSearchResponse(BaseModel):
    query: str
    top_k: int
    embedding_mode: str
    total_results: int
    results: list[KnowledgeSearchResult]


class SeedSamplesResponse(BaseModel):
    seeded_count: int
    skipped_count: int
    errors: list[str] = Field(default_factory=list)
    documents: list[KnowledgeDocumentRead] = Field(default_factory=list)
