# Document 3 — Agentic AI architecture and workflows

## 1. Agent inventory

The service has four kinds of LLM-driven components. They all use the same configured model through
`get_agent_model()` or `get_chat_model()`. They differ in prompts, tools, limits and authority.

| Agent | Kind | Tools | Ends with | Limits | File |
|---|---|---|---|---|---|
| **Request assistant** | Structured extraction plus a follow-up question | None. Code merges and validates the draft | A draft summary, or one question | At most 6 questions | [manager/interview.py](../../agentic/app/manager/interview.py) |
| **Chat agent** | Tool loop | Read tools and `prepare_*` tools, filtered by role | A final answer, plus cards | 8 tool calls, 60 s, 30,000 tokens. The same call twice stops the loop | [runtime/agent.py](../../agentic/app/runtime/agent.py) |
| **Supervisor** | `ToolLoopAgent` | `ask_evaluation_plan_agent`, `ask_staffing_agent`, `ask_scheduling_agent`, `submit_for_approval`. Finishes with `stop_planning` | `submitted` or stop | 10 calls, 80,000 tokens, within the run deadline | [agents/shortlist_crew.py](../../agentic/app/agents/shortlist_crew.py) |
| **Evaluation-plan agent** | `ToolLoopAgent` | `get_shortlist`, `get_grid`, `get_request` | `report` (validated) | 8 calls, 40,000 tokens | same |
| **Staffing agent** | `ToolLoopAgent` | `find_assessors`, `get_workload`, `get_past_evaluations` | `report` | 8 calls | same |
| **Scheduling agent** | `ToolLoopAgent` | `get_availability`, `propose_slots` (solver), `mark_to_contact`, `remove_slots`, `check_plan` | `report` | 8 calls | same |
| **Kit agent** | Generator with one optional tool | `ask_cv`, scoped to one candidate | Questions per criterion | Time-bounded. Falls back to a template | [agents/kit_agent.py](../../agentic/app/agents/kit_agent.py), [orchestration/kits.py](../../agentic/app/orchestration/kits.py) |

**No agent can write.** The chat agent's write-like tools are named `prepare_*`, and they only produce a
proposal. The supervisor's `submit_for_approval` only submits the plan to the validator and pauses the run.
The only execution paths are the HTTP routes `POST /actions/{id}/confirm` and `POST /actions/{id}/cancel`,
which a human calls by clicking a card button.

## 2. General agentic workflow (A)

```mermaid
flowchart TD
    IN["1. User message<br/>(HTTP or SSE)"] --> AUTH["2. Identity<br/>Bearer → GET /auth/me<br/>role from backend"]
    AUTH --> GUARD["3. Input processing<br/>length, injection flag,<br/>conversation ownership"]
    GUARD --> CTX["4. Context assembly<br/>system prompt for role + today<br/>last 10 messages<br/>open drafts and proposals"]
    CTX --> TOOLS["5. Tool selection set<br/>role filter (+ HTTP_TOOLS filter<br/>when the real backend is used)"]
    TOOLS --> LLM["6. Reasoning<br/>model decides: answer or tool call(s)"]
    LLM -->|"tool call"| VAL["7. Validate arguments<br/>(Pydantic model of the tool)"]
    VAL -->|"invalid / unknown tool"| OBS
    VAL --> EXEC["8. Execute tool in code<br/>reads with user's token<br/>prepare_* builds a proposal"]
    EXEC --> OBS["9. Observation<br/>result wrapped in data tags<br/>card collected if any"]
    OBS --> BUD{"10. Budget OK?<br/>calls, time, tokens,<br/>no repeated call"}
    BUD -->|yes| LLM
    BUD -->|no| STOP["Stop with reason<br/>keep valid cards"]
    LLM -->|"final text"| CHECK{"11. Claims a card<br/>that does not exist?"}
    CHECK -->|"yes, once"| NUDGE["Corrective note<br/>to the model"] --> LLM
    CHECK -->|no| OUT["12. Output check<br/>secrets, verdicts,<br/>false 'done' claims"]
    STOP --> OUT
    OUT --> RESP["13. Response<br/>message + cards + steps"]
    RESP --> HUMAN{"14. Human"}
    HUMAN -->|"Confirm"| CONFIRM["Action service executes<br/>(section 4)"]
    HUMAN -->|"Cancel / ignore"| NOCHANGE["Nothing changes<br/>(proposal expires after 15 min)"]
```

| Step | What happens | Code |
|---|---|---|
| 1 | `POST /assistant/conversations/{id}/messages`, or the `/stream` variant that emits SSE events | [api/assistant.py](../../agentic/app/api/assistant.py) |
| 2 | The token is resolved through the backend. Roles are never taken from headers or the request body | [core/permissions.py](../../agentic/app/core/permissions.py) |
| 3 | The conversation must belong to the caller. Text that looks like an injection is logged. Oversized input is rejected | [guardrails/](../../agentic/app/guardrails), [runtime/tracing.py](../../agentic/app/runtime/tracing.py) |
| 4 | `build_system_prompt(role, today, open_actions)`. Older context is carried by the persisted drafts, not by a long history | [runtime/prompts.py](../../agentic/app/runtime/prompts.py) |
| 5 | `tools_for(user)` builds the read tools and the `prepare_*` tools allowed for the role | `ChatAgent.tools_for` |
| 6-9 | Native tool calling. Each tool result goes back to the model as untrusted `<data>` | `ChatAgent._run`, `_run_tool` |
| 10 | `RunBudget` enforces the limits. A repeated identical call is treated as a loop | [runtime/budget.py](../../agentic/app/runtime/budget.py) |
| 11 | If the model talks about a "card" or "proposal" that does not exist, a corrective note is added once | `NUDGE` in `runtime/agent.py` |
| 12 | `output_check` blocks secrets, protected attributes, hiring verdicts and claims such as "I have sent…" | [guardrails/\_\_init\_\_.py](../../agentic/app/guardrails/__init__.py) |

## 3. Tool calling workflow (C)

```mermaid
sequenceDiagram
    autonumber
    participant M as Model
    participant A as ChatAgent
    participant T as Tool (code)
    participant S as ActionService
    participant B as Backend client
    M->>A: tool_call prepare_reschedule_after_withdrawal {assessor:"Mehdi", date:"2026-12-29"}
    A->>A: tool allowed for role? args valid (Pydantic)? budget ok?
    A->>T: run(user, conversation, args)
    T->>S: prepare(user, conversation, action_type, params)
    S->>S: merge with existing draft, clean, list missing slots
    alt information missing
        S-->>M: {status:"missing", missing:["Motif…"]}
        Note over M: asks the user one question
    else complete
        S->>B: read interviews, assessors, unavailability (user's token)
        B-->>S: fresh data
        S->>S: spec.prepare → deterministic plan (no write)
        S->>S: save proposal, TTL 15 min, card with confirm/cancel URLs
        S-->>M: {status:"ready", note:"card shown, nothing changed yet"}
    end
    M-->>A: final answer that tells the user to review the card
```

Tool results influence later decisions in three ways:

1. **Status-driven dialogue.** `missing`, `ambiguous` (with options), `not_found`, `blocked`, `invalid` and
   `nothing_to_do` each lead the model to a specific next move. The `PrepareOutcome.for_model()` payload says
   what to tell the user.
2. **Slot filling across turns.** Parameters are merged into a persisted draft, so "Mehdi" in one message
   and "on the 29th" in the next produce one complete proposal.
3. **Supersession.** Preparing the same action type again replaces the waiting proposal, which is marked
   `superseded`. Only one live card per action type exists in a conversation.

## 4. Decision making and confirmation (agent decision workflow)

```mermaid
stateDiagram-v2
    [*] --> draft: prepare (slots missing)
    draft --> draft: more information
    draft --> awaiting_confirmation: prepare (complete, plan valid)
    awaiting_confirmation --> superseded: user changes the request
    awaiting_confirmation --> expired: 15 min without a click
    awaiting_confirmation --> cancelled: Cancel
    draft --> cancelled: Cancel
    awaiting_confirmation --> executing: Confirm (atomic, one winner)
    executing --> executed: success
    executing --> stale: data changed since preview
    executing --> failed: backend or business error
    executed --> [*]
    stale --> [*]
    failed --> [*]
```

At **confirm time** ([runtime/action_service.py](../../agentic/app/runtime/action_service.py)):

1. The action must belong to the caller, and the caller's role must be unchanged.
2. Permissions are checked again. A role that has lost access is refused.
3. `begin_execution` is one SQL `UPDATE … WHERE status = 'awaiting_confirmation'`. A double click or two
   tabs cannot both execute.
4. `spec.execute` **recomputes the plan with fresh data** and compares it with the preview. Any difference
   raises `StaleDataError`, and the user is asked to prepare again.
5. Writes use the pending action id as the idempotency key, so a retried call cannot create anything twice.

## 5. Multi-agent collaboration: shortlist scheduling (B)

```mermaid
flowchart TD
    START["prepare_schedule_shortlist<br/>or POST /orchestrations"] --> ENG["Engine.start<br/>workflow = orchestrated_shortlist"]
    ENG --> SUP["SUPERVISOR"]
    SUP -->|"ask_evaluation_plan_agent"| EP["EVALUATION-PLAN AGENT<br/>get_shortlist · get_grid · get_request"]
    EP -->|"report: criteria per interview"| V1{"Code check:<br/>criteria ∈ grid?"}
    V1 -->|ok| WS[("Shared workspace<br/>ctx.state")]
    V1 -->|"no: safe default<br/>+ note to supervisor"| WS
    SUP -->|"ask_staffing_agent"| ST["STAFFING AGENT<br/>find_assessors · get_workload ·<br/>get_past_evaluations"]
    ST -->|"report: pools, exclusions"| V2{"Code check:<br/>assessors qualified?"}
    V2 --> WS
    SUP -->|"ask_scheduling_agent"| SC["SCHEDULING AGENT<br/>get_availability · propose_slots ·<br/>mark_to_contact · remove_slots · check_plan"]
    SC -->|"propose_slots"| SOLVER["Deterministic solver<br/>scheduling/shortlist_planner.py"]
    SOLVER --> WS
    WS --> SUP
    SUP -->|"submit_for_approval"| VAL{"validate_schedule<br/>criteria, qualification,<br/>conflicts, hours, coverage"}
    VAL -->|"problems → back to supervisor"| SUP
    VAL -->|valid| PAUSE["Run paused: awaiting_approval<br/>card shown"]
    SUP -->|"stop_planning / limit / error"| FB["Fallback:<br/>code workflow ShortlistScheduling"]
    FB --> PAUSE
    PAUSE -->|Confirm| RE["Recheck with fresh data<br/>(validator again)"]
    RE -->|problems| STALE["Stale: plan again"]
    RE -->|ok| CREATE["after_approval: create interviews<br/>(idempotent, backend invites)"]
    CREATE --> KITS["Kit agents per candidate<br/>questions per criterion"]
    KITS --> KV{"Code check:<br/>criteria match, 2-3 per criterion,<br/>no personal topics"}
    KV -->|"invalid / timeout"| TPL["Template kit"]
    KV --> STORE[("KitStore → assessors")]
    TPL --> STORE
```

**Responsibilities and communication.**

- Agents never call each other directly. The supervisor delegates through tools, and each specialist returns
  a **validated Pydantic report** through its finish tool.
- Specialists write to a shared workspace (`ctx.state`) only through code that checks their output. Criteria
  must exist in the grid. Assessors must hold the skill. Slots can only come from `propose_slots`, which
  calls the solver.
- The supervisor sees summaries and decides the next delegation. If the validator rejects the plan, the
  problems come back as a tool result, so the supervisor can ask the scheduling agent to fix them.
- Every delegation, report and rejection is logged as a trace event (`kind="agent"`), which feeds the "what I
  did" panel ([orchestration/engine.py](../../agentic/app/orchestration/engine.py) `trace()`).

**Code-mode workflow** (`ORCHESTRATOR_MODE=code`, also used as the fallback): steps `shortlist`, `criteria`,
`assessors`, `availability` and `schedule` run before approval. `create` and `kits` run after approval. When
the `schedule` step is blocked, the **replanner** ([orchestration/shortlist.py](../../agentic/app/orchestration/shortlist.py)
`replan`) extends the search to the next week, at most `MAX_WEEKS`. A candidate whose availability lies
outside working hours is marked "to contact", because more days will not help. The engine allows at most 3
replans and 15 step executions. Planning is limited to 30 s (240 s for the agent team), and the
after-approval phase to 120 s.

## 6. Planning engine (planner, executor, replanner)

```mermaid
flowchart LR
    P["Planner<br/>workflow.plan(params)<br/>→ ordered StepDefs"] --> X["Executor<br/>runs 'plan' steps"]
    X -->|"done"| X
    X -->|"blocked"| R["Replanner<br/>workflow.replan()<br/>changes state, picks retry step"]
    R -->|"retry from step"| X
    R -->|"None / limit"| F["failed / stopped"]
    X -->|"finished"| N["nothing_to_do"]
    X -->|"all plan steps done"| W["awaiting_approval<br/>(persisted in plan_runs)"]
    W -->|"resume after Confirm"| Y["Executor<br/>'after_approval' steps<br/>(no limit stop: first step writes)"]
    Y --> C["completed"]
```

Design notes:

- The **limits apply only while planning**. After approval, stopping halfway would leave the backend half
  updated. Those steps bound their own time instead: kit writing falls back to templates when the model is slow.
- `signature(state)` is a JSON-friendly summary of what approval would do. Comparing signatures detects a
  proposal that has changed.
- Runs are persisted in `plan_runs`, so a pause can last until the card expires and can be inspected through
  `GET /orchestrations/{run_id}`.

## 7. Database interaction workflow (D)

```mermaid
sequenceDiagram
    participant U as User
    participant AG as Agentic service
    participant L as Local SQLite
    participant BE as Backend API
    participant PG as PostgreSQL
    U->>AG: message
    AG->>L: load conversation (owner check), last 10 messages, open actions
    AG->>BE: GET reads (user's token)
    BE->>PG: scoped SELECT (assignments in force)
    PG-->>BE: rows
    BE-->>AG: JSON (UTC)
    AG->>AG: convert to local time, plan in code
    AG->>L: save draft / proposal (pending_actions), trace (agent_runs, ai_action_log)
    AG-->>U: card
    U->>AG: Confirm
    AG->>L: atomic status → executing
    AG->>BE: fresh reads, then POST with Idempotency-Key
    BE->>PG: transaction: row locks, overlap checks, insert/update, audit_logs, email_log
    PG-->>BE: commit
    BE-->>AG: result
    AG->>L: status → executed (+ result card), trace updated
```

The agentic service **never touches PostgreSQL directly**. Its own SQLite holds conversations, proposals,
runs, kits, caches and traces. Document 4 describes both stores.

## 8. Error handling and recovery (E)

```mermaid
flowchart TD
    E0{"Failure type"} -->|"model unreachable / timeout"| E1["LLMUnavailableError → 503<br/>agent team: fallback to code planner<br/>kits: template"]
    E0 -->|"invalid tool arguments"| E2["{status:'invalid'} returned to the model<br/>it can retry or ask the user"]
    E0 -->|"tool not allowed for role"| E3["{status:'forbidden'} — refused in code"]
    E0 -->|"tool raises"| E4["{status:'error'} — conversation continues<br/>exception logged"]
    E0 -->|"missing information"| E5["{status:'missing'} — one question at a time"]
    E0 -->|"ambiguous name"| E6["{status:'ambiguous', options}"]
    E0 -->|"budget / loop"| E7["Stop with reason, keep valid cards"]
    E0 -->|"data changed before confirm"| E8["StaleDataError → action 'stale'<br/>ask to prepare again"]
    E0 -->|"double click"| E9["Atomic transition: one execution,<br/>second click sees the outcome"]
    E0 -->|"backend 401/403/404/409/422"| E10["Typed AgentError with the backend's message"]
    E0 -->|"backend down / 5xx / 429"| E11["BackendUnavailable — no partial write assumed"]
    E0 -->|"partial two-step write<br/>(withdrawal ok, unavailability fails)"| E12["Reported explicitly:<br/>withdrawal recorded, unavailability not"]
    E0 -->|"unsafe output"| E13["Chat answer: Blocked → 400 refusal<br/>versioned-prompt call: GatewayError → 503"]
```

The recovery rule is **never retry a confirmed write blindly**. Idempotency keys make an identical retry
safe. A retry with different content is a new proposal.

## 9. End-to-end user journey (F): an assessor withdraws

This is the reference scenario from the specification. It runs against the mock backend and the real one.

```mermaid
sequenceDiagram
    autonumber
    actor IE as Internal evaluator
    participant AG as Agentic service
    participant LLM as Model
    participant BE as Backend
    actor C as Candidates
    IE->>AG: "Mehdi ne peut pas venir le 29, motif : formation"
    AG->>LLM: system prompt + tools (role internal_evaluator)
    LLM->>AG: prepare_reschedule_after_withdrawal {assessor, date, reason}
    AG->>BE: GET /evaluation/replanning, interviews, suggestions (dry_run apply)
    BE-->>AG: affected interviews + eligible substitutes
    AG->>AG: plan: substitute same slot, else new slot, else ask candidate<br/>one email draft per candidate in CV language
    AG-->>IE: card: 2 changes, 2 emails (exact text), Confirm / Cancel
    IE->>AG: POST /actions/act_x/confirm
    AG->>BE: recompute (dry run) → identical? yes
    AG->>BE: POST /evaluation/replanning/apply<br/>{changes, messages, approval{sha256, approved_by}}<br/>Idempotency-Key: act_x
    BE->>BE: verify hash + approver, apply all-or-nothing
    BE->>C: exactly one email each, signed confirm/reschedule links
    BE-->>AG: applied
    AG-->>IE: result card "2 entretiens mis à jour, 2 e-mails envoyés"
```

## 10. Manager request assistant

```mermaid
flowchart TD
    M["Manager message"] --> X["LLM: extract DraftUpdate<br/>(structured, versioned prompt)"]
    X --> MERGE["Code: merge into draft<br/>drop skills the manager never wrote"]
    MERGE --> GAPS["Code: find_gaps<br/>(ordered by HR importance)"]
    GAPS -->|"gaps and questions < 6"| ASK["LLM: one natural question"]
    GAPS -->|"none / limit"| SUM["Summary card"]
    SUM -->|"Send to HR (confirm=true)"| CHECK{"Complete?"}
    CHECK -->|no| GAPS
    CHECK -->|yes| BRIEF["HR briefing: similar requests,<br/>open duplicates, past outcomes"]
    BRIEF --> SUBMIT["Backend: reuse own draft (PATCH) or POST /requests,<br/>then POST /requests/{id}/submit"]
```

The anti-hallucination rule is in code: `drop_invented_skills` ([manager/draft.py](../../agentic/app/manager/draft.py))
removes any skill whose words do not appear in the manager's own messages.

## 11. Context and memory

| Layer | Content | Lifetime | Store |
|---|---|---|---|
| Short-term | The last 10 messages given to the model | Per turn | `messages` |
| Working memory | Drafts and proposals with the slots already filled | Until executed, cancelled or expired (15 min after ready) | `pending_actions` |
| Task memory | Orchestration state, steps and events | The run | `plan_runs` |
| Shared workspace | Specialist results inside one run | The run | `ctx.state`, persisted with the run |
| Long-term domain data | Requests, interviews, evaluations | Permanent | Backend PostgreSQL, read fresh each time |
| Audit memory | Runs, tool calls, prompts, tokens | Permanent (retention not yet defined) | `agent_runs`, `ai_action_log`, `llm_call_log` |

There is **no automatic conversation summariser** and no vector memory of conversations. The design keeps
the facts that matter in structured drafts, and it re-reads authoritative data from the backend instead of
trusting what the model remembers.
