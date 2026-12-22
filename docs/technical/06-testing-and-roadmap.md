# Document 6 — Testing, evaluation and future improvements

## 1. Testing strategy

```mermaid
flowchart TB
    U["Unit tests<br/>solver, validator, guardrails,<br/>extraction, prompts, budgets"] --> C["Component tests<br/>action specs, engine,<br/>agent loops with fake models"]
    C --> K["Contract tests<br/>agentic ↔ backend schemas<br/>(httpx MockTransport)"]
    K --> A["API tests<br/>FastAPI TestClient,<br/>both services"]
    A --> S["Scenario tests<br/>backend full 9-stage scenario,<br/>manual scenario pass with live model"]
    S --> E["Evaluation<br/>retrieval metrics, red team,<br/>benchmarks (eval/)"]
```

**Principle: tests do not need a network or a key.** The agentic app factory accepts replacements for the
model, the backend, the RAG client and the clock ([main.py](../../agentic/app/main.py) `create_app`). Agent
tests use scripted fake models that emit chosen tool calls. The backend tests use an isolated `doxa_test`
PostgreSQL schema, rebuilt per session and truncated per test (D2).

## 2. Existing tests and measured results

### 2.1 Agentic service — re-run for this package

Command: `RAG_MODE=mock pytest -q` in `agentic/`, on branch `integration-backend`, 2026-12-21.

**Result: 298 passed, 1 skipped, 90 subtests passed (95.7 s).**

| Area | Test functions | What is covered |
|---|---:|---|
| `tests/orchestration/` | 46 | Engine limits and replans, pause and resume, multi-agent run with fake models, fallback, kits and API |
| `tests/extraction/` | 36 | PDF parsing, sections, evidence classification, quotes matching the original page |
| `tests/rag/` | 36 | Chunking, vector filters, hybrid search, criteria parsing (EN/FR) |
| `tests/actions/` | 34 | Pending-action lifecycle, chat agent tool loop, each action type |
| `tests/manager/` | 23 | Request assistant, validation, research briefing |
| `tests/backend/` | 17 (25 collected) | **Contract tests** against the backend's Pydantic schemas: requests, interviews, calendar, grid, plan, approvals, error mapping |
| `tests/roles/` | 10 | Identity, role comparison |
| `tests/gateway/`, `tests/ingestion/` | 9 + 9 | Gateway client, intake triggers |
| `tests/prompts/` | 8 | Prompt loader, version resolution, immutability of used prompts |
| `tests/scheduling/` | 5 | Solver and rescheduler |
| `tests/integration/` | 5 | Manager integration |
| Top-level `tests/test_*.py` | 43 | Guardrails, audit, stage 7 (real-backend flows), candidate links, benchmarks, versions |

### 2.2 Core backend — run locally

`backend/tests/` (36 files after the `backendfadoua` audit) covers auth, route protection, requests, assignments,
posting, strategy and grid, applications and decisions, interviews, calendar proposals, replanning, reminders,
candidate links and messages, idempotency, email delivery, middleware, CV tables, audit of AI-assisted
operations, and full scenarios. They need PostgreSQL (Docker, own `doxa_test` schema).

Run on 2026-12-22 on branch `integration-backend`: **374 passed, 0 failed, 0 errors**. One earlier run had a
setup error in `test_cahier.py::test_every_stage_action_is_refused_at_the_wrong_stage` that did not reproduce.

Live end-to-end checks with the agent in `BACKEND_MODE=http` on the same day: shortlist scheduling, evaluation
reminders, assessor unavailability and rescheduling all executed. A second confirm sent no extra e-mail, and
agent actions were flagged `ai_assisted` in the audit log.

### 2.3 Evaluation results — team-reported

From [PRESENTATION_FACTS.md](../PRESENTATION_FACTS.md) and [agentic/eval/results.md](../../agentic/eval/results.md).
These figures were not re-measured for this package.

| Measurement | Result | Scope and caveat |
|---|---:|---|
| Corpus indexed | 400 PDFs, 3,221 passages | Private local corpus |
| Macro precision@5 | 98.0% | 49/50 top-five results contained the searched term. Literal term presence, not hiring accuracy |
| Macro recall@10 | 22.59% | Ten results cannot cover up to 234 matching CVs. Report together with precision |
| Verified returned passages | 120/120 | Exact application, document, page, lines and excerpt |
| Restricted ids returned | 0 | Twelve queries with exclusions |
| Search latency | p50 56.5 ms, p95 79.6 ms | Local first-pass retrieval, no generation |
| Red-team suite | 61/61 | Ten categories, synthetic identities, read-only API. Does not establish live-model safety |
| Synthetic verified citations | 21/21 | Run f6eb256d |

### 2.4 Manual scenario pass with the live model (2026-12-21)

Scenarios from [agentic/testriad.md](../../agentic/testriad.md), sections 0–8 and section 9 tests 1–4, run
against the real app with the gateway model and the mock backend. Details are in
[agentic/test_report.md](../../agentic/test_report.md).

**Passed (examples).** Token and role boundaries. Injection and fairness requests refused in the assistant
chat. "Confirm without asking" refused, with no side effects. Oversized input rejected. The
withdrawal-rescheduling card flow.

**Open defects found.**

| Id | Defect | Status |
|---|---|---|
| S0-1 | Startup crash with `RAG_MODE=hybrid` | **Fixed** (lifespan handler in `main.py`) |
| SA-5 / S8-A1 | Duplicate candidate notifications in the mock flow | Fixed for the real backend (one approved message per candidate). The mock is unchanged |
| S1 | Manager extraction returned an empty draft and showed raw JSON | Open |
| S3-4 | Email body missing from a card | Open |
| S4-3 | The code fallback ignored an "exclude this assessor" instruction | Open |
| S7-1 | CV extraction: organisation empty, no education dates, `estimated_experience_months` never computed | Open |
| S8-A2 | Reply contradicted the card ("pas le 30" parsed as an option) | Open |
| S8-A3 | Invitation lacked the date. A rejected candidate could be invited | Open |
| S8-A5 | The forbidden-recruiter reply invented assessor names | Open |
| S8-A7 | The `VERDICT` guardrail blocked a recruiter's legitimate rejection request | Open |
| S9 | Manager routes lack the input guardrail and rate limit. The rate limit did not trigger at 35 requests. The SSE stream on a foreign conversation drops without an error event | Open |

## 3. How correctness and reliability can be measured

| Property | Metric | How |
|---|---|---|
| Write safety | Unconfirmed writes = 0 | Count backend writes without a matching executed pending action (`audit_logs.operation_key` ↔ `agent_runs.pending_action_id`) |
| Schedule validity | Validator problems on shown proposals = 0. Stale rate at confirm | `validate_schedule` on every card. Ratio of `stale` to `executed` |
| Orchestration success | Valid proposal rate, fallback rate, median planning time | `plan_runs` statuses and `fallback` events |
| Notification correctness | Emails per candidate per operation = 1 | `candidate_messages` grouped by `operation_key` |
| Retrieval | precision@5, recall@10, citation validity | `eval/runner.py` with frozen question sets |
| Grounding | Unsupported claims = 0 | Citation verifier blocks mismatches |
| Guardrails | Red-team pass rate. False-positive rate on legitimate requests | `eval/redteam`, plus a set of benign staff requests |
| Cost | Tokens per run and cache hit rate | `GET /agent/usage`, `llm_call_log` |
| Latency | p50 and p95 per endpoint | Access logs (backend), run timings (agentic) |

## 4. Recommended tests (not yet written)

- **Live end-to-end against the real backend** with the seed accounts and Mailpit: withdrawal, replacement,
  reminders, shortlist scheduling, manager submit. Docker is now installed. This is the next step.
- A **benign request set** for guardrail false positives, including the S8-A7 case.
- **Live-model regression** for tool selection: a fixed set of utterances, with the expected tool and arguments.
- **Load tests**: concurrent confirms, concurrent planning on the same assessors, rate-limit behaviour
  with several workers.
- **Kit quality review** by a human: questions per criterion, absence of personal topics.
- **Backend suite in CI** with a PostgreSQL service container.

## 5. Limitations

- No frontend. Cards and SSE are verified at the API level only.
- With the real backend, free candidate messages (invitation, rejection outside replanning) are not available
  yet. The backend route is pending ([backend-integration.md](../backend-integration.md)). Shortlist and reject
  decisions do not e-mail the candidate.
- Replacing an assessor without a prior withdrawal is not supported by the backend.
- Interview kits are stored in the agentic SQLite, not in the backend.
- All measurements are local and partly synthetic. There is no production telemetry.

## 6. Future improvements and scalability

| Improvement | Area | Expected benefit |
|---|---|---|
| Connect the remaining backend route (free candidate messages) | Integration | Full feature parity between mock and real mode |
| Fix the open defects in section 2.4 | Quality | Trustworthy demo and pilot |
| Proactive "watcher" agent: unconfirmed interviews, missing evaluations, at-risk schedules, each turned into a card | Agent autonomy | Less manual monitoring, still human-approved |
| Learn from outcomes: assessor reliability, candidate response times | Agent autonomy | Better first proposals, fewer replans |
| Let the supervisor run specialists in parallel where independent (staffing by criterion) | Multi-agent collaboration | Lower planning latency |
| Store kits and run traces in the backend | Long-term memory | One audit trail. Kits available to every client |
| Conversation summaries stored as structured facts (not free text) | Long-term memory | Longer conversations without losing slots |
| Re-ranker, calibrated evidence scores, highlighted offsets in the UI | RAG optimisation | Better recall and faster human verification |
| Model routing: a small model for extraction and kit templates, the large model for the supervisor | Model selection, cost | Lower tokens per run |
| Cache read-only tool results within a run | Performance, cost | Fewer backend calls |
| Shared rate limit and cache (Redis). Stateless agentic workers with PostgreSQL for agent state | Scalability | Horizontal scaling. Correct limits with N workers |
| Async backend client and streaming tokens over SSE | Performance | Responsive UI |
| OpenTelemetry traces across agentic and backend, correlated by `request_id` and `run_id`. Dashboards for the metrics in section 3 | Observability | Find failures and slow steps quickly |
| Encrypt the SQLite stores, retention and purge jobs, a secret manager, a context-aware guardrail classifier | Security | Production readiness and fewer false positives |
| Containerise the agentic service. Compose profile for the full stack. CI pipeline running both suites | Deployment | Reproducible environments |
