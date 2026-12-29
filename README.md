# AI Customer Support Agent — Enterprise Intelligent Support Automation Platform

A production-ready, end-to-end **AI Customer Support Agent** combining automated ticket triage, Retrieval-Augmented Generation (RAG) over ChromaDB, evidence-based confidence calibration, policy-driven escalation, human-in-the-loop response approval, persistent conversation threads, RBAC-secured FastAPI APIs, and an enterprise Streamlit operations console.

---

## Architecture

```mermaid
flowchart LR
    U[Customer / Staff UI<br/>Streamlit Console] -->|REST + JWT Bearer| API[FastAPI Backend<br/>/api/v1/*]
    API --> AUTH[JWT Auth, RBAC &<br/>Rate Limit Middleware]
    API --> CLS[Ticket Classifier<br/>GPT-4o-mini / Fallback]
    API --> RAG[Grounded RAG Service<br/>Prompt-Injection Guard]
    RAG --> VDB[(ChromaDB<br/>Cosine Similarity)]
    RAG --> EMB[Embeddings<br/>text-embedding-3-small / Local]
    RAG --> CONF[Multi-Factor Confidence<br/>Calibration Engine]
    CONF --> ESC[Escalation Engine<br/>5 Enterprise Rules]
    API --> DB[(SQLAlchemy 2.0<br/>SQLite Dev / PostgreSQL Prod)]
```

### Key Capabilities
- **AI-Powered Ticket Intake & Classification**: Classifies tickets into *Billing, Technical Support, Account Access, Product Inquiry, Bug Report, General* with priority (*Low / Medium / High / Urgent*), sentiment (*Positive / Neutral / Negative*), probable root cause, troubleshooting steps, and department routing.
- **Knowledge Base & RAG Engine**: Ingests **PDF** (via `pypdf` with page numbers), **TXT**, and **Markdown** files with SHA-256 deduplication, sliding-window overlapping chunks, rich metadata, semantic ChromaDB indexing (`hnsw:space: cosine`), chunk previews, re-indexing, and synchronized vector deletion.
- **Multi-Factor Confidence Calibration**: Never blindly trusts LLM self-reported confidence. Computes an evidence-based score combining retrieval relevance (`45%`), draft-to-source grounding overlap (`35%`), and classification quality (`20%`), with hard caps when supporting documentation is missing or weak.
- **Confidence-Calibrated Escalation Engine**: Automatically flags and produces structured handoff summaries for:
  1. Low confidence (`< 0.70`, configurable via `ESCALATION_CONFIDENCE_THRESHOLD`)
  2. Missing knowledge-base coverage
  3. Sensitive requests (legal threats, GDPR/HIPAA/SOC 2 compliance, billing disputes, refund authorizations, security incidents)
  4. Customer dissatisfaction (Negative sentiment + High/Urgent priority)
  5. Explicit customer request for a human representative (plus flagged prompt-injection attempts)
- **Strict Human-in-the-Loop Approval**: Every AI-generated response is stored with `approval_status="draft"` and is **never** automatically sent to customers. Agents review sources, edit/regenerate drafts, and explicitly approve & send.
- **Security & Reliability**: Bcrypt password hashing, HS256 JWT tokens, role hierarchy (`readonly` < `agent` < `lead` < `admin`), per-IP sliding-window rate limiting, upload size/extension/PDF magic-byte validation, PII/secret redacting JSON logs, immutable audit logging, and XML-bounded prompt-injection defenses.
- **Deterministic Offline Fallback**: When `OPENAI_API_KEY` is absent or unavailable, classification, priority/sentiment detection, dense local feature-hashed embeddings (`dim=384` with cosine + keyword hybrid search), and excerpt-quoted draft templates keep the full platform operational and transparently labeled as `fallback` / `local_deterministic`.

---

## Project Structure

```text
app/
├── main.py                       # FastAPI app, lifespan, CORS, rate limiting, error handlers
├── api/                          # Versioned REST routers (/api/v1/*)
│   ├── auth.py                   # Login, /me, agent directory, admin registration
│   ├── tickets.py                # CRUD, messages/approval, generate-response, resolve, escalate
│   ├── knowledge.py              # Upload, seed-samples, search, chunks, reindex, delete
│   ├── analytics.py              # Overview, tickets, escalations, sentiment, audit-logs, CSV export
│   ├── health.py                 # Live health, AI/embedding mode, vector count
│   ├── deps.py                   # JWT & RBAC dependencies
│   └── router.py                 # Aggregated API v1 router
├── core/                         # Config, bcrypt/JWT security, redacting logger, rate limiter, prompt guard
├── db/                           # SQLAlchemy 2.0 base, SQLite/PostgreSQL session, migration runner
├── models/                       # Customer, Agent, SupportTicket, Message, KnowledgeDocument,
│                                 # DocumentChunkMetadata, TicketAssignment, ResolutionSummary, AuditLog
├── schemas/                      # Strict Pydantic v2 request/response schemas & state machine
├── services/                     # Auth, Audit, Classification, Embedding, VectorStore, Document,
│                                 # Confidence, Escalation, RAG, Ticket, Analytics
└── utils/                        # Cleaning, sliding-window chunking, upload validation, pagination
frontend/
├── streamlit_app.py              # Enterprise console entry point & staff sign-in
├── components/                   # Styles, sidebar, dashboard, workspace, intake, KB portal, analytics
└── utils/                        # Session state & typed FastAPI HTTP client
data/documents/                   # Sample MD, TXT, and generated PDF knowledge-base documents
scripts/                          # generate_sample_pdf.py, init_db.py, idempotent seed_data.py
tests/                            # Pytest suite (unit + mocked OpenAI + full API TestClient)
Dockerfile
docker-compose.yml                # PostgreSQL + FastAPI + Streamlit stack
.env.example
requirements.txt
```

---

## Quick Start (Local Development)

### 1. Create virtual environment and install dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment variables
```bash
cp .env.example .env
# Optional: set OPENAI_API_KEY="sk-..." to enable live gpt-4o-mini & text-embedding-3-small.
# Leave empty to run in transparent deterministic offline fallback mode.
```

### 3. Generate sample PDF, initialize DB, and seed demo data
```bash
python scripts/generate_sample_pdf.py
python scripts/init_db.py
python scripts/seed_data.py
```
`seed_data.py` is **idempotent** and creates:
- 3 default staff accounts (clearly marked `is_demo=True`)
- 5 sample company knowledge-base documents (Markdown, TXT, and 2-page PDF) indexed in ChromaDB
- 56 realistic demonstration support tickets spanning all categories, priorities, sentiments, escalations, prompt-injection tests, and resolved cases

Default demo login credentials (change immediately in production):
- **Admin:** `admin@supportai.example` / `ChangeMeAdmin!2026`
- **Agent:** `agent@supportai.example` / `ChangeMeAgent!2026`
- **Lead:** `lead@supportai.example` / `ChangeMeAgent!2026`

### 4. Start the FastAPI Backend
```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

### 5. Start the Streamlit Support Console (separate terminal)
```bash
source .venv/bin/activate
streamlit run frontend/streamlit_app.py --server.port 8501
```
Open: `http://localhost:8501`

---

## Docker Compose Deployment (PostgreSQL + Backend + Frontend)

```bash
docker compose up --build
```
- FastAPI API & Docs: `http://localhost:8000/docs`
- Streamlit Console: `http://localhost:8501`
- PostgreSQL 16: persisted in `postgres_data` volume
- ChromaDB & uploads: persisted in `chroma_data` and `uploads_data` volumes

---

## API Overview (`/api/v1`)

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/health` | Public | Live DB, AI mode, embedding mode, and ChromaDB stats |
| `POST` | `/api/v1/auth/login` | Public | Exchange staff credentials for JWT Bearer token |
| `GET` | `/api/v1/auth/me` | Staff | Current authenticated staff profile |
| `GET` | `/api/v1/auth/agents` | Staff | Active agents directory for ticket assignment |
| `POST` | `/api/v1/auth/agents` | Admin | Create new staff account |
| `POST` | `/api/v1/tickets/` | Public* | Intake new ticket, classify, retrieve RAG draft, check escalation |
| `GET` | `/api/v1/tickets/` | Staff | Filtered, searchable, paginated ticket queue |
| `GET` | `/api/v1/tickets/{id}` | Staff | Complete ticket thread, AI diagnosis, escalation summary, audit log |
| `PATCH` | `/api/v1/tickets/{id}` | Agent+ | Update status (validated transitions), priority, category, assignment |
| `POST` | `/api/v1/tickets/{id}/messages` | Agent+ | Add customer reply, internal note, or human-approved outgoing reply |
| `POST` | `/api/v1/tickets/{id}/generate-response` | Agent+ | Regenerate grounded AI draft (always held as `draft`) |
| `POST` | `/api/v1/tickets/{id}/escalate` | Agent+ | Manually escalate with handoff summary |
| `POST` | `/api/v1/tickets/{id}/resolve` | Agent+ | Resolve/close ticket and record `ResolutionSummary` |
| `POST` | `/api/v1/knowledge/upload` | Agent+ | Upload, validate, chunk, embed, and index PDF/TXT/MD |
| `POST` | `/api/v1/knowledge/seed-samples` | Agent+ | Idempotently index sample documents from `data/documents/` |
| `POST` | `/api/v1/knowledge/search` | Staff | Semantic cosine similarity search over ChromaDB |
| `GET` | `/api/v1/knowledge/` | Staff | List indexed documents and metadata |
| `GET` | `/api/v1/knowledge/{id}/chunks` | Staff | Preview indexed chunks and metadata |
| `POST` | `/api/v1/knowledge/{id}/reindex` | Agent+ | Re-extract, re-chunk, and re-index document |
| `DELETE` | `/api/v1/knowledge/{id}` | Lead+ | Delete document and its ChromaDB vector entries |
| `GET` | `/api/v1/analytics/overview` | Staff | KPI overview with date filtering |
| `GET` | `/api/v1/analytics/tickets` | Staff | Trends, distributions, confidence histogram, agent performance |
| `GET` | `/api/v1/analytics/escalations` | Staff | Escalation rule breakdown & security flags |
| `GET` | `/api/v1/analytics/sentiment` | Staff | Sentiment distribution & breakdown by category |
| `GET` | `/api/v1/analytics/audit-logs` | Staff | Recent audit log events |
| `GET` | `/api/v1/analytics/export-tickets` | Staff | Download CSV report of tickets |

*\*Public ticket intake can be disabled by setting `ALLOW_PUBLIC_TICKET_SUBMISSION=false`.*

---

## Running Automated Tests

All external OpenAI calls are mocked; tests run against isolated temporary SQLite + ChromaDB directories:

```bash
pytest -v
```

---

## Known Limitations & Production Notes
1. **Offline Fallback Quality**: Deterministic feature-hashed embeddings (`dim=384`) and template-based responses are designed strictly for continuity/demos when no OpenAI key is set; they do not match the semantic nuance of `gpt-4o-mini` + `text-embedding-3-small`.
2. **In-Memory Rate Limiter**: Works cleanly for single-worker deployments. Multi-replica Kubernetes deployments should back rate limiting with Redis.
3. **Attachments**: Ticket intake stores validated attachment metadata records; direct binary object storage (e.g., S3/GCS with antivirus scanning) should be wired for production customer file uploads.
4. **Live Email Delivery**: Approved replies are persisted in the conversation history and audit log with `approval_status="sent"`. Connecting an SMTP/SendGrid/Zendesk webhook adapter is the final step for outbound email dispatch.
