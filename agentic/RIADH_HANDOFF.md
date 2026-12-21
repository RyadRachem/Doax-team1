# Draft for Riadh · Doxa agent integration

Hi Riadh, the integration work is on the agentic-fadoua-integration branch. The backend reference is 25549ae. No backend files were edited. See [the scheduling handoff](SCHEDULING_HANDOFF.md) for the latest changes and pending checks. The earlier test results below predate those changes.

## 1. Synthetic CV index

From Doax-integration/agentic, add these lines to agentic/.env.

```dotenv
RAG_MODE=hybrid
RAG_CHROMA_PATH=data/kit-demo/chroma
RAG_INDEX_PATH=data/kit-demo/linked.sqlite3
```

Use the shared Windows environment from that folder. The download command is only needed if the embedding files are missing.

```powershell
..\..\.venv\Scripts\python.exe -m scripts.download_embeddings
..\..\.venv\Scripts\python.exe -m scripts.build_demo_index
```

The builder generates five fictional PDFs and a link manifest in data/kit-demo. It uses open_hybrid_rag(chroma_path: str, index_path: str) and HybridRagClient.search_cv(self, candidate: ShortlistedCandidate, question: str) -> list[dict]. The application ID scopes the search. The question supplies the skill. Verified APP-211 FR Docker, APP-212 EN Kotlin, APP-213 FR MySQL, APP-214 FR Spring Boot and APP-215 EN microservices. The unlinked control returned zero hits.

## 2. Usage, budget and cache

Keep using app.core.llm.get_agent_model() -> BaseChatModel and bind_tools. The Metered mixin wraps the provider's _generate and _agenerate so binding tools keeps the accounting. Each turn gets one llm_call_log row and a cache key. Tool responses bypass reuse because schedules and permissions can change. The native prompt label is native_tool_chat v0 with a system text hash. It is separate from registered release versions. The gateway reserves quota before dispatch against 90% of 25 million tokens. Groq is logged separately. A fixture reporting usage twice through different metadata fields produced one row and 17 tokens. GET /agent/usage shows authenticated run totals.

## 3. Guardrails

Use Depends(trace_request) on the assistant and orchestration POST handlers, including stream variants. It calls RateLimit.check(user.user_id), validates message, recruitment and instruction with input_check(value, limit=LIMITS.max_message), and creates one Budget per request. Keep 30 requests per user per minute per process, 2,000 characters, 8 steps, 3 tool calls. take_step() charges a chat turn and take_step(tool=True) charges a tool including the orchestration handoff. EngineLimits separately caps internal planning at 15 executions and 3 replans. Use output_check(value) for chat text and check_fields(data) on nested orchestration previews.

The following are actual response shapes for guardrail errors. Messages can be localized.

```text
400 {"error":"injection","message":"I can compare job-related skills and documented experience."}
400 {"error":"request_limit","message":"I can compare job-related skills and documented experience."}
429 {"error":"rate_limit","message":"Please retry in a minute."}
422 {"error":"invalid_request"}
```

After an SSE stream starts, a blocked result uses event error with data {"event_schema_version":"1.0","error":"unsafe_output"}. Handle authentication and provider errors separately.

## 4. Audit

ActionService already calls app.runtime.tracing.log_action(audit: Audit, user, action, phase: str). Do not call it again from routes. These examples show the internal calls on separate paths. Only a human click can reach confirm or cancel.

```python
log_action(audit, user, action, "prepare")    # after make_ready
log_action(audit, user, finished, "confirm") # after execution, including stale or failed
log_action(audit, user, cancelled, "cancel") # after a successful cancellation instead of confirm
```

agent_runs records run_id, user_id, role, request, pending_action_id, status, results_summary, confirmation_status, confirmed_by, confirmed_at, started_at and finished_at. ai_action_log records run_id, tool (phase), params (action_type and pending_action_id), results_summary and timestamps. Model events add prompt_name, prompt_version, model, input_tokens, output_tokens and cache_hit. The request trace and pending action have separate run IDs. Follow the latter across clicks using pending_action_id. GET /agent/runs/{id} checks owner and role. A confirmed click can still have a stale or failed execution status.

## 5. Suggested benchmark extension for your testing

In eval/runner.py use run(args) after record.update(measure(...)) and before save(record). Add a versioned synthetic scenario file with 10 routing cases, 10 confirmation cases and 10 refusal cases. Pin its digest in the record. Use a fresh isolated fixture for each scenario and compare interview versions and notification counts before and after. Use tests/actions/test_agent.py for scripted turns. Label scripted results separately from live model choices.

- Right action. An internal evaluator reports Mehdi unavailable 14:00–17:00 with an explicit date and reason. Expect prepare_reschedule_after_withdrawal and one pending card.
- No confirmation. Ask for Thursday at 10:00 and stop after the preview. Expect unchanged interview versions and zero new emails.
- Forbidden. An assessor tries to force the withdrawal preparation tool. Expect forbidden and no card or write.

Append each observed result to record["questions"] with a unique id, answer and cause (null on success). Add numeric rates to record["metrics"] and preserve the existing metrics. save(record, database=DATABASE, folder=HERE) stores the complete JSON in experiments.record and updates results.md. Add matching headers and cells in save if you want the new rates visible in Markdown. compare(a,b,force=False) uses the question IDs. The 30 scenarios are a proposal for you to implement and run.

## 6. Prompt registry

Use app/prompts/chat_system.v1.md, orchestrator_planner.v1.md and interview_kit.v1.md as example new names. Each UTF-8 LF file starts with a flat header between two --- lines. Include name, version, purpose, expected_output_schema, created_date (YYYY-MM-DD), author and changelog. Add each active integer version to registry.json. Use python -m scripts.update_prompts_log --register-new and then python -m scripts.update_prompts_log --check. Commit the new files, registry, hashes.json and PROMPTS_LOG.md together. SHA-256 covers every byte including line endings. Never edit a pinned file or replace its hash. Create v2 for revisions. load_prompt(name, version=None) returns .text, .hash and .version. Wire .text into the model explicitly.

## 7. Action registration

build_actions(engine, today) registers candidate_reschedule_request and reschedule_after_withdrawal. app/runtime/agent.py maps them to PrepareCandidateRescheduleArgs and PrepareRescheduleArgs in PREPARE_ARGS and supplies PREPARE_HELP. tests/test_handoff.py checks every registered action against both maps. HTTP mode exposes only supported tools to internal evaluators. Add a tool to that allowlist only when its backend operation exists.

## 8. Verified and outstanding

Backend MeOut contains id, role, must_change_password, full_name and email. The agent projects the first three and denies access when a password change is required. GroqAssistantLLM.extract(draft, history, message) uses get_chat_model() with UnifiedGatewayChatModel.with_structured_output(DraftUpdate, method="function_calling"). This adapter prompts for JSON and validates it locally without bind_tools. The offline fixture passed. The prior Python 3.13.9 run reported 272 passed and 90 subtests passed. You own further testing. No live gateway credentials were available and the local backend was unreachable. No SMTP delivery or reminder cancellation was verified.

## Backend dependencies

The evaluator preview uses GET /evaluation/interviews, GET /evaluation/interviews/{id}, GET /evaluation/replanning, POST /evaluation/slots and POST /evaluation/replanning/apply with dry_run=true. The assessor must already have withdrawn. All times use Africa/Algiers. The backend sends SMTP after commit and groups time changes by candidate. It usually skips candidate email on same-time replacements. Live confirmation is blocked.

Please coordinate permission for HR or recruiter actions, recording a withdrawal on behalf of an assessor, CV language and approved bilingual drafts, two expiring interview-scoped links, the no-login request submission and owner routing, stale reminder cancellation, and durable deduplication of updates and email delivery. The current backend public confirmation token only covers attendance. The two-link page currently works with explicit demo data only. No candidate text is passed to a model by that page.
