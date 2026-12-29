"""HTTP API client wrapping the FastAPI /api/v1 endpoints."""

from __future__ import annotations

from typing import Any, Optional

import requests


class ApiClientError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class SupportApiClient:
    """Thin client connecting Streamlit strictly to the FastAPI backend."""

    def __init__(self, base_url: str, token: Optional[str] = None, timeout: int = 30) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(self, method: str, path: str, **kwargs) -> Any:
        url = f"{self.base_url}{path}"
        headers = self._headers()
        if "headers" in kwargs:
            headers.update(kwargs.pop("headers"))
        try:
            resp = requests.request(method, url, headers=headers, timeout=self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise ApiClientError(f"Unable to reach backend at {self.base_url}: {exc}") from exc

        if resp.status_code >= 400:
            detail = f"HTTP {resp.status_code}"
            try:
                body = resp.json()
                if isinstance(body, dict) and "error" in body:
                    detail = body["error"].get("message", detail)
                elif isinstance(body, dict) and "detail" in body:
                    detail = str(body["detail"])
            except ValueError:
                detail = resp.text[:250] or detail
            raise ApiClientError(detail, status_code=resp.status_code)

        if not resp.content:
            return None
        return resp.json()

    # Health & Auth
    def health(self) -> dict:
        return self._request("GET", "/health")

    def login(self, email: str, password: str) -> dict:
        return self._request("POST", "/api/v1/auth/login", json={"email": email, "password": password})

    def list_agents(self) -> list[dict]:
        return self._request("GET", "/api/v1/auth/agents")

    # Tickets
    def create_ticket(self, payload: dict) -> dict:
        return self._request("POST", "/api/v1/tickets/", json=payload)

    def list_tickets(self, params: Optional[dict] = None) -> dict:
        cleaned = {k: v for k, v in (params or {}).items() if v is not None and v != "" and v != "All"}
        return self._request("GET", "/api/v1/tickets/", params=cleaned)

    def get_ticket(self, ticket_id: int) -> dict:
        return self._request("GET", f"/api/v1/tickets/{ticket_id}")

    def update_ticket(self, ticket_id: int, payload: dict) -> dict:
        return self._request("PATCH", f"/api/v1/tickets/{ticket_id}", json=payload)

    def add_message(self, ticket_id: int, payload: dict) -> dict:
        return self._request("POST", f"/api/v1/tickets/{ticket_id}/messages", json=payload)

    def generate_response(self, ticket_id: int, top_k: int = 4, agent_guidance: Optional[str] = None) -> dict:
        payload: dict[str, Any] = {"top_k": top_k, "regenerate": True}
        if agent_guidance:
            payload["agent_guidance"] = agent_guidance
        return self._request("POST", f"/api/v1/tickets/{ticket_id}/generate-response", json=payload)

    def escalate_ticket(self, ticket_id: int, payload: dict) -> dict:
        return self._request("POST", f"/api/v1/tickets/{ticket_id}/escalate", json=payload)

    def resolve_ticket(self, ticket_id: int, payload: dict) -> dict:
        return self._request("POST", f"/api/v1/tickets/{ticket_id}/resolve", json=payload)

    # Knowledge Base
    def list_documents(self, category: Optional[str] = None) -> list[dict]:
        params = {"category": category} if category and category != "All" else {}
        return self._request("GET", "/api/v1/knowledge/", params=params)

    def upload_document(self, filename: str, file_bytes: bytes, title: str, category: str, source: str) -> dict:
        files = {"file": (filename, file_bytes)}
        data = {"title": title, "category": category, "source": source}
        return self._request("POST", "/api/v1/knowledge/upload", files=files, data=data)

    def seed_samples(self) -> dict:
        return self._request("POST", "/api/v1/knowledge/seed-samples")

    def search_knowledge(self, query: str, top_k: int = 4, category: Optional[str] = None) -> dict:
        payload: dict[str, Any] = {"query": query, "top_k": top_k}
        if category and category != "All":
            payload["category"] = category
        return self._request("POST", "/api/v1/knowledge/search", json=payload)

    def get_document_chunks(self, document_id: int) -> list[dict]:
        return self._request("GET", f"/api/v1/knowledge/{document_id}/chunks")

    def reindex_document(self, document_id: int) -> dict:
        return self._request("POST", f"/api/v1/knowledge/{document_id}/reindex")

    def delete_document(self, document_id: int) -> dict:
        return self._request("DELETE", f"/api/v1/knowledge/{document_id}")

    # Analytics
    def analytics_overview(self, date_from: Optional[str] = None, date_to: Optional[str] = None) -> dict:
        params = {k: v for k, v in {"date_from": date_from, "date_to": date_to}.items() if v}
        return self._request("GET", "/api/v1/analytics/overview", params=params)

    def analytics_tickets(self, date_from: Optional[str] = None, date_to: Optional[str] = None) -> dict:
        params = {k: v for k, v in {"date_from": date_from, "date_to": date_to}.items() if v}
        return self._request("GET", "/api/v1/analytics/tickets", params=params)

    def analytics_escalations(self, date_from: Optional[str] = None, date_to: Optional[str] = None) -> dict:
        params = {k: v for k, v in {"date_from": date_from, "date_to": date_to}.items() if v}
        return self._request("GET", "/api/v1/analytics/escalations", params=params)

    def analytics_sentiment(self, date_from: Optional[str] = None, date_to: Optional[str] = None) -> dict:
        params = {k: v for k, v in {"date_from": date_from, "date_to": date_to}.items() if v}
        return self._request("GET", "/api/v1/analytics/sentiment", params=params)

    def audit_logs(self, limit: int = 100) -> list[dict]:
        return self._request("GET", "/api/v1/analytics/audit-logs", params={"limit": limit})

    def export_tickets_csv(self) -> bytes:
        url = f"{self.base_url}/api/v1/analytics/export-tickets"
        resp = requests.get(url, headers=self._headers(), timeout=self.timeout)
        if resp.status_code >= 400:
            raise ApiClientError(f"Failed to export CSV (HTTP {resp.status_code})")
        return resp.content
