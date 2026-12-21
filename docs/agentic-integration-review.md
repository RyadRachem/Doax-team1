# Doxa agentic service integration review

For the current backend API and F8 comparison, see [Backend and agent handoff](backend-agent-handoff.md). The Ryad review below describes his earlier isolated snapshot.

## A. Git and Ryad's work

Reviewed `origin/agentic-ryad` at `985ef6bbaa0c6faf5911756e9ab465174db59911` against `origin/main` at `d083c0f`. The review used a temporary Git archive. No merge, checkout, changes to Ryad's files or new tracking branch were needed. The local branches were `agentic-fadoua` and `main` at `d083c0f`. Fadoua's implementation was in the working tree. The other fetched branch was `origin/firstinterface` at `183b74c`.

### Changed files

Git reports 37 changed paths and 2,001 insertions in one commit, “Add hiring request assistant for managers (agentic service)”. Paths below are relative to `agentic/` except the backend contract.

| Files | Responsibility |
|---|---|
| `.env.example`, `.gitignore`, `requirements.txt`, `README.md` | Configuration, local storage exclusions, dependencies, setup |
| `app/main.py`, `app/api/manager.py`, `app/api/hr.py` | FastAPI factory, health route, manager conversations and HR request views |
| `app/core/config.py`, `exceptions.py`, `llm.py`, `permissions.py` | Pydantic Settings, typed errors, LangChain model factory, development identity headers |
| `app/database/connection.py`, `app/memory/conversations.py` | SQLite conversations, messages, draft state and simulated submissions |
| `app/manager/interview.py`, `draft.py`, `prompts.py`, `validation.py`, `research.py` | Dialogue, incremental draft updates, prompts, completeness checks and HR briefing |
| `app/schemas/conversation.py`, `app/schemas/recruitment.py` | Request and response types, skill classifications, draft, review and briefing |
| `app/tools/ai_tools.py`, `backend_client.py`, `mock_data.py` | Placeholder matching, backend protocol, SQLite mock, HTTPX adapter and fixtures |
| `tests/conftest.py`, `tests/manager/test_conversation_flow.py`, `test_draft_and_validation.py` | Scripted model, API tests and draft checks |
| `app/__init__.py`, package markers in `app/{api,core,database,manager,memory,schemas,tools}`, `tests` and `tests/manager` | Python packages. Git detects the old empty `.gitkeep` as renamed to the first marker. |
| `../docs/agentic-contracts.md` | Proposed login and hiring request contracts |

### What works in the snapshot

The manager can start, list, reopen, rename or archive conversations and send corrections. The model is asked to extract a Pydantic `DraftUpdate` using function calling. A Python workflow merges changes, checks missing information, and can ask a follow-up. It supplies the draft plus ten recent messages. The default limit is six questions. After that, the draft can be shown for review even if incomplete. Missing required fields still block sending. English and French prompts are available. Parts of the review and HR output remain French.

Submission requires a confirmation flag. Repeated clicks after a successful save return the recorded request ID. The assistant prepares warnings and an HR briefing with similar requests, open recruitments, past outcomes and example CV matches. HR can list and read requests. HR approval, rejection and return for clarification are outside this implementation.

The default model is Groq `llama-3.3-70b-versatile`. The alternate provider uses `langchain-openai` and the OpenAI-compatible interface. The workflow uses ordinary Python control flow, Pydantic, SQLite, FastAPI, LangChain, HTTPX and pytest. There is no LangGraph workflow in this commit.

### Findings and integration risks

All 23 snapshot tests passed using a scripted LLM and mock backend. This validates the tested workflow only. The following paths and line numbers refer to the reviewed commit.

| Priority | Evidence | Recommended change |
|---|---|---|
| High | `app/core/config.py:35` falls back to a Groq key in gateway mode. Reproduced with a synthetic key. `app/manager/interview.py:101` logs a provider exception excerpt. | Select credentials by provider. Fail closed when a key is absent. Log safe error categories only. |
| High | `app/core/permissions.py:26` trusts caller-supplied development identity and role headers. | Use trusted backend identity and application scope before exposing records. Do not expose the staging collection. |
| High | `app/tools/ai_tools.py:48` uses ten fictional candidates even when the HTTP backend is selected. The manager submission response also contains the briefing. | Enforce authorization before computing counts or examples. Separate manager and HR responses before returning any real CV references. |
| High | `app/tools/backend_client.py:94` and `app/tools/ai_tools.py:33` expect flat role rows. The HR list expects nested `SubmittedRequest` objects from the same route. | Agree on one shape or separate the summary and detail endpoints. Add an HTTP contract test. |
| High | `app/manager/interview.py:129,179` stores the manager's message, assistant reply, draft and backend submission in separate operations. Locks are process-local. | Save each local turn atomically. Use a backend idempotency key bound to the reviewed draft version for retries and concurrent workers. |
| Medium | `app/manager/draft.py:107` uses substring matching. A direct check retained Java when only JavaScript was supplied. | Use token boundaries, aliases, and supporting message IDs. Handle explicit negation. |
| Medium | `app/manager/research.py:16,44` computes similarity only at submission. The first filled outcome is described as the latest without verified ordering. A direct check described a zero-day fill as unfilled. | Compare roles before confirmation. Use dated, sorted records and handle zero and missing durations independently of the filled flag. |
| Medium | `app/manager/validation.py` accepts a draft without department or business reason, confirmed locally. The draft has a single location, no position allocation by city, and no dedicated education field. | Confirm required fields with HR and the backend team. Add multi-location allocations if the annex scenario is in scope. |
| Medium | The mock comparison uses 60% title-word overlap and 40% skill overlap. Open duplicate checks use title overlap and department. The mock store of new submissions is separate from the comparison fixtures. | Query current authorized records and explain differences in responsibilities, requirements, location and status. |
| Medium | `app/main.py` accepts injected settings but the default LLM factory reads global settings. The SDK and outer wrapper may both retry. | Inject a provider configured from the same settings. Bound the total attempts and do not retry authorization or exhausted-quota errors. |

## B. Gateway on Fadoua's branch

`app/core/gateway.py` accepts explicit chat messages, sends an HTTPX POST to `https://ai-gateway.etic-club.com/v1/chat/completions` for `ai-grid/Qwen/Qwen4-35B-A3B`, and reads the first assistant message. It uses only `LLM_API_KEY` from the process environment or `agentic/.env`. The environment overrides the file. Redirects and automatic retries are disabled. Response bodies, prompts and keys are not logged. Provider-side usage and the remaining team quota are unknown.

`scripts/check_gateway.py` sends a single greeting. `app/extraction/review.py` and `scripts/extract_profiles.py` add an optional gateway path for conflicts while preserving local and Groq modes. Only anonymous cues and allowed labels enter the review request. Python validates the returned labels and retains the original evidence. Invalid or unavailable verdicts fall back to mention-only. The option does not change the deterministic ingestion cache.

The gateway shares configuration names with Ryad's branch. His existing LangChain factory remains in the separate snapshot. A successful text response alone cannot establish support for his structured function calls.

### Verification in this workspace

| Check | Outcome |
|---|---|
| Isolated Ryad snapshot | 23 manager tests passed with fake model and backend. The review used the project interpreter and an isolated pytest install. |
| Fadoua's branch | 9 gateway tests, 36 extraction tests and 10 vector tests passed. The gateway tests use HTTPX mock transport. |
| Local five-CV review | Five parsed, zero model calls and zero failures. |
| Live endpoint with the example greeting and no credentials | HTTP 401. This confirms the authentication boundary only. |
| Configured smoke test | Stopped locally because the organizer key was absent. The supplied token was a placeholder. Successful generation, model availability, tool calling and quota balance remain unverified. |

## C. Current status

Fadoua's working tree provides PDF parsing, structured draft profiles, cited skill evidence, local caching, exports and multilingual E5/Chroma indexing. Real application mappings and trusted permissions are still needed. The staged index cannot serve live recruiter queries. Ryad's `compare_roles(draft, user, backend)` and `search_cvs(must_haves, user)` are useful integration points, with shapes different from the previously planned public search functions.

## D. Integration order

1. Reconcile the two versions of `agentic/.env.example` and `agentic/requirements.txt` in a reviewed integration branch. Fadoua's requirements file is currently untracked and would collide with Ryad's added file. Preserve both teams' work before switching branches.
2. Align provider selection, verify an authenticated text request and test structured `DraftUpdate` extraction separately. Keep one configuration source and one retry policy.
3. Agree on the backend's identity, authorization, hiring request and document mapping contracts. Test with five linked CVs before exposing retrieval.
4. Show role comparisons before submission. Replace the mock tools behind adapters. Distinguish evidence-based matches from simple mentions. A top-k vector query cannot give an exhaustive count.
5. Implement hybrid search, recruitment scheduling and confirmation workflows independently after these interfaces are stable.

## E. Commands for Windows CMD

From the current workspace with the existing virtual environment active, edit only the local `agentic/.env` to add the raw organizer value for `LLM_API_KEY`. Keep the other keys intact. The endpoint and model have built-in defaults. The last two commands below require gateway access.

```cmd
cd /d "%USERPROFILE%\Desktop\agentic\Doax-team1\agentic"
python -m unittest discover -s tests/gateway -v
python -m unittest discover -s tests/extraction -v
python -m unittest discover -s tests/rag -v
python -m scripts.extract_profiles --limit 5
python -m scripts.check_gateway
python -m scripts.extract_profiles --limit 100 --gateway --max-calls 1
```

The optional profile review only calls the provider when there is conflicting evidence. Use the smoke check to test connectivity.

To reproduce the teammate review in a separate new directory from the same CMD session, use the pinned commit. The virtual environment here is separate from Fadoua's.

```cmd
cd /d "%USERPROFILE%\Desktop\agentic\Doax-team1"
git fetch origin
git branch -avv
git diff --name-status origin/main...985ef6b
set "RYAD_REVIEW=%TEMP%\doxa-ryad-%RANDOM%-%RANDOM%"
mkdir "%RYAD_REVIEW%"
git archive --format=tar 985ef6b agentic docs | tar -xf - -C "%RYAD_REVIEW%"
cd /d "%RYAD_REVIEW%\agentic"
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest -q tests/manager
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

Use the local API documentation at http://127.0.0.1:8001/docs. The manager dialogue requires model configuration in that isolated environment. Only use mock data until provider routing and development authentication are resolved.
