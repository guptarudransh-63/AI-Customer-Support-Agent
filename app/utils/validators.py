"""File upload validation and safe filename sanitization utilities."""

from __future__ import annotations

import os
import re
from pathlib import Path

from app.core.exceptions import FileValidationError

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}


def sanitize_filename(filename: str) -> str:
    """Strip path traversal components and restrict filename characters."""
    base = os.path.basename((filename or "").strip())
    base = re.sub(r"[^a-zA-Z0-9._-]", "_", base)
    if not base or base in {".", ".."}:
        raise FileValidationError("Invalid filename.")
    return base[:180]


def validate_upload_file(filename: str, content: bytes, max_size_bytes: int) -> tuple[str, str]:
    """Validate uploaded document extension, magic bytes (for PDF), and size."""
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise FileValidationError(
            f"Unsupported file type '{ext or 'none'}'. Allowed: PDF, TXT, Markdown (.md)."
        )
    if not content:
        raise FileValidationError("Uploaded file is empty.")
    if len(content) > max_size_bytes:
        limit_mb = max_size_bytes / (1024 * 1024)
        raise FileValidationError(f"File exceeds maximum allowed size of {limit_mb:.1f} MB.")
    if ext == ".pdf" and not content.lstrip()[:5].startswith(b"%PDF-"):
        raise FileValidationError("Uploaded file does not have a valid PDF header.")
    return safe_name, ext.lstrip(".")
