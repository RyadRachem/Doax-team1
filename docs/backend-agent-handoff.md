# Doxa backend and agent handoff

Reviewed backend [d1a335e](https://github.com/RyadRachem/Doax-team1/tree/d1a335e) and Ryad's [985ef6b](https://github.com/RyadRachem/Doax-team1/tree/985ef6b). F8 and F9 live on Fadoua’s branch in [app/roles](../agentic/app/roles). The manager preview combines the two branches in an isolated process. The team’s deployed app and Ryad's branch remain unchanged.

## F9 manager preview

From `Doax-team1\agentic` with the virtual environment active, run the following commands.

```cmd
python -X utf8 -m scripts.demo_manager_review
python -X utf8 -m scripts.demo_manager_review --test
```

The demo reads Ryad’s pinned commit from local Git into a temporary ZIP. It uses his conversation logic and SQLite store with scripted model replies and fictional HTTP responses. The temporary conversation database is removed on exit. No gateway key, private CVs or running backend are required. Keep the reviewed commit available locally.

For the shared service, use `app.roles.manager_review.create_review_app(assistant, backend)` with Ryad’s configured `RequestAssistant` and Fadoua’s `RoleBackend`. The preview API uses the same conversation paths as the original manager API. Run it separately until the team reconciles the routes. It verifies the manager through `GET /auth/me` before reading or updating local conversations. Development identity headers do not grant access.

| Path under `/manager/request-assistant/conversations` | Behavior |
|---|---|
| `POST` at the base path | Start a draft. While collecting information, return the follow-up question without fetching history from the backend. |
| `POST /{conversation_id}/messages` | Apply a correction. On reaching review, return the current draft, backend checks, warnings and fresh comparisons. |
| `GET /{conversation_id}/review` | Refresh the saved review without sending another message or calling the model. |

Read `review.request.issues` first. A missing or ambiguous date, a missing reason or an unresolved skill priority prevents generating a preview payload. The single-location draft cannot allocate headcount across multiple cities. Confirm those allocations before constructing any multi-city request. The backend remains responsible for final validation.

Display `review.comparison_error` as an unavailable comparison. Offer refresh after a temporary failure. An empty list of matches means the comparison ran successfully. Historical requests stay outside the model’s message history. The original conversation store retains Ryad's own assistant text, so display the returned preview or refresh the review on reopen. The preview exposes no submission or approval route.

## What an assignment allows

A **request** is the manager’s hiring need. An **assignment** authorizes a staff member to work on that request. An **application** is a person applying to the job. A **document** is one file or CV version. The public IDs belong to different records.

| Step | Backend | Agent |
|---|---|---|
| Sign in | Issues an access token through `POST /auth/login`. Verifies it, the current account and role on protected routes. | Forward the signed-in user's bearer token to the backend. Use `GET /auth/me` to check identity. Keep credentials out of prompts and chat storage. |
| Compare the manager’s draft | `GET /requests` returns the manager's own requests. `GET /requests/{id}/posting` can supply the corresponding job description. | F8 compares the draft with visible requests before confirmation. Broader company-wide discovery would need a backend-approved, redacted catalog. |
| Save and submit | `POST /requests` creates a draft. `PATCH /requests/{id}` edits a draft or returned request. `POST /requests/{id}/submit` takes the current version. | Keep the conversation and provisional draft local until explicit confirmation. Retain the returned ID and version for retries. After a 409 reload and ask for review. Never retry a create blindly. |
| HR review | Only HR can call `POST /requests/{id}/review/approve`, `/return` or `/reject`. The backend validates version and workflow. | Explain overlaps and missing details. Never infer an HR decision or call those endpoints from the comparison. |
| Assign staff | HR creates and ends assignments. Recruiters and internal evaluators see approved or closed requests while an assignment matching their role is active. | `GET /assignments` includes expired rows. Use backend-scoped reads. Never use a request or assignment ID to authorize a CV search. |
| Search applications | **Pending.** The backend must resolve current application access for the signed-in recruiter and selected recruitment. | Supply only those application IDs to both Chroma and SQLite before ranking. Keep staging private. With absent or failed authorization, skip search and report access unavailable. An authorized empty set gives no results. |

The active assignment check is in [the backend repository](https://github.com/RyadRachem/Doax-team1/blob/d1a335e/backend/app/modules/gestion_manager/repository.py). Its condition is `starts_at <= now` and either no end date or `now < ends_at`. An out-of-scope request returns 404. The corresponding CV authorization policy still needs to be defined.

## Changes needed in Ryad’s adapter

| Ryad snapshot | Actual backend |
|---|---|
| Development identity headers | Backend bearer token. Verify conversation ownership against the returned user ID. |
| `/api/hiring-requests` and a flat list | `/requests` with `items`, `page`, `page_size` and `total`. No global `/api` prefix on current public routes. |
| `request_id`, `job_title`, client-supplied manager | Response `id`, `title`, `manager.id`. Server assigns owner from the token. |
| `location`, `headcount` | `positions: [{location, count}]`. Ask for allocation across cities. |
| `must_have`, `learnable`, `nice_to_have` | `must`, `learnable`, `nice`. Confirm unclassified skills. Per-skill level and years are optional. |
| Responsibilities list and free-text start date | One responsibilities string and a calendar date. Confirm an ambiguous date. |
| Department, urgency, mentoring, overall experience, assistant briefing | No equivalent fields on `RequestCreate`. Keep separate. Never send the whole assistant draft to this strict schema. |
| `/api/recruitments`, open status and fill time | No such route or outcome data here. Preserve request status, stage and posting status separately. A closed request says nothing about whether a vacancy was filled. |

The [submission checks](https://github.com/RyadRachem/Doax-team1/blob/d1a335e/backend/app/services/workflow/requests.py) require a title, reason, start date, responsibilities, at least one complete position and a must-have skill. Every position needs a location and count. Backend submission can trigger an email for incomplete requests. Use local checks for previews.

## Questions for the backend team

1. Which authenticated route will return permitted application IDs for the current recruiter and request? Confirm access for closed requests, assignment expiry and whether individual documents can be restricted within an application. If document access varies, our current application-level filters need a second scope check.
2. Can you provide five test rows of `document_sha256,application_id,document_id` plus the authoritative link to the request? Is the receipt's `job_id` the request ID, the posting ID or another entity?
3. Will you implement the proposed `POST /api/internal/candidates/import`? Confirm service authentication, re-import behavior and how to revoke superseded CVs. All four [candidate import JSON files](candidate-import/) match your branch after parsing. The current API has no registered import route.
4. Should managers see only their own requests for comparison, or will there be a sanitized reusable role catalog? What is the retry contract for creating a draft when the client loses the response?

## Testing F8

From `Doax-team1\agentic` in the activated environment, run the fictional example and tests.

```cmd
python -m scripts.demo_roles
python -m unittest discover -s tests/roles -v
```

Use `compare_roles(draft, user, RoleBackend(), current_id=...)` for a manager preview. Pass the authenticated conversation owner's ID in `user.user_id` and their raw access token in `user.token`. The API origin defaults to the backend Docker port 8000 on localhost. The result is a `Comparison` with a proposal, coverage and a list of matches. Ryad's old mock returns a different list shape. Render the new fields explicitly. A backend error must show that comparison is unavailable.

F8 scans all request pages and checks individual postings for the ten newest approved or closed requests to bound extra calls. It reports how many posting lookups were omitted. It compares normalized titles, exact skill names, priority changes, location and headcount. Different titles can match through at least three shared duty terms with at least 50% overlap of the combined terms. This heuristic can miss paraphrases and translations. Existing per-skill years are shown separately from a draft’s overall experience. A template suggestion is for review only.

The optional [cross-branch test](../agentic/tests/roles/backend_contract.py) runs in a separate Python process with backend dependencies and HTTPX installed. It loads the actual FastAPI app and uses an in-memory SQLite database with fictional records. It exercises authentication, manager isolation, pagination shape, posting retrieval and assignment expiry. Production PostgreSQL, migrations and real CV access require separate checks.

```cmd
python tests\roles\backend_contract.py ..\..\Doax-backend\backend
```
