"""ChromaDB vector store wrapper with cosine similarity and mode-isolated collections."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Disable Chroma telemetry in all environments
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")


@dataclass
class VectorMatch:
    chunk_id: str
    content: str
    metadata: dict[str, Any]
    relevance_score: float


class VectorStoreService:
    """Manages persistent ChromaDB collections using cosine similarity."""

    def __init__(self) -> None:
        self._client: Optional[chromadb.PersistentClient] = None
        self._persist_dir: Optional[str] = None

    def _get_client(self) -> chromadb.PersistentClient:
        settings = get_settings()
        target_dir = os.path.abspath(settings.chroma_persist_directory)
        if self._client is None or self._persist_dir != target_dir:
            os.makedirs(target_dir, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=target_dir,
                settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
            )
            self._persist_dir = target_dir
        return self._client

    def reset_client(self) -> None:
        """Reset cached client (useful when test fixtures swap persist dirs)."""
        self._client = None
        self._persist_dir = None

    def _collection_name(self, embedding_mode: str) -> str:
        base = get_settings().chroma_collection_name
        suffix = "openai" if embedding_mode == "openai" else "local"
        return f"{base}_{suffix}"

    def _get_collection(self, embedding_mode: str):
        client = self._get_client()
        name = self._collection_name(embedding_mode)
        return client.get_or_create_collection(
            name=name,
            metadata={"hnsw:space": "cosine", "embedding_mode": embedding_mode},
        )

    def upsert_chunks(
        self,
        *,
        chunk_ids: list[str],
        contents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict[str, Any]],
        embedding_mode: str,
    ) -> None:
        if not chunk_ids:
            return
        collection = self._get_collection(embedding_mode)
        sanitized_meta = []
        for meta in metadatas:
            clean_meta: dict[str, Any] = {}
            for k, v in meta.items():
                if v is None:
                    continue
                if isinstance(v, (str, int, float, bool)):
                    clean_meta[k] = v
                else:
                    clean_meta[k] = str(v)
            sanitized_meta.append(clean_meta)

        collection.upsert(
            ids=chunk_ids,
            documents=contents,
            embeddings=embeddings,
            metadatas=sanitized_meta,
        )

    def query(
        self,
        *,
        query_embedding: list[float],
        embedding_mode: str,
        top_k: int = 4,
        category: Optional[str] = None,
    ) -> list[VectorMatch]:
        collection = self._get_collection(embedding_mode)
        count = collection.count()
        if count == 0:
            return []

        n_results = min(top_k, count)
        where_filter = {"category": category} if category else None
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        ids = (results.get("ids") or [[]])[0]
        docs = (results.get("documents") or [[]])[0]
        metas = (results.get("metadatas") or [[]])[0]
        dists = (results.get("distances") or [[]])[0]

        matches: list[VectorMatch] = []
        for cid, doc, meta, dist in zip(ids, docs, metas, dists):
            # Chroma cosine space returns distance in [0, 2]; convert to similarity in [0, 1]
            sim = max(0.0, min(1.0, 1.0 - float(dist)))
            matches.append(
                VectorMatch(
                    chunk_id=cid,
                    content=doc or "",
                    metadata=meta or {},
                    relevance_score=round(sim, 4),
                )
            )
        matches.sort(key=lambda m: m.relevance_score, reverse=True)
        return matches

    def delete_document(self, document_id: int) -> None:
        """Delete all vector chunks belonging to document_id across both mode collections."""
        for mode in ("openai", "local_deterministic"):
            try:
                collection = self._get_collection(mode)
                collection.delete(where={"document_id": document_id})
            except Exception as exc:
                logger.warning(
                    "Error deleting chunks from ChromaDB collection",
                    extra={"structured": {"mode": mode, "document_id": document_id, "error": str(exc)[:200]}},
                )

    def collection_count(self, embedding_mode: str) -> int:
        try:
            return int(self._get_collection(embedding_mode).count())
        except Exception:
            return 0


vector_store = VectorStoreService()
