# Agent service contracts

## Versions

| Contract | Version | Behavior |
|---|---|---|
| Tool schema | 1.0 | request_cv_ingestion(filename) returns status, pending_action_id, filename, size in bytes and duplicate. The host supplies a verified recruiter. |
| Recruitment history tools | 1.0 | check_consistency(recruitment_id) and get_version_history(entity, id) are additive read operations for authorized HR users. |
| Run history | 1.0 | GET /agent/runs/{id} returns an owner-scoped trace. The action proposal and confirmation share a run ID. |
| Event schema | 1.0 | document.created requires type, version, application_id, document_id, filename and document_sha256. The file must already be in the inbox and match the private mapping. |
| Extraction | 1.0 | cv_profiles and candidate_evidence record source_sha256, extraction_schema_version, prompt_version and model. |
| Candidate import proposal | 1.0 | POST /api/internal/candidates/import uses X-API-Key and Idempotency-Key. A 200 or 201 receipt must match the application and document. |
| Chunking | chunk-v1 | Split by page, section and line at 360 characters with zero overlap. |
| Embeddings | intfloat/multilingual-e5-small | Revision 614241f622f53c4eeff9890bdc4f31cfecc418b3, local ONNX. |
| Retrieval | hybrid-v1 | Top 5, reciprocal rank fusion with equal weights and k=60, no reranker. |
| Constraint checks | criteria-v1 | Existing recruiter criteria rules. |

The configuration lives in `app/config/pipeline.yaml`. Bump the affected version for breaking changes and announce them here before release. The event contract currently covers intake only. No public streaming interface is defined here.

## Intake

Run from `Doax-team1/agentic` in PowerShell. Use one writer per data directory. Stop readers during a rebuild. The watcher and the HTTP service are alternative entry points.

```powershell
$py = '..\..\.venv\Scripts\python.exe'
& $py -m scripts.intake scan
& $py -m scripts.intake watch
# Stop with Ctrl+C before switching modes.
& $py -m scripts.intake serve
```

Set INGEST_SERVICE_KEY privately to a random secret of at least 24 characters before serving. The service listens on 127.0.0.1 port 8002. Send a bearer token to POST /agent/ingest with one to ten multipart fields named files, or to POST /agent/events/document.created with JSON. The upload response contains one list per file with one processing result per mapping. Inspect individual statuses even on HTTP 200. Enforce request size limits at the proxy before multipart parsing.

The watcher checks data/inbox every five seconds. Only place preauthorized files there. For confirmation workflows use a separate inbox without a watcher. The host must inject a verified recruiter dependency into create_app to enable POST /agent/ingest/actions?filename=... and POST /agent/ingest/actions/{key}/confirm. Pending actions survive restart for up to five minutes. Confirmation checks the original file digest and target mapping. Never take an actor from model arguments.

PDF limits are 10 MiB and 25 pages. Install eng.traineddata and fra.traineddata from tesseract-ocr/tessdata_fast in data/tessdata for OCR. Use scripts.download_embeddings to provision the pinned encoder. The parser ignores embedded actions. It provides no antivirus scanning. Treat all extracted content as sensitive.

Without --mapping, documents stay in private staging. Use --mapping data/application_map.csv with the authoritative CSV described in INGESTION.md. Only mapped files can enter scoped search. Backend delivery additionally requires IMPORT_API_URL and IMPORT_API_KEY and a compatible server. Retry a failed import by submitting the same document and mapping again. The LLM is off by default. A positive --gateway-budget enables assisted extraction with a per-process token allowance. Only recognized technology terms, page and section labels, and the output schema go to the gateway. Contact details stay local.

## Recovery and reproducibility

```powershell
& $py -m scripts.intake manifest --version 1
& $py -m scripts.intake migrate --folder cvs
& $py -m scripts.intake rebuild --chunk-version chunk-v2
& $py -m scripts.intake rebuild --linked --chunk-version chunk-v2
& $py -m tests.ingestion.api_contract
```

Migration requires original matching PDFs and preserves stored links and previous extraction rows. Supply a gateway budget for older assisted extractions. Review unresolved counts. Historical records and private data in data/intake/profiles.sqlite3 are unencrypted. Intake.remove(application, document) removes a link and refreshes the configured active index. Removing a file from the inbox does not revoke access. Retired collections and history require separate retention controls.

Rebuild uses saved passages or splits saved pages again if the size changed. It runs local embeddings without an LLM. The chunk version argument selects the target collection. Change the YAML and restart consumers to switch the active version. Keep each linked collection paired with its own SQLite file. Intake uses data/intake separately from the offline bulk index. A new encoder requires matching pinned files and adapter configuration.

Keep data/dataset.vN.json private. It contains filenames and SHA-256 hashes. Publish changed questions in a new eval/questions.vN.json and append its UTF-8 LF SHA-256 to eval/hashes.json. Preserve prior files and hashes.

## Recruitment history contract (mock backend)

Run `..\..\.venv\Scripts\python.exe -m scripts.demo_versions` from Doax-team1/agentic. This creates an isolated fictional database, indexes two synthetic PDF versions using local E5 and disposes of the demo directory. The live backend and the existing CV collection are separate.

### Identity and revisions

The host authenticates the caller and resolves permitted recruitment IDs before constructing `ReviewTools(backend, authorized_recruitments=ids)`. Only expose the two read methods to the assistant. Never accept scope, actor or approval authority from model arguments. Mock write methods are trusted test fixtures. Production handlers must enforce role and ownership, derive the actor from the session and validate changes on the server.

Each snapshot has entity, id, recruitment, version, actor, created_at (UTC), and body. Version numbers start at 1. Writers pass expected=0 for creation or the last observed version for a revision. Reject concurrent stale writes. Store comments, approvals and locks as events referencing the exact snapshot. Prior content remains readable. Return a conflict for a stale write and the same unavailable response for missing and unauthorized histories.

| Entity | Mock ID | Required behavior |
|---|---|---|
| hiring_request | recruitment ID | Each resubmission appends content. HR comments reference the reviewed version. |
| posting | recruitment ID | Approval applies only to the current reviewed version. Publishing a change requires fresh approval. |
| search_strategy | recruitment ID | Keep each proposed strategy and its approval separately. Never inherit approval. |
| rubric | recruitment ID | Latest grid is current. First interview locks that revision. Editing publishes a new grid. Flag older evaluations immediately, even before the next evaluation. |
| interview | interview ID | The mock requires an approved current posting. Capture candidate ID, posting version, rubric version and criterion names, weights and scales at creation. |
| evaluation | interview ID | One submitted assessment per mock interview. Lock scores on submission. Amendments require a reason, reference the previous version and preserve the original criteria and posting. |
| decision | application ID | Preserve every recorded outcome. Require a nonblank reason to change it. |
| cv | stable document ID | Preserve PDF bytes privately. Metadata records application, SHA-256 and snapshot. An identical current digest is an idempotent retry. Replacing content publishes a new version only after successful indexing. |

For the backend team, map posting history to job_posting_versions.version_no and rubric history to evaluation_grids.version_no with locked_at and grid_criteria. Keep historical revision numbers distinct from optimistic concurrency counters. Map stable public IDs to recruitment ownership on the server. The mock uses one posting and one strategy per recruitment. A production system with multiple assessors should key evaluation history by evaluation ID.

### Read responses

- `get_version_history(entity, id)` returns an ascending list of snapshots with events. Each event contains kind, actor, note and created_at. Evaluation rows include older_rubric. CV responses exclude PDF bytes. A missing or inaccessible record raises LookupError.
- `check_consistency(recruitment_id)` returns recruitment_id, current_rubric, warnings, flagged_evaluations and assessments. Each assessment includes the latest amendment number, evaluation ID, candidate ID, posting and rubric versions, and frozen criteria. Only the latest submission per evaluation counts. The tool never changes scores or candidate status.
- `older_rubric` flags an assessment against a superseded grid. Across different candidates, `rubric_version_mismatch` indicates multiple grid versions and `criteria_mismatch` indicates different names, weights or scales. HR should review comparability before using scores together.

In R1, candidate A was evaluated with SQL weighted 100%. Candidate B used SQL 60% and Reporting 40%. Both used posting v1. The expected flagged evaluation is I1.

### CV indexing boundary

The mock builds a fresh complete linked Chroma and SQLite snapshot from current document versions. Chroma stores document_version, document_id and sha256. Resolve active_index before searching and supply authorized application IDs. Never let a user select an old snapshot. A failed build rolls back the revision and leaves the previous index active. The mock retains old snapshots and may leave incomplete directories after errors. Use synthetic records only. Production should enforce retention, encrypt storage, clean up unpublished snapshots and coordinate publication with the intake service.

## Audit trail and the “What I did” panel

Use the run_id from a manager reply, recruiter proposal, mock tool response or intake result. Fetch GET /agent/runs/{id} on the same service with the same authenticated identity. Keep the conversation ID for chat history. Each turn has its own run ID. Intake also returns processing_id to correlate the individual PDF with the processing table. The service-only intake app uses the ingestion bearer key and a service identity. When mounted with recruiter authentication the trace endpoint serves the recruiter identity instead.

The authenticated user ID and role must both match the original run. A missing or inaccessible run returns 404. Responses set Cache-Control to private, no-store. Render values as plain text. Do not put requests, action keys or trace bodies into analytics.

| Field | UI behavior |
|---|---|
| request, started_at, finished_at | Show the request and timing. Times are UTC Unix seconds. |
| status, results_summary | Show pending, running, completed, failed or expired. A failed run can have committed changes. |
| actions | Show each tool, selected params and results_summary. LLM entries contain prompt_name, prompt_version, model, cache_hit and input/output token counts. |
| model, tokens | Last model and total new tokens. No call gives null model and zero tokens. Missing provider usage gives unknown total. |
| pending_action_id, confirmation_status, confirmed_by, confirmed_at | Render the proposal preview from the proposing response. Use a deliberate UI confirmation on the correct write route. Refresh the trace after confirmation. |
| changed_versions | Show the entity, entity_id, previous_version, version, source and confirming user. Zero denotes creation. An annotation can leave the version unchanged. |

The mock host in app/mock_backend/agent.py requires a verified recruiter with authorized_recruitments. POST /agent/recruitments/{recruitment_id}/consistency and POST /agent/history/{entity}/{id} accept a request string in JSON. POST /agent/recruitments/{recruitment_id}/posting-actions also accepts content and expected_version. POST /agent/posting-actions/{key}/confirm claims the stored proposal once, checks current access, and writes only when the expected version still matches. A stale version returns 409. Confirmation does not grant HR approval to the new posting.

SQLite stores agent_runs and ordered ai_action_log entries. The mock backend writes backend_audit_log in the entity transaction with source “via ai”, confirmed_by, run_id, pending_action_id, and old and new versions. Intake records the local active_cv link version when that link changes. External imports and Chroma refreshes are separate operations. The real backend must authenticate the caller and persist its own audit entry alongside each remote write. Never infer remote success from local history.

Trace storage is local to each app. Treat the databases as confidential. Requests and filenames can contain personal data even with basic credential and email filtering. Restrict access and set retention for traces, expired payloads and backups before production. A crash after claiming can leave a running trace. Inspect committed versions before retrying.

Run `..\..\.venv\Scripts\python.exe -X utf8 -m scripts.demo_audit` to test the endpoints with a temporary database. Its fictional users exist only inside the test client.

## Changelog

- 2026-12-21 — Added read-only evidence guardrails and the proposed application access contract in [GUARDRAILS.md](GUARDRAILS.md). The backend route is pending.

- 2026-12-21 — Added run history, persisted single-use confirmations and backend version audit records. Intake responses include the agent run ID and separate processing ID.

- 2026-12-21 — Added read-only recruitment consistency and history tools, version-specific reviews, frozen evaluation criteria, amendments and CV snapshot publication in the local mock.

- 2026-12-21 — Published initial ingestion tool and event contracts, versioned extraction provenance, collection names, private dataset v1 and synthetic questions v1. Backend import remains proposed.
