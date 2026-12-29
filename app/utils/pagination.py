"""Pagination helpers shared by API routers and services."""

from __future__ import annotations

import math


def compute_pagination(total: int, page: int, page_size: int) -> dict[str, int]:
    total_pages = max(1, math.ceil(total / page_size)) if page_size > 0 else 1
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }
