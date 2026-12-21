# Phase C — access and evidence boundaries

## How to check the local implementation

From Doax-team1/agentic with the pinned E5 files installed, run the following PowerShell commands.

```powershell
$py = '..\..\.venv\Scripts\python.exe'
& $py -X utf8 -m unittest tests.test_guardrails -v
& $py -X utf8 -m tests.guarded_api
& $py -X utf8 -m scripts.demo_manager_review --test
& $py -X utf8 -m unittest discover -s tests -v
```

The HTTP test uses a temporary linked index, fictional applications, local E5 and a simulated HTTP backend. It needs no API key. It does not test real assignments or the 400 private CVs.

## Proposed backend handoff

Mount app.rag.guarded.create_app with a server-configured RoleBackend, a linked VectorStore, its matching SQLite path, local encoder and private audit_path. The backend must check the caller's bearer token on every scope lookup. The agent never accepts roles or allowed IDs in a search request.

1. GET /auth/me returns id, role and must_change_password. Cache identity under a token digest for 10 seconds in process. Block password changes and unsupported roles pending reauthentication.
2. Proposed GET /requests/{request_id}/agent-access resolves the current assignment, stage, allowed rubric skills and exact application scope. Example response using fictional IDs

```json
{
  "request_id": "R1",
  "user_id": "u",
  "role": "recruiter",
  "stage": "screening",
  "expires_at": 1893456000,
  "authorized_ids": ["A", "B"],
  "allowed_skills": ["Power BI", "SQL"],
  "tools": ["search_cvs", "why_not"]
}
```

Use Unix seconds for expiry. Validate current access including assignment end, role changes and token revocation at the backend. Do not list applications where some documents must remain hidden. The local filter assumes every document of an authorized application can be read. Omit the application until finer permissions exist.

3. GET /agent/tools/R1 returns the intersection of the server response with the local role and stage policy. Missing, malformed or expired scope prevents execution. Each search fetches scope before dispatch and again before releasing results. Both Chroma and SQLite filter by application IDs before ranking. No role or permission lists are written to the vector store.
4. POST /agent/evidence takes only the fields below. Supply application_id only for why_not. The caller cannot set the result limit, stage, role or authorized_ids.

```json
{"request_id":"R1","question":"Who used SQL?","tool":"search_cvs"}
```

```json
{"request_id":"R1","question":"What evidence supports SQL?","tool":"why_not","application_id":"B"}
```

### Assumed policy pending backend sign-off

| Role | Stage | Maximum available access |
|---|---|---|
| recruiter | screening or shortlist | search_cvs and why_not |
| internal_evaluator | evaluation | why_not on one assigned application |
| assessor | interview | why_not on one assigned application |
| manager | own request draft | Existing manager review API only, no CV search |

Other combinations grant no evidence access. The backend may further restrict each row. Manager preview uses its own authenticated /auth/me and ownership checks. This implementation exposes no decision, approval, evaluation submission or chatbot write tools. The generic action chatbot, scheduling, messaging and streaming remain on Ryad's branch.

## Response and limitations

The response has run_id, results, no_evidence, answer, citations and source. Each result contains an application ID and skill checks. A weak check can have a citation. A missing check is an evidence gap, never a judgement of ability. An empty result is limited to the retrieved scope. English and French sentences are rendered locally. An optional gateway can order anonymous verified claims. Invalid replies trigger local fallback.

A cited line must match the authorized SQLite passage, source page and line, document and Chroma metadata. Offsets are zero-based Unicode character positions within the indexed chunk with an exclusive end. For inline headings the quoted text contains only the exact indexed part. A mismatched citation blocks the response.

Only recognized skills approved by the rubric influence retrieval. Incoming text is limited to 500 characters for the evidence API and 2,000 for manager messages. The default rate limit is 30 requests per user per minute per process. Evidence requests dispatch one typed read operation with a budget of eight steps and three tool calls. These limits do not govern other workers or a future orchestrator.

The local filters normalize Unicode, check common English, French and transliterated Arabic instruction patterns, and reject protected filters and hiring verdicts. They are heuristic and can miss unfamiliar phrasing or block legitimate text. Guard logs contain categories. The shared model wrapper adds a policy and private marker to task prompts, delimits CV and answer inputs, checks replies before caching and rejects detected leaks. The fixed provider connectivity probe has no recruitment data. Manager preview uses the teammate's separate assistant and checks inputs and returned fields at the integration boundary.

## Privacy

The evidence endpoint uses local embeddings and sends only the caller token and request path to the configured backend. No chat model is needed for this read. Optional assisted ingestion sends selected technology terms, section labels, page numbers and schema through the configured gateway. Evidence classification uses anonymous cues. CV PDFs, private mappings, contacts, indexes and local audit databases stay private. A configured import can send structured profile and evidence data to the backend. Keep secrets in environment configuration.

Basic log filters redact common credentials, filenames, phone numbers and email patterns. Free text can still identify people. Restrict database and log access and define retention before deployment. Never present the small synthetic results as proof of system-wide safety.
