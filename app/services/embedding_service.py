"""Embedding generation service with OpenAI text-embedding-3-small and deterministic local fallback."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

LOCAL_EMBEDDING_DIM = 384

# Lightweight domain synonym folding so local deterministic fallback matches common paraphrases
_SYNONYMS: dict[str, str] = {
    "invoice": "billing",
    "invoices": "billing",
    "charge": "billing",
    "charged": "billing",
    "charges": "billing",
    "payment": "billing",
    "payments": "billing",
    "subscription": "plan",
    "subscriptions": "plan",
    "refund": "refund",
    "refunds": "refund",
    "reimburse": "refund",
    "login": "signin",
    "signin": "signin",
    "password": "password",
    "reset": "reset",
    "mfa": "2fa",
    "totp": "2fa",
    "authenticator": "2fa",
    "otp": "2fa",
    "sso": "sso",
    "saml": "sso",
    "oidc": "sso",
    "locked": "lockout",
    "lockout": "lockout",
    "suspended": "lockout",
    "webhook": "webhook",
    "webhooks": "webhook",
    "api": "api",
    "token": "apikey",
    "apikey": "apikey",
    "ratelimit": "ratelimit",
    "429": "ratelimit",
    "500": "outage",
    "crash": "crash",
    "crashing": "crash",
    "bug": "bug",
    "defect": "bug",
    "export": "export",
    "csv": "export",
    "audit": "audit",
    "gdpr": "privacy",
    "hipaa": "compliance",
    "soc2": "compliance",
    "sla": "sla",
    "uptime": "sla",
    "upgrade": "plan",
    "downgrade": "plan",
    "seat": "seats",
    "seats": "seats",
    "cancel": "cancellation",
    "cancellation": "cancellation",
    "delete": "deletion",
    "breach": "security",
    "compromised": "security",
    "phishing": "security",
}

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "your", "have",
    "will", "are", "was", "were", "can", "not", "but", "our", "all",
    "any", "has", "had", "you", "they", "them", "been", "into", "more",
    "about", "what", "when", "where", "which", "how", "who", "would",
    "could", "should", "also", "just", "please", "help", "need", "my",
    "our", "their", "its", "hi", "hello", "hey", "thanks", "thank",
}


def _extract_features(text: str) -> Counter[str]:
    lowered = (text or "").lower()
    raw_tokens = re.findall(r"[a-z0-9][a-z0-9_-]{1,}", lowered)
    tokens: list[str] = []
    for tok in raw_tokens:
        if tok in _STOPWORDS or len(tok) < 2:
            continue
        canonical = _SYNONYMS.get(tok, tok)
        tokens.append(canonical)
        # Mild stemming for plurals / -ing / -ed
        if len(canonical) > 5 and canonical.endswith("ing"):
            tokens.append(canonical[:-3])
        elif len(canonical) > 4 and canonical.endswith("ed"):
            tokens.append(canonical[:-2])
        elif len(canonical) > 4 and canonical.endswith("s"):
            tokens.append(canonical[:-1])

    feats: Counter[str] = Counter()
    for t in tokens:
        feats[f"w:{t}"] += 2.0
    # Word bigrams capture phrases like "rate limit" or "two factor"
    for i in range(len(tokens) - 1):
        feats[f"b:{tokens[i]}_{tokens[i + 1]}"] += 1.4
    # Character 4-grams help with typos and morphological variants
    compact = " ".join(tokens)
    for i in range(max(0, len(compact) - 3)):
        gram = compact[i : i + 4]
        if " " not in gram:
            feats[f"c:{gram}"] += 0.3
    return feats


def local_deterministic_embedding(text: str, dim: int = LOCAL_EMBEDDING_DIM) -> list[float]:
    """Produce a deterministic L2-normalized feature-hashed embedding vector."""
    vec = [0.0] * dim
    feats = _extract_features(text)
    if not feats:
        return vec

    for feat, weight in feats.items():
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little")
        idx = val % dim
        sign = 1.0 if ((val >> 32) & 1) == 0 else -1.0
        vec[idx] += sign * (1.0 + math.log1p(weight))

    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        inv = 1.0 / norm
        vec = [round(x * inv, 6) for x in vec]
    return vec


class EmbeddingService:
    """Generates vector embeddings via OpenAI or deterministic local fallback."""

    def __init__(self) -> None:
        self._client = None

    @property
    def active_mode(self) -> str:
        return "openai" if get_settings().openai_enabled else "local_deterministic"

    def _get_openai_client(self):
        if self._client is None:
            from openai import OpenAI

            settings = get_settings()
            self._client = OpenAI(
                api_key=settings.openai_api_key,
                timeout=settings.openai_timeout_seconds,
                max_retries=settings.openai_max_retries,
            )
        return self._client

    def embed_texts(self, texts: list[str]) -> tuple[list[list[float]], str]:
        """Embed a batch of texts, returning (vectors, embedding_mode)."""
        if not texts:
            return [], self.active_mode

        settings = get_settings()
        if settings.openai_enabled:
            try:
                client = self._get_openai_client()
                response = client.embeddings.create(
                    model=settings.openai_embedding_model,
                    input=texts,
                )
                ordered = sorted(response.data, key=lambda item: item.index)
                return [item.embedding for item in ordered], "openai"
            except Exception as exc:
                logger.warning(
                    "OpenAI embedding call failed; falling back to local deterministic embeddings",
                    extra={"structured": {"error": str(exc)[:200]}},
                )

        vectors = [local_deterministic_embedding(t) for t in texts]
        return vectors, "local_deterministic"

    def embed_query(self, query: str) -> tuple[list[float], str]:
        vectors, mode = self.embed_texts([query])
        return (vectors[0] if vectors else [0.0] * LOCAL_EMBEDDING_DIM), mode


embedding_service = EmbeddingService()
