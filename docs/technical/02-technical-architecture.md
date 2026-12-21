# Document 2 — Technical architecture and system design

## 1. High-level architecture

```mermaid
flowchart TB
    subgraph clients["Clients"]
        FE["Frontend<br/>(not built yet: frontend/ is empty)"]
        CAND["Candidate<br/>signed email links"]
    end

    subgraph agentic["Agentic service: FastAPI, port 8001"]
        API_A["HTTP API + SSE"]
        RT["Chat agent<br/>tool loop"]
        ACT["Action service<br/>pending actions"]
        ORC["Orchestration engine<br/>+ agent team"]
        MGR["Request assistant<br/>(manager)"]
        SQL_A[("SQLite<br/>agentic.db, llm.sqlite3")]
    end

    subgraph rag["CV evidence services (separate processes)"]
        ING["Ingestion service<br/>port 8002 / CLI"]
        EVID["Guarded evidence API"]
        IDX[("Chroma vectors<br/>+ SQLite FTS5")]
    end

    subgraph backend["Core backend: FastAPI, port 8000"]
        API_B["REST API<br/>89 operations"]
        WF["Workflow engine<br/>stages 1-9"]
        PG[("PostgreSQL 18<br/>37 tables")]
    end

    LLM["LLM gateway<br/>OpenAI-compatible<br/>Qwen4-35B-A3B"]
    MAIL["SMTP<br/>(Mailpit in development)"]

    FE -->|"Bearer JWT"| API_A
    FE -->|"Bearer JWT"| API_B
    CAND --> API_B
    API_A --> RT & ACT & ORC & MGR
    RT & ORC & MGR -->|"prompts, tool calls"| LLM
    ACT & ORC & MGR -->|"HTTP + user's token"| API_B
    RT & ACT & ORC & MGR --> SQL_A
    ING --> IDX
    EVID --> IDX
    EVID -->|"identity + scope"| API_B
    API_B --> WF --> PG
    API_B --> MAIL
```

**Why two services.** The backend holds the authoritative data and rules, and it must stay correct and
testable without any AI. The agentic service holds the probabilistic parts: model calls, plans and drafts. It
reaches the data only through the backend's public API, with the user's own token. If the agentic service
fails, misbehaves or is switched off, the backend still works, and it still enforces every permission.

## 2. Components

### 2.1 Core backend (`backend/`)

| Component | Responsibility | Technology | Key files |
|---|---|---|---|
| Role modules | HTTP routes per actor | FastAPI routers | [modules/gestion_*](../../backend/app/modules) |
| Workflow engine | Allowed status transitions per role, stage moves 1-9, interview state machine | Python, one transition table | [services/workflow/engine.py](../../backend/app/services/workflow/engine.py) |
| Scheduling service | Slots, overlap checks, assessor suggestions, row locking | SQLAlchemy, `SELECT … FOR UPDATE` | [services/scheduling.py](../../backend/app/services/scheduling.py) |
| Messages service | Approved candidate messages: content hash, approver, one per candidate | SHA-256, templates | [services/messages.py](../../backend/app/services/messages.py) |
| Idempotency | Replays the stored response for a repeated key. Rejects the same key with a different body | `idempotency_keys` table | [services/idempotency.py](../../backend/app/services/idempotency.py) |
| Email | SMTP or in-memory delivery. Every attempt is logged | smtplib, `email_log` | [services/email.py](../../backend/app/services/email.py) |
| Signed links | Candidate confirm and reschedule tokens (stored as hashes, versioned) | HMAC tokens | [services/links.py](../../backend/app/services/links.py) |
| Security | JWT HS256 access tokens, rotating refresh tokens, argon2 passwords | PyJWT, pwdlib | [core/security.py](../../backend/app/core/security.py) |
| Middleware | Request id, access log, trusted hosts, CORS, security headers, catch-all errors, body limit, rate limit | Starlette middleware | [middleware/](../../backend/app/middleware), [main.py](../../backend/app/main.py) |
| Persistence | 37 tables, 12 migrations | SQLAlchemy 2.1, Alembic, psycopg 3, PostgreSQL 18 | [models/](../../backend/app/models), [alembic/versions](../../backend/alembic/versions) |

### 2.2 Agentic service (`agentic/`)

| Component | Responsibility | Why it is needed | Key files |
|---|---|---|---|
| App factory | Wires stores, backend client, agents and routes. Every dependency can be replaced, which is how tests run offline | One composition root makes test doubles trivial | [main.py](../../agentic/app/main.py) |
| Identity | Resolves the Bearer token through backend `GET /auth/me`. Caches it for 10 s under a token digest | Roles come from the backend, never from the request | [core/permissions.py](../../agentic/app/core/permissions.py) |
| Request assistant | The manager conversation: extract facts, merge in code, ask for gaps, submit | Complete requests on the first submission | [manager/](../../agentic/app/manager) |
| Chat agent | Tool loop for recruiters, evaluators and assessors | Natural-language access to operations | [runtime/agent.py](../../agentic/app/runtime/agent.py) |
| Action service and pending store | Prepare, confirm and cancel. Atomic status transitions, time limit, single execution | Guarantees human approval and no double writes | [runtime/action_service.py](../../agentic/app/runtime/action_service.py), [runtime/pending.py](../../agentic/app/runtime/pending.py) |
| Action specs | One class per business action (8 types) | Makes adding an action a contained change | [actions/](../../agentic/app/actions), [registry.py](../../agentic/app/actions/registry.py) |
| Orchestration engine | Planner, executor and replanner. Pauses for approval and resumes | Multi-step work with limits | [orchestration/engine.py](../../agentic/app/orchestration/engine.py) |
| Agent team | A supervisor and three specialists, plus kit agents | Adaptive planning on top of deterministic tools | [agents/](../../agentic/app/agents) |
| Scheduling core | Availability calendar, slot solver, validator, rescheduler | Deterministic, testable decisions | [scheduling/](../../agentic/app/scheduling) |
| Backend clients | `MockBackendClient` (SQLite) and `HttpBackendClient` (real API) behind one interface | Develop without the backend, then switch with `BACKEND_MODE` | [tools/backend_client.py](../../agentic/app/tools/backend_client.py), [tools/backend_http.py](../../agentic/app/tools/backend_http.py) |
| LLM boundary | Versioned prompts, cache, quota reservation, call log, output checks | Cost control and reproducibility | [llm.py](../../agentic/app/llm.py), [core/llm.py](../../agentic/app/core/llm.py), [prompts/](../../agentic/app/prompts) |
| Guardrails | Input checks, output checks, injection wrapping, rate limit | Defence in depth | [guardrails/](../../agentic/app/guardrails) |
| Audit | Run trace, action log, token usage endpoint | Explainability | [audit.py](../../agentic/app/audit.py), [runtime/tracing.py](../../agentic/app/runtime/tracing.py) |
| CV pipeline | PDF to profile to evidence to chunks to embeddings to hybrid index | Grounded CV search | [extraction/](../../agentic/app/extraction), [ingestion/](../../agentic/app/ingestion), [rag/](../../agentic/app/rag) |

## 3. Detailed technical architecture

```mermaid
flowchart TB
    subgraph http["agentic/app/api"]
        R1["/manager/request-assistant/*"]
        R2["/assistant/conversations/*<br/>+ /messages/stream (SSE)"]
        R3["/actions/{id}/confirm | cancel"]
        R4["/orchestrations, /orchestrations/stream"]
        R5["/assessor/interview-kits"]
        R6["/agent/runs/{id}, /agent/usage"]
    end

    AUTH["get_user_context<br/>Bearer → GET /auth/me"]
    R1 & R2 & R3 & R4 & R5 & R6 --> AUTH

    R1 --> RA["RequestAssistant"]
    R2 --> CA["ChatAgent"]
    R3 --> AS["ActionService"]
    R4 --> EN["Engine"]
    CA -->|"prepare_* tools"| AS
    AS -->|"spec.prepare / execute"| SPECS["ActionSpec × 8"]
    SPECS -->|"schedule_shortlist"| EN
    EN --> WFS{"ORCHESTRATOR_MODE"}
    WFS -->|agents| OSS["OrchestratedShortlistScheduling<br/>ShortlistCrew"]
    WFS -->|code| SS["ShortlistScheduling"]
    OSS -. "fallback" .-> SS
    OSS & SS --> SCH["scheduling/<br/>solver + validator"]
    OSS & SS --> KITS["KitAgent → KitStore"]
    KITS --> RAGC{"RAG_MODE"}
    RAGC -->|mock| MR["MockRagClient"]
    RAGC -->|hybrid| HR["Linked hybrid index"]

    RA & CA & OSS & KITS --> MODEL["get_chat_model / get_agent_model"]
    MODEL --> GW["Gateway or Groq"]

    SPECS & EN & RA --> BC{"BACKEND_MODE"}
    BC -->|mock| MB["MockBackendClient<br/>SQLite mock_* tables"]
    BC -->|http| HB["HttpBackendClient<br/>→ backend :8000"]
```

### 3.1 Runtime modes

| Setting | Values | Default | Effect |
|---|---|---|---|
| `BACKEND_MODE` | `mock`, `http` | `mock` | Fictional data in SQLite, or the real backend |
| `ORCHESTRATOR_MODE` | `agents`, `code` | `agents` | Agent team with code fallback, or the code planner only |
| `RAG_MODE` | `mock`, `hybrid` | `mock` | Interview kits use the CV summary, or the linked hybrid index |
| `LLM_PROVIDER` | `openai_compatible`, `groq` | `groq` | Gateway (configured: `ai-grid/Qwen/Qwen4-35B-A3B`) or Groq (`llama-3.3-70b-versatile`) |

Source: [core/config.py](../../agentic/app/core/config.py). The `/health` endpoint reports the active modes.

## 4. Integration mechanisms

### 4.1 Agentic service to backend

`HttpBackendClient` ([tools/backend_http.py](../../agentic/app/tools/backend_http.py)) maps the agent's
interface onto real routes. The mapping table is in [backend-integration.md](../backend-integration.md).
These rules hold for every call:

- **Identity is delegated.** Every request carries the end user's Bearer token. The agentic service has no
  service account with elevated rights.
- **Times are converted.** The agent works in naive Africa/Algiers local time. The backend stores UTC-aware
  times. `local_naive()` and `aware()` convert at the boundary.
- **Pagination is followed** (`{items, page, page_size, total}`), capped at 2,000 rows, with a duplicate check.
- **Errors are typed.** 401 becomes `AuthenticationError`, 403 `PermissionDenied` (with the backend's
  message), 404 `NotFound`, 409 `StaleData` or a business rule, 422 `InvalidState`, and 429, 5xx or an
  unreachable backend `BackendUnavailable`.
- **Every write has an idempotency key** derived from the pending action id.
- **Contract tests** validate every request body and response fixture against the backend's own Pydantic
  schemas ([tests/backend/test_http_contract.py](../../agentic/tests/backend/test_http_contract.py)).

### 4.2 Agentic service to frontend (contract ready, UI not built)

- **JSON turns:** `ChatTurn {conversation_id, assistant_message, cards[], steps[], stopped_reason}`
  ([schemas/chat.py](../../agentic/app/schemas/chat.py)).
- **Cards:** `PendingActionCard` with title, effects, warnings, `confirm_url`, `cancel_url` and `expires_at`
  ([schemas/actions.py](../../agentic/app/schemas/actions.py)).
- **Server-sent events:** `status`, `card`, `done` and `error` events with `event_schema_version: "1.0"`
  ([api/assistant.py](../../agentic/app/api/assistant.py)).

### 4.3 Agentic service to the LLM

Two entry points ([core/llm.py](../../agentic/app/core/llm.py)):

- `get_chat_model()` makes single-shot calls with a versioned prompt from `prompts/*.vN.md`. It goes through
  `app.llm.LLM`, which applies the cache, the quota reservation and the call log. The request assistant uses it.
- `get_agent_model()` returns a native tool-calling `ChatOpenAI` or `ChatGroq` model wrapped by `Metered`,
  which counts tokens. It runs with no automatic retries, `max_tokens` from `limits.yaml`, and a 30 s timeout.
  The chat agent, the agent team and the kit agents use it.

## 5. Technologies, and why they were chosen

| Technology / tool | Purpose | Where used | Why we chose it | Advantages |
|---|---|---|---|---|
| **Python 3.12 / 3.13** | Language for both services | All | One language across the team. Best ecosystem for LLM and PDF work | Shared models and skills |
| **FastAPI** (0.168) | HTTP APIs | Backend, agentic, ingestion, evidence | Typed request and response models from Pydantic, automatic OpenAPI, dependency injection for auth | OpenAPI powers the contract tests. `Depends` keeps auth uniform |
| **Pydantic v2** | Validation and schemas | Everywhere, including LLM tool arguments | One schema definition serves the API, the model's tool arguments and the validation | The model's tool calls are validated like any other input |
| **PostgreSQL 18** | System of record | Backend | Team decision (D1). JSON columns, check constraints, row locks for scheduling | Integrity is enforced in the database itself |
| **SQLAlchemy 2.1 + Alembic** | ORM and migrations | Backend | Typed models, `FOR UPDATE`, versioned schema changes | 12 reproducible migrations |
| **psycopg 3** | PostgreSQL driver | Backend | Current driver. Deadlock code `40P01` is retried once (D21) | |
| **SQLite** | Local agent state, caches, mock backend | Agentic | No server, one file, transactional. Enough for one process | Zero setup. Status changes are atomic `UPDATE … WHERE status = ?` statements |
| **LangChain core** (`langchain-openai`, `langchain-groq`) | Model clients and tool-call messages | Agentic | Standard message and tool-call types. Switch provider by configuration | Provider independence |
| **No agent framework** for the loops | Chat tool loop, `ToolLoopAgent`, engine | Agentic | Full control over budgets, permission checks and pause/resume. A framework would hide them | Every step is visible and testable |
| **Qwen4-35B-A3B via an OpenAI-compatible gateway** | Chat and agent model | Agentic | Gateway supplied by the camp. Native tool calling | One model for all agents. `clean_reply` strips `<think>` blocks |
| **Groq (Llama 3.3 70B)** | Alternative provider | Agentic | Free fallback during development | Same code path |
| **Versioned prompt files + SHA-256 hashes** | Prompt management | [prompts/](../../agentic/app/prompts) | Reproducible experiments. A prompt that has been used cannot be edited without detection | Cache keys and logs include the prompt version |
| **ChromaDB** | Vector store | [rag/vector_store.py](../../agentic/app/rag/vector_store.py) | Local, embedded. Filters by application id *inside* the query | Permission filter before ranking |
| **SQLite FTS5** | Keyword index | [rag/hybrid.py](../../agentic/app/rag/hybrid.py) | BM25 keyword search without a server | Exact technology names (SQL, Kubernetes) |
| **multilingual-e5-small (ONNX Runtime)** | Embeddings, 384 dimensions | [rag/embeddings.py](../../agentic/app/rag/embeddings.py) | Runs locally, so CV text never leaves the machine. French and English | Private and free |
| **Reciprocal rank fusion (k = 60)** | Hybrid ranking | [rag/hybrid.py](../../agentic/app/rag/hybrid.py) | Simple and robust. Needs no tuning or training | |
| **PyMuPDF, Tesseract (optional)** | PDF text and OCR | [extraction/](../../agentic/app/extraction) | Fast, keeps page numbers for citations | Page and line citations |
| **langdetect** | CV language | [extraction/cleaner.py](../../agentic/app/extraction/cleaner.py) | Messages are written in the CV's language | |
| **httpx** | HTTP client | Agentic, tests | Sync client plus `MockTransport` for contract tests | Tests without a server |
| **PyJWT (HS256), pwdlib argon2** | Authentication | Backend | Short-lived access tokens (15 min). Rotating refresh tokens with reuse detection | Industry-standard password hashing |
| **Mailpit** | Development SMTP | docker-compose | Catches every email locally | No real email in development |
| **Docker Compose** | Database, Mailpit and API | [docker-compose.yml](../../docker-compose.yml) | One command for the whole backend | Same environment on every machine |
| **pytest, ruff** | Tests and lint | Both | Standard tools | 298 agentic tests and 249 backend test functions |

**Proposed, not implemented:** Redis (for a shared rate limit and cache), a frontend framework, a
production deployment target, centralised log aggregation.

## 6. Key technical decisions

| Decision | Alternatives considered | Reason |
|---|---|---|
| Agentic service as a separate process that calls the public backend API | AI inside the backend | Keeps AI failure modes away from the system of record. The backend enforces permissions independently |
| User token passed through and no service account | Privileged agent account | The agent can never do more than the user could do by hand |
| Hand-written tool loops | LangGraph, CrewAI | Budgets, permission checks per call, and persisted pause/resume needed explicit control |
| One model for every agent, with specialised prompts and tools | A different model per agent | One gateway and key. Behaviour differs through prompts and tool sets |
| Deterministic solver and validator under the agents | Let the model propose times | Times must be provably free. The model's role is strategy, not arithmetic |
| A mock backend behind the same interface | Wait for the backend | Let the agentic work proceed in parallel. Switching is one setting |
| SQLite for agent state | PostgreSQL shared with the backend | No coupling to the backend schema. Local state is disposable |
| In-process rate limit (backend D5, agentic `RateLimit`) | Redis | No Redis in the stack. With N workers the effective limit is N times higher (documented limitation) |

## 7. Deployment architecture (current: local development)

```mermaid
flowchart LR
    subgraph docker["Docker Compose (project 'doxa')"]
        DB[("db<br/>postgres:18-alpine<br/>host 5433 → 5432<br/>volume pgdata")]
        MP["mailpit<br/>SMTP 1025, UI 8025"]
        API["api<br/>backend image<br/>port 8000<br/>migrates + seeds at start"]
        API --> DB
        API --> MP
    end
    subgraph host["Host Python venv"]
        AG["agentic<br/>uvicorn app.main:app<br/>port 8001"]
        IN["ingestion service<br/>127.0.0.1:8002 (optional)"]
        FILES[("agentic/data/<br/>SQLite, Chroma")]
        AG --> FILES
        IN --> FILES
    end
    AG -->|"HTTP + Bearer"| API
    AG -->|"HTTPS"| GW["LLM gateway"]
```

No production deployment exists. Document 6 lists what deployment requires.
