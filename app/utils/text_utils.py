"""Text cleaning, normalization, token estimation, and sliding-window chunking."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass


@dataclass
class TextChunk:
    index: int
    content: str
    page_number: int | None
    char_count: int
    token_estimate: int


def clean_text(text: str) -> str:
    """Normalize line breaks, strip control chars, and collapse redundant whitespace."""
    if not text:
        return ""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 chars per token for English prose)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tokenize_keywords(text: str) -> set[str]:
    """Extract lowercase alphanumeric content tokens excluding tiny stopwords."""
    stopwords = {
        "the", "and", "for", "that", "this", "with", "from", "your", "have",
        "will", "are", "was", "were", "can", "not", "but", "our", "all",
        "any", "has", "had", "you", "they", "them", "been", "into", "more",
        "about", "what", "when", "where", "which", "how", "who", "would",
        "could", "should", "also", "just", "please", "help", "need", "issue",
        "ticket", "support",
    }
    words = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9_-]{1,}", (text or "").lower())
    return {w for w in words if len(w) > 2 and w not in stopwords}


def chunk_pages(
    pages: list[tuple[int | None, str]],
    chunk_size: int = 750,
    chunk_overlap: int = 150,
) -> list[TextChunk]:
    """Split page-tagged text into overlapping sliding-window chunks preserving boundaries."""
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    chunks: list[TextChunk] = []
    chunk_idx = 0
    step = chunk_size - chunk_overlap

    for page_num, raw_text in pages:
        cleaned = clean_text(raw_text)
        if not cleaned:
            continue

        if len(cleaned) <= chunk_size:
            chunks.append(
                TextChunk(
                    index=chunk_idx,
                    content=cleaned,
                    page_number=page_num,
                    char_count=len(cleaned),
                    token_estimate=estimate_tokens(cleaned),
                )
            )
            chunk_idx += 1
            continue

        start = 0
        text_len = len(cleaned)
        while start < text_len:
            end = min(start + chunk_size, text_len)
            # Prefer snapping to paragraph, sentence, or word boundary near end
            if end < text_len:
                window = cleaned[start:end]
                for sep in ("\n\n", "\n", ". ", " "):
                    pos = window.rfind(sep)
                    if pos > int(chunk_size * 0.55):
                        end = start + pos + len(sep)
                        break

            piece = cleaned[start:end].strip()
            if piece:
                chunks.append(
                    TextChunk(
                        index=chunk_idx,
                        content=piece,
                        page_number=page_num,
                        char_count=len(piece),
                        token_estimate=estimate_tokens(piece),
                    )
                )
                chunk_idx += 1

            if end >= text_len:
                break
            next_start = max(start + 1, end - chunk_overlap)
            if next_start <= start:
                next_start = start + step
            start = next_start

    return chunks
