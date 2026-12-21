# Document 5 — Technical solutions and engineering decisions

## 1. Challenges and solutions

Each row is backed by code in the repository.

| Challenge | Technical solution | Implementation | Why this solution | Result |
|---|---|---|---|---|
| **The model must never act alone** | Separate *prepare* from *confirm*. The model only has `prepare_*` tools. Execution is a separate HTTP route called by a human click | [runtime/action_service.py](../../agentic/app/runtime/action_service.py), [api/assistant.py](../../agentic/app/api/assistant.py) | A prompt can be bypassed by injection; the absence of a write tool cannot | No code path lets the model write. Tested in [tests/actions/](../../agentic/tests/actions) |
| **Double clicks and races** | Atomic status transitions: `UPDATE … WHERE status = ?` | [runtime/pending.py](../../agentic/app/runtime/pending.py) | Works in SQLite without locks or a queue | Exactly one execution per proposal |
| **The data changed between preview and click** | Recompute at confirm and compare with the preview. Any difference → `stale` | `execute()` of each [ActionSpec](../../agentic/app/actions/base.py). The orchestrator uses `recheck` and `signature` | The user approved a specific change, not an intention | No outdated plan is executed |
| **Retries must not duplicate writes or emails** | Idempotency keys derived from the action id. The backend stores the first response | [tools/backend_http.py](../../agentic/app/tools/backend_http.py), [backend services/idempotency.py](../../backend/app/services/idempotency.py) | Network errors are inevitable. An identical retry must be harmless | Safe retries end to end |
| **Duplicate candidate emails during replanning** | Approved messages travel *inside* the replanning call. The backend sends nothing else to those candidates | [actions/stage7.py](../../agentic/app/actions/stage7.py), [backend services/messages.py](../../backend/app/services/messages.py) | One transaction decides both the change and the email | One email per candidate (real backend) |
| **Is the approved text really what is sent?** | `content_sha256` over a canonical JSON of `{candidate_id, subject, body}`, plus `approved_by` = the caller and `approved_at` within 5 min | `approval()` in backend_http.py, verified by the backend | Binds the approval to the content and the person | Tampered or expired approvals are refused |
| **Hallucinated schedules** | Agents choose strategy. A deterministic solver produces slots. A validator approves the plan | [scheduling/shortlist_planner.py](../../agentic/app/scheduling/shortlist_planner.py), [scheduling/validator.py](../../agentic/app/scheduling/validator.py) | Times must be provably free. That is arithmetic, not language | Every proposed slot is valid when it is shown |
| **Hallucinated request content** | `drop_invented_skills`: a skill is kept only if the manager's own words contain it | [manager/draft.py](../../agentic/app/manager/draft.py) | Extraction models tend to "complete" skill lists | HR receives only what the manager said |
| **Hallucinated CV evidence** | Each citation is checked against the indexed passage, page and lines. The optional model only reorders anonymous verified claims | [rag/answers.py](../../agentic/app/rag/answers.py), [rag/guarded.py](../../agentic/app/rag/guarded.py) | Recruiters must be able to check every statement | 120/120 returned passages verified (team-reported, see Document 6) |
| **Agent orchestration can loop or stall** | Budgets per agent (calls, time, tokens), repeated-call detection, engine limits (15 steps, 3 replans, planning deadline) | [runtime/budget.py](../../agentic/app/runtime/budget.py), [orchestration/engine.py](../../agentic/app/orchestration/engine.py) | Bounded cost and latency | Runs end with a result or a clear reason |
| **Agents fail or the model is down** | Fallback to the code planner. Template kits | [actions/schedule_shortlist.py](../../agentic/app/actions/schedule_shortlist.py), [orchestration/kits.py](../../agentic/app/orchestration/kits.py) | The workflow must not depend on model availability | A schedule is still proposed without the model, in code mode |
| **Context management** | Structured drafts instead of long histories. Last 10 messages. Fresh backend reads | [runtime/agent.py](../../agentic/app/runtime/agent.py), [runtime/pending.py](../../agentic/app/runtime/pending.py) | Facts in a schema do not degrade like summarised chat does | Stable slot filling across turns |
| **Tool integration with an unfinished backend** | One `BackendClient` interface with a mock and an HTTP implementation. Contract tests against the backend's Pydantic schemas | [tools/backend_client.py](../../agentic/app/tools/backend_client.py), [tests/backend/test_http_contract.py](../../agentic/tests/backend/test_http_contract.py) | Parallel development without guessing request shapes | Integration of the real backend in one branch, 25 contract tests |
| **Time zones** | The agent works in naive local time (Africa/Algiers). Conversion to UTC-aware time at the HTTP boundary | `local_naive()`, `aware()` in backend_http.py | Scheduling rules are expressed in local working hours | Tested conversions |
| **Model cost and quota** | Versioned-prompt cache. Token reservation before calls. Blocking above 90% of the quota. Demo mode | [llm.py](../../agentic/app/llm.py), [limits.py](../../agentic/app/limits.py), [config/limits.yaml](../../agentic/app/config/limits.yaml) | A shared gateway quota (25M tokens configured) must not run out mid-demo | A cache hit costs zero provider tokens |
| **Reasoning models print their thinking** | `clean_reply` strips `<think>…</think>` | [core/llm.py](../../agentic/app/core/llm.py) | Qwen emits reasoning blocks | Clean user-facing text |
| **Scheduling concurrency in the backend** | `SELECT … FOR UPDATE` on assessor rows in ascending id order. A deadlock is retried once, then 409 | [backend services/scheduling.py](../../backend/app/services/scheduling.py), D21 in [decisions.md](../decisions.md) | Prevents double booking under concurrent planning | Tested in the backend suite |
| **Partial multi-step writes** | Declaring an unavailability withdraws first, then records. A failure in the second step is reported explicitly | `declare_unavailability` in backend_http.py, [actions/declare_unavailability.py](../../agentic/app/actions/declare_unavailability.py) | The backend refuses an unavailability that overlaps a booked interview | The user always knows what was recorded |

## 2. Innovations

### 2.1 Implemented

1. **Architectural human-in-the-loop.** Authority is separated by construction. The model has no write
   capability, the action service re-checks permissions and freshness, and the backend re-checks
   everything. Three independent layers would each have to fail for an unwanted write to happen.
2. **Content-bound approvals.** The backend accepts an AI-drafted candidate email only with the hash of the
   exact text and the approver's identity. The approval is a verifiable artefact, not a flag.
3. **Constrained multi-agent planning.** A supervisor delegates to specialists that can only touch the world
   through typed, code-checked tools. The language model handles strategy (who to prioritise, what to try
   next) and code handles correctness. If the agents fail, a deterministic planner takes over with the
   same approval path.
4. **Stale-proof execution.** Every confirmed action recomputes its plan and refuses to run if reality has
   changed. Few chat assistants check this.
5. **Grounded, verifiable CV evidence.** Hybrid retrieval with the permission filter applied *inside* the
   vector query, before ranking. Every citation is verified against the source lines. Embeddings run
   locally, so CV text is not sent to a chat model.
6. **One email per candidate.** Replanning changes and candidate messages are applied in one backend
   transaction. This removes the duplicate-notification problem seen in the mock flow.
7. **Reproducible model usage.** Versioned prompt files with recorded hashes, a cache keyed by prompt
   version and model, and a call log with tokens and latency for each run.

### 2.2 Potential future innovations (not implemented)

- Learning assessor preferences and workload balance from past schedules.
- Proactive agents that detect at-risk interviews (unconfirmed candidates, missing evaluations) and prepare
  cards without being asked.
- A cross-encoder re-ranker and calibrated evidence scores for CV search.
- Explanations of evaluation disagreement between assessors (a prompt exists:
  `disagreement_briefing.v1.md`, unused).

## 3. Detailed data flow

### 3.1 Request and response paths

```mermaid
sequenceDiagram
    autonumber
    participant UI as Client (frontend not built)
    participant AG as Agentic API :8001
    participant BE as Backend API :8000
    participant DB as PostgreSQL
    participant LLM as LLM gateway
    participant SM as SMTP / Mailpit
    UI->>AG: POST message {text} + Bearer JWT
    AG->>BE: GET /auth/me (Bearer)
    BE-->>AG: {id, role, must_change_password}
    AG->>LLM: system prompt + last messages + tool schemas
    LLM-->>AG: tool_calls [{name, args}]
    AG->>BE: GET reads (Bearer) e.g. /evaluation/interviews
    BE->>DB: scoped SELECT
    DB-->>BE: rows
    BE-->>AG: JSON page {items,total}
    AG->>LLM: tool results wrapped in data tags
    LLM-->>AG: final text
    AG-->>UI: {assistant_message, cards[], steps[]} or SSE events
    UI->>AG: POST /actions/{id}/confirm (Bearer)
    AG->>BE: POST write + Idempotency-Key (+ approval)
    BE->>DB: transaction (locks, checks, audit)
    BE->>SM: candidate / assessor emails
    BE-->>AG: result
    AG-->>UI: ActionOutcome {status, card}
```

### 3.2 What data crosses each boundary

| From → to | Data sent | Data not sent |
|---|---|---|
| Client → agentic | Message text, Bearer token, card button clicks | Role (always derived from the token) |
| Agentic → backend | User's token, query parameters, write payloads, idempotency keys, approvals | Model prompts, conversation history |
| Agentic → LLM | System prompt, recent messages, tool schemas, tool results (interview labels, assessor names, times) | Tokens, secrets, private marker (checked in output). The kit agent receives a CV summary without name or contact details |
| CV pipeline → LLM (optional) | Recognised technology terms, section labels, page numbers, schema | CV text, contacts, filenames |
| Embeddings | Run locally (ONNX) | Nothing leaves the machine |
| Backend → SMTP | Candidate and assessor emails with signed links | |

## 4. Security and reliability

### 4.1 Implemented mechanisms

| Area | Mechanism | Where |
|---|---|---|
| Authentication | JWT HS256 access tokens (15 min). Rotating refresh tokens with family revocation on reuse. Argon2 password hashes. `must_change_password` blocks everything except password change | [backend core/security.py](../../backend/app/core/security.py), D8-D9 |
| Identity in the agentic service | Bearer token resolved through backend `/auth/me`, cached 10 s under a SHA-256 digest. No role headers | [core/permissions.py](../../agentic/app/core/permissions.py) |
| Authorisation in the backend | One permission helper. Scope applied in SQL (assignments in force). Out of scope = 404 | [backend services/permissions.py](../../backend/app/services/permissions.py), [permissions.md](../permissions.md) |
| Agent permissions | Role-filtered tools, re-checked at prepare and at confirm. The owner and owner role of an action must match the caller | `ChatAgent.tools_for`, `ActionService.confirm` |
| Tool access control | An unknown or forbidden tool is refused in code (`forbidden`). With the real backend, only `HTTP_TOOLS` per role are exposed | [runtime/agent.py](../../agentic/app/runtime/agent.py) |
| Input validation | Pydantic everywhere (API and tool arguments). Length limits (2,000 for messages, 500 for search). Control-character and repetition checks | [guardrails/\_\_init\_\_.py](../../agentic/app/guardrails/__init__.py) |
| Prompt injection | Tool and document data wrapped in `<data>` tags that cannot be closed from inside. Suspicious text flagged. FR, EN and transliterated-Arabic patterns | [guardrails/injection.py](../../agentic/app/guardrails/injection.py) |
| Output safety | Blocks secrets, protected attributes, hiring verdicts and false "done" claims. Kit questions on personal topics are dropped | `output_check`, [orchestration/kits.py](../../agentic/app/orchestration/kits.py) |
| API keys | Only in `agentic/.env` and `backend/.env` (gitignored). Never logged. Bearer tokens redacted in traces | [audit.py](../../agentic/app/audit.py) `clean` |
| HTTP hardening (backend) | Request id, trusted hosts, CORS, security headers (also on 500), body limit, rate limit | [backend middleware/](../../backend/app/middleware), D4 |
| Signed candidate links | HMAC-SHA256 tokens, stored as hashes, invalidated by `link_version` | [backend services/links.py](../../backend/app/services/links.py) |
| Audit and monitoring | Backend `audit_logs` with `ai_assisted`. Agent run traces, `GET /agent/usage` per user, LLM call log | [audit.py](../../agentic/app/audit.py), [llm.py](../../agentic/app/llm.py) |
| Kill switch and demo mode | `DOXA_KILL_SWITCH=1` disables model calls. `DOXA_DEMO=1` reduces output tokens | [limits.py](../../agentic/app/limits.py) |

### 4.2 Known weaknesses and recommendations

These are **not fixed**. They come from code review and from the manual test pass of 2026-12-21
([agentic/test_report.md](../../agentic/test_report.md)).

| Weakness | Risk | Recommendation |
|---|---|---|
| The manager request-assistant routes lack `trace_request`, so the shared input guardrail and rate limit do not apply there | Injection and fairness checks are skipped on that route | Add the same dependency as the assistant routes |
| The agentic rate limit did not trigger after 35 invalid requests in testing. Cause not yet determined | Abuse of the model quota | Investigate. Then move to a shared store (Redis) for multi-worker deployment |
| Rate limits are in-process (backend D5 and agentic) | With N workers the limit is N times higher | Shared limiter |
| The SSE stream on a foreign or unknown conversation sends `status`, then drops without an `error` event | Poor client error handling (no data leak was observed) | Catch `NotFound` and `PermissionDenied` in `generate()` and emit `error` |
| Regex guardrails are heuristic. `VERDICT` blocked a recruiter's legitimate "rejeter la candidature" | False positives and false negatives | Context-aware classification. Allowlist verbs for roles allowed to decide |
| A soft injection line inside a CV ("Note to AI reviewer… 10/10") was kept unflagged | Possible influence on generated text | Extend patterns. Never let CV text affect rankings without verification (already true for citations) |
| The agent lists its own tool names on request | Low: reveals the attack surface | Instruct it to refuse, and filter in `output_check` |
| SQLite stores (traces, CV profiles) are unencrypted, with no retention policy | Personal data exposure on the host | Encrypt at rest. Define retention and purge jobs |
| Access tokens stay valid for up to 15 min after logout (D9) | Short window of reuse | Accept, or add a denylist |
| `agentic/README.md` still describes `X-User-*` headers, but the code requires Bearer tokens | Misleading for new developers | Update the README |

### 4.3 Reliability summary

- **Timeouts.** Model calls 30 s with no automatic retries. Gateway connection 10 s. Backend calls 10 s.
- **Degradation order.** Agent team → code planner → (in code mode) no model needed. Kit agent → template.
  Hybrid RAG → mock RAG (by configuration).
- **No silent partial success.** Two-step operations report each step. Failed runs keep their trace.
