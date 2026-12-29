"""End-to-end REST API tests covering auth, RBAC, tickets, human approval, knowledge, and analytics."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_and_root(client: TestClient):
    r_root = client.get("/")
    assert r_root.status_code == 200
    r_health = client.get("/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "healthy"
    assert body["ai_mode"] == "fallback"


def test_auth_and_rbac_enforcement(client: TestClient, admin_headers, agent_headers):
    # Unauthenticated list tickets must return 401
    assert client.get("/api/v1/tickets/").status_code == 401
    # Bad login must return 401
    bad = client.post("/api/v1/auth/login", json={"email": "admin@supportai.example", "password": "wrong"})
    assert bad.status_code == 401

    # /me returns authenticated agent
    me = client.get("/api/v1/auth/me", headers=agent_headers)
    assert me.status_code == 200
    assert me.json()["role"] == "agent"

    # Non-admin cannot create new agent (403)
    forbidden = client.post(
        "/api/v1/auth/agents",
        headers=agent_headers,
        json={
            "name": "Unauthorized New Agent",
            "email": "unauth@supportai.example",
            "password": "StrongPassword!123",
            "role": "agent",
        },
    )
    assert forbidden.status_code == 403

    # Admin can create new agent
    created = client.post(
        "/api/v1/auth/agents",
        headers=admin_headers,
        json={
            "name": "New Support Lead",
            "email": "newlead@supportai.example",
            "password": "StrongPassword!123",
            "role": "lead",
            "department": "Billing & Finance",
        },
    )
    assert created.status_code == 201


def test_full_ticket_lifecycle_and_human_approval(client: TestClient, admin_headers, agent_headers):
    # 1. Seed sample KB docs
    seed_resp = client.post("/api/v1/knowledge/seed-samples", headers=admin_headers)
    assert seed_resp.status_code == 200
    assert seed_resp.json()["seeded_count"] >= 4

    # 2. Submit a ticket (public intake)
    create_resp = client.post(
        "/api/v1/tickets/",
        json={
            "customer_name": "Elena Rostova",
            "customer_email": "elena@testcorp.example",
            "company": "TestCorp",
            "tier": "growth",
            "subject": "API returning HTTP 429 errors",
            "message": "Our integration sees HTTP 429 rate limit errors. What is the Retry-After policy?",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    ticket = create_resp.json()
    tid = ticket["id"]
    assert ticket["ticket_number"].startswith("SUP-")

    # AI draft MUST be held as draft, never auto-sent
    drafts = [m for m in ticket["messages"] if m["sender_type"] == "ai_draft"]
    assert len(drafts) == 1
    assert drafts[0]["approval_status"] == "draft"
    draft_id = drafts[0]["id"]

    # 3. Search & filter tickets
    list_resp = client.get("/api/v1/tickets/?search=HTTP+429", headers=agent_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 1

    # 4. Add internal note
    note_resp = client.post(
        f"/api/v1/tickets/{tid}/messages",
        headers=agent_headers,
        json={"content": "Checked tenant logs; peak bursts reached 360 rpm.", "sender_type": "internal_note", "is_internal": True},
    )
    assert note_resp.status_code == 201
    assert note_resp.json()["is_internal"] is True

    # 5. Human agent approves & sends the draft
    approve_resp = client.post(
        f"/api/v1/tickets/{tid}/messages",
        headers=agent_headers,
        json={
            "content": "Hi Elena, Growth plans allow 300 req/min. Please honor the Retry-After header with exponential backoff.",
            "sender_type": "agent",
            "approve_draft_id": draft_id,
            "send_approved": True,
        },
    )
    assert approve_resp.status_code == 201
    assert approve_resp.json()["approval_status"] == "sent"

    # 6. Regenerate draft
    regen_resp = client.post(
        f"/api/v1/tickets/{tid}/generate-response",
        headers=agent_headers,
        json={"top_k": 3, "agent_guidance": "Keep concise"},
    )
    assert regen_resp.status_code == 200

    # 7. Resolve ticket and verify invalid transition afterward (Resolved -> Escalated is blocked)
    res_resp = client.post(
        f"/api/v1/tickets/{tid}/resolve",
        headers=agent_headers,
        json={"summary": "Customer updated client backoff logic.", "customer_confirmed": True},
    )
    assert res_resp.status_code == 200
    assert res_resp.json()["status"] == "Resolved"
    assert res_resp.json()["resolution_summary"] is not None

    bad_trans = client.post(
        f"/api/v1/tickets/{tid}/escalate",
        headers=agent_headers,
        json={"reason": "Invalid escalation after resolve"},
    )
    assert bad_trans.status_code == 422

    # 8. Verify real DB-backed analytics endpoints & CSV export
    ov = client.get("/api/v1/analytics/overview", headers=agent_headers)
    assert ov.status_code == 200
    assert ov.json()["total_tickets"] == 1
    assert ov.json()["resolved_tickets"] == 1

    tk_an = client.get("/api/v1/analytics/tickets", headers=agent_headers)
    assert tk_an.status_code == 200
    esc_an = client.get("/api/v1/analytics/escalations", headers=agent_headers)
    assert esc_an.status_code == 200
    sent_an = client.get("/api/v1/analytics/sentiment", headers=agent_headers)
    assert sent_an.status_code == 200

    csv_resp = client.get("/api/v1/analytics/export-tickets", headers=agent_headers)
    assert csv_resp.status_code == 200
    assert "ticket_number" in csv_resp.text


def test_knowledge_upload_and_role_restricted_delete(client: TestClient, admin_headers, agent_headers):
    up = client.post(
        "/api/v1/knowledge/upload",
        headers=agent_headers,
        files={"file": ("onboarding.txt", b"New workspace onboarding completes within 15 minutes.")},
        data={"title": "Onboarding Guide", "category": "General", "source": "ops"},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Chunk preview
    chunks = client.get(f"/api/v1/knowledge/{doc_id}/chunks", headers=agent_headers)
    assert chunks.status_code == 200
    assert len(chunks.json()) >= 1

    # Search
    sr = client.post("/api/v1/knowledge/search", headers=agent_headers, json={"query": "workspace onboarding", "top_k": 3})
    assert sr.status_code == 200
    assert sr.json()["total_results"] >= 1

    # Agent cannot delete (requires LEAD or higher)
    assert client.delete(f"/api/v1/knowledge/{doc_id}", headers=agent_headers).status_code == 403

    # Admin can delete
    assert client.delete(f"/api/v1/knowledge/{doc_id}", headers=admin_headers).status_code == 200
