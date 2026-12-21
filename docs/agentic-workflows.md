# Agentic workflows and model map

These diagrams describe the implementation in `agentic/`. They distinguish the main service from optional
standalone integrations and demos. Mode values reflect this checkout when the diagrams were prepared and can
change with the local `.env`.

## Runtime and models in this checkout

- The current local configuration selects `ai-grid/Qwen/Qwen4-35B-A3B` through an OpenAI-compatible provider.
  It is shared by the conversational assistant, the shortlist supervisor and specialists, and interview-kit
  agents. There is no separate model configured for each agent.
- [get_chat_model() and get_agent_model()](../agentic/app/core/llm.py) route calls through different interfaces:
  prompt-aware structured calls for manager draft extraction, and native tool calling for the action assistant
  and tool-loop agents.
- The code's Groq alternative defaults to `llama-3.3-70b-versatile` in [core/config.py](../agentic/app/core/config.py);
  it is not the model selected by the current local configuration.
- CV passage embeddings use `intfloat/multilingual-e5-small` locally through ONNX
  ([rag/embeddings.py](../agentic/app/rag/embeddings.py)). This is an embedding model, not the chat model.
- Most validation, scheduling, access checks, CV parsing, and message templates are ordinary code. They do not
  call an LLM.
- Current runtime modes are `BACKEND_MODE=mock`, `ORCHESTRATOR_MODE=agents`, and `RAG_MODE=mock`. The diagrams
  mark optional paths; their presence in the code does not mean they are active in this configuration.

## 1. Manager hiring-request assistant

The request assistant asks the model to extract facts from each message, then uses Python to merge and validate
the draft. The model asks follow-up questions about missing details; the manager reviews and confirms before
submission. The optional manager-review adapter is separate: it compares a draft with the manager's own
requests and does not submit it.

```mermaid
flowchart TD
    M[Manager] -->|message| API["/manager/request-assistant/conversations"]
    API --> RA[RequestAssistant]
    RA --> EX["get_chat_model<br/>Configured chat model: Qwen4-35B-A3B<br/>structured DraftUpdate"]
    EX --> CODE["Python: merge draft<br/>discard unsupported skills<br/>find required gaps"]
    CODE --> G{Required details missing?}
    G -->|Yes| ASK["get_chat_model<br/>ask one focused follow-up<br/>max 6 questions"]
    ASK --> M
    G -->|No / question limit reached| REVIEW["Show summary and review"]
    REVIEW --> M
    M -->|correct| API
    M -->|explicit Send to HR confirmation| COMPLETE{Required fields complete?}
    COMPLETE -->|No| BLOCK["Do not submit<br/>show missing required details"]
    BLOCK --> REVIEW
    COMPLETE -->|Yes| SUBMIT["Build HR briefing<br/>similar requests, duplicates,<br/>past outcomes, CV lookup"]
    SUBMIT --> BACKEND["BackendClient<br/>mock by default; HTTP adapter optional"]
    BACKEND --> HR["Hiring request visible to HR"]

    subgraph separate["Separate manager-preview adapter; not mounted in the main app"]
        AUTH["Bearer token and manager identity check"] --> OWN["Read manager's own requests"]
        OWN --> CMP["Rule-based role comparison<br/>no LLM; no submission"]
        CMP --> PREVIEW["Return draft review and comparison"]
    end
    M -. "optional preview integration" .-> AUTH
```

**Code:** [manager/interview.py](../agentic/app/manager/interview.py), [manager/validation.py](../agentic/app/manager/validation.py),
[manager/research.py](../agentic/app/manager/research.py), [tools/ai_tools.py](../agentic/app/tools/ai_tools.py),
[roles/manager_review.py](../agentic/app/roles/manager_review.py).
The manager briefing's CV lookup uses a stand-in tool in the main app; it is separate from the guarded hybrid
evidence API.

## 2. Staff chat assistant and confirmed actions

The model chooses among tools allowed for the user's role. Tools prepare a proposal; only a user's explicit
confirmation executes it. The action handlers—not the model—validate access, check for changed data, and perform
the operation.

```mermaid
flowchart TD
    U["Recruiter, internal evaluator, or assessor"] --> CHAT[ChatAgent]
    CHAT <-->|native tool calls| MODEL["get_agent_model<br/>Configured chat model: Qwen4-35B-A3B"]
    CHAT --> FILTER["Expose role-allowed tools only"]
    FILTER --> PREP["prepare_* action<br/>collect missing fields and validate"]
    PREP --> CARD["Preview / confirmation card<br/>nothing written yet"]
    CARD -->|cancel| CANCEL[Cancel proposal]
    CARD -->|user confirms| RECHECK["Recheck role, permissions,<br/>versions, and current data"]
    RECHECK -->|changed / unauthorized| SAFE["Reject as stale or forbidden"]
    RECHECK -->|valid| EXEC["Execute through BackendClient<br/>idempotency key and audit"]
    EXEC --> RESULT[Return result card to user]

    subgraph actionset["Registered action families"]
        A1["Interview changes:<br/>assessor withdrawal rescheduling<br/>candidate reschedule request<br/>replace assessor<br/>declare unavailability"]
        A2["Recruitment operations:<br/>schedule shortlist<br/>shortlist or reject application"]
        A3["Communications:<br/>draft candidate messages<br/>remind about missing evaluations"]
    end
    PREP --> A1
    PREP --> A2
    PREP --> A3

    CAND["Candidate signed magic link<br/>mock backend only"] -->|confirm attendance| ATTEND["Record attendance confirmation"]
    CAND -->|request another time| CAPI["Parse requested availability"]
    CAPI -->|creates candidate-reschedule proposal| PREP
```

Candidate message bodies use code templates. Candidate attendance confirmation is handled by the signed-link
endpoint; a candidate's request to reschedule becomes a proposal for staff review. Neither path grants the model
authority to make an unconfirmed change. The current public-link implementation returns unavailable with the
HTTP backend; it is implemented against the mock backend.

**Code:** [runtime/agent.py](../agentic/app/runtime/agent.py), [actions/registry.py](../agentic/app/actions/registry.py),
[runtime/action_service.py](../agentic/app/runtime/action_service.py), [api/public_candidate.py](../agentic/app/api/public_candidate.py).

## 3. Shortlist scheduling and interview kits

With `ORCHESTRATOR_MODE=agents`, a Qwen-backed supervisor delegates to three specialist agents. They share the
same configured model, but have different prompts, typed tools, and responsibilities. Code constrains the
specialists' choices and validates the schedule. If the agent plan fails, the code-based planner takes over.

```mermaid
flowchart TD
    START["POST /orchestrations<br/>or chat prepare_schedule_shortlist"] --> INPUT["Resolve assigned open recruitment<br/>week, duration, constraints"]
    INPUT --> SUP["Supervisor agent<br/>Qwen4-35B-A3B<br/>delegates and adapts plan"]
    SUP --> PLAN["Evaluation-plan agent<br/>Qwen4-35B-A3B<br/>reads shortlist, criteria grid, request"]
    PLAN --> STAFF["Staffing agent<br/>Qwen4-35B-A3B<br/>qualified assessors, workload, past evaluations"]
    STAFF --> SCHED["Scheduling agent<br/>Qwen4-35B-A3B<br/>availability, preferences, alternatives"]
    SCHED --> SOLVER["Deterministic slot solver<br/>agent cannot invent times"]
    SOLVER --> VALIDATE["Code validator<br/>criteria, assessors, conflicts, coverage"]
    VALIDATE -->|problems| SUP
    VALIDATE -->|valid proposal| CARD["Preview card<br/>no interview created yet"]
    SUP -->|agent plan fails| FALLBACK["ShortlistScheduling<br/>code-based planner"]
    FALLBACK --> CARD
    CARD -->|user confirms| FRESH["Recheck against fresh backend data"]
    FRESH -->|stale| REJECT["Mark proposal stale; ask user to plan again"]
    FRESH -->|valid| CREATE["Create proposed interviews<br/>idempotent backend operation"]
    CREATE --> KIT["KitAgent per candidate<br/>Qwen4-35B-A3B"]
    KIT -->|optional ask_cv tool| RAG["Candidate-scoped CV search<br/>mock by default; linked hybrid optional"]
    KIT --> CHECK["Validate against criteria<br/>remove personal questions"]
    CHECK -->|model unavailable / invalid| TEMPLATE["Use deterministic question templates"]
    CHECK --> STORE["Store interview kits for assessors"]
    TEMPLATE --> STORE

    subgraph code_mode["If ORCHESTRATOR_MODE=code"]
        CODEPLAN["ShortlistScheduling code planner<br/>criteria, qualified assessors,<br/>availability, deterministic solver"]
    end
    INPUT -. "code mode" .-> CODEPLAN
    CODEPLAN -. "same approval and execution path" .-> CARD
```

The planner also handles candidates who cannot be placed by marking them for availability follow-up. Interview
invitations are a separate candidate-message action; creating the interview does not itself send those
invitations.

**Code:** [orchestration/engine.py](../agentic/app/orchestration/engine.py),
[orchestration/agentic_shortlist.py](../agentic/app/orchestration/agentic_shortlist.py),
[agents/shortlist_crew.py](../agentic/app/agents/shortlist_crew.py),
[orchestration/shortlist.py](../agentic/app/orchestration/shortlist.py),
[orchestration/kits.py](../agentic/app/orchestration/kits.py).

## 4. CV intake, indexing, and evidence search

CV ingestion is a separate service/CLI, not a route automatically mounted by the main application. Hybrid
evidence search is also a separate API. The current main-app `RAG_MODE=mock` does not use the linked hybrid
index.

```mermaid
flowchart LR
    PDF["PDF source<br/>inbox scan/watch, upload,<br/>or document.created event"] --> VERIFY["Check PDF, size, SHA-256,<br/>and server-managed mapping"]
    VERIFY --> PARSE["Local PDF parsing and extraction<br/>profile, sections, evidence"]
    PARSE --> ASSIST{"Optional budgeted<br/>assisted extraction?"}
    ASSIST -->|No, default| CACHE["SQLite profile cache<br/>schema, prompt, model provenance"]
    ASSIST -->|Yes| CUES["Send allowlisted technology cues,<br/>section/page metadata, and schema"]
    CUES --> GW["Optional ETIC gateway<br/>Qwen4-35B-A3B"]
    GW --> CACHE
    CACHE --> MAPPED{"Authoritative application/document<br/>mapping available?"}
    MAPPED -->|No| STAGING["Private staging index<br/>not available to scoped live search"]
    MAPPED -->|Yes| CHUNK["Split passages by page,<br/>section, and line"]
    CHUNK --> EMBED["Local ONNX embeddings<br/>multilingual E5 small"]
    EMBED --> INDEX["Linked Chroma + SQLite FTS5 index"]
    INDEX --> IMPORT{"Backend import configured?"}
    IMPORT -->|No| PRIVATE["Private local index"]
    IMPORT -->|Yes| BACKEND["Optional idempotent profile import"]

    subgraph evidence["Separate guarded evidence API"]
        USER["Authenticated user"] --> AUTH["Backend-derived role and<br/>current application scope"]
        AUTH --> CRITERIA["Parse and check rubric criteria"]
        CRITERIA --> RETRIEVE["Search Chroma vectors and SQLite FTS5<br/>scope applied before ranking"]
        RETRIEVE --> RRF["Hybrid ranking and evidence checks"]
        RRF --> CITE["Verify source lines and metadata<br/>before returning citations"]
        CITE --> RENDER["Local English/French answer"]
        RENDER -. "optional" .-> ORDER["Qwen may reorder anonymous<br/>verified claims only"]
        ORDER --> OUT["Return evidence, citations,<br/>and explicit gaps"]
        RENDER --> OUT
    end
    INDEX --> RETRIEVE
```

The embedding model is local; it does not send CV text to a chat model. Model-assisted extraction is opt-in and
limited to selected cues. The optional answer model does not create claims or citations. `RAG_MODE=hybrid` exists
as an optional main-app path, but the current local configuration uses `mock`; validate hybrid startup before
enabling it.

**Code:** [ingestion/triggers.py](../agentic/app/ingestion/triggers.py),
[ingestion/service.py](../agentic/app/ingestion/service.py), [rag/embeddings.py](../agentic/app/rag/embeddings.py),
[rag/hybrid.py](../agentic/app/rag/hybrid.py), [rag/guarded.py](../agentic/app/rag/guarded.py),
[rag/answers.py](../agentic/app/rag/answers.py).

## 5. Supporting review, history, and evaluation

These supporting paths should not be confused with the main chat or scheduling workflows. Manager preview is a
separate read-only integration. Recruitment history/action routes are local mock-backend tooling. Evaluation and
red-team commands exercise the system; they do not perform recruitment actions.

```mermaid
flowchart TD
    DRAFT["Manager draft"] --> AUTH["Separate manager API<br/>verify bearer identity and ownership"]
    AUTH --> HISTORY["Read own requests and selected postings"]
    HISTORY --> COMPARE["Rule-based title, skills,<br/>responsibility, location comparison"]
    COMPARE --> PREVIEW["Return preview only<br/>no create, submit, or approval"]

    HR["Authorized mock HR/recruiter test client"] --> VERSION["Read version history<br/>or consistency report"]
    VERSION --> SNAP["Snapshots, comments,<br/>approvals, rubric/evaluation links"]
    HR --> POST["Propose posting change"]
    POST --> CONFIRM["Explicit confirmation"]
    CONFIRM --> CHECK["Recheck access and expected version"]
    CHECK --> WRITE["Mock write and audit record"]

    CODE["Evaluation / red-team scripts"] --> SYNTH["Synthetic questions, fixtures,<br/>and frozen labels"]
    SYNTH --> RUN["Local measurement and security checks"]
    RUN -. "optional live model run" .-> MODEL["Configured chat model<br/>Qwen4-35B-A3B"]
```

Run history and action traces are cross-cutting: they record who initiated a run, the steps/tools, status, and
confirmation outcome. They are not a separate decision-making agent.

**Code:** [roles/manager_review.py](../agentic/app/roles/manager_review.py),
[mock_backend/agent.py](../agentic/app/mock_backend/agent.py), [audit.py](../agentic/app/audit.py),
[eval/](../agentic/eval/).
