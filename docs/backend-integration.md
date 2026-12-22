# Agentic ↔ backend integration

The agentic service (`agentic/`, port 8001) calls the real backend (`backend/`, port 8000)
when `BACKEND_MODE=http`. Every call carries the user's own Bearer token, so the backend
still decides who may do what. The client is `agentic/app/tools/backend_http.py`.

## Run it locally

1. Backend (needs Docker Desktop):
   ```
   copy backend\.env.example backend\.env
   docker compose up -d --build
   ```
   This starts PostgreSQL on port 5433, Mailpit on ports 1025 (SMTP) and 8025 (web UI), and the API on port 8000.
   All e-mails land in Mailpit at http://localhost:8025. Nothing goes to real inboxes.
   Seed data: `backend/scripts/seed.py`, `seed_cv_demo.py`, `seed_evaluation_demo.py`.
2. Agentic, in `agentic/.env`:
   ```
   BACKEND_MODE=http
   BACKEND_BASE_URL=http://localhost:8000
   ```
   Then start the agentic app on port 8001.

3. Frontend (`frontend/`, needs Node.js LTS): `npm ci`, then create `frontend/.env.local` with `VITE_DEMO=false`
   and run `npm run dev` (port 5173). Vite proxies `/doxa-agent` to port 8001 and `/doxa-backend` to port 8000,
   so no CORS setting is needed locally. Set `PUBLIC_APP_URL=http://localhost:5173` in `backend/.env` so the
   links in candidate e-mails open the frontend (`/entretien/confirmer/<token>`).
   Details: [frontend/AGENT_INTEGRATION.md](../frontend/AGENT_INTEGRATION.md).

## What the agent can do in HTTP mode

The agent only offers tools that the backend can serve for that role:

| Role | Tools |
|---|---|
| internal_evaluator | find interviews, list assessors, list my recruitments, reschedule after a withdrawal, ask a candidate to reschedule, replace an assessor, remind missing evaluations, schedule a shortlist |
| assessor | declare unavailability, my interview kits |
| recruiter | list my recruitments, shortlist or reject an application (preview, then one confirmed call) |
| manager | request assistant: drafts and submits `/requests`, reusing the manager's own draft that has the same title |
| hr | reads submitted requests |

## How agent actions map to backend routes

| Agent action | Backend |
|---|---|
| Submit a hiring request | `POST /requests` (or `PATCH` on the user's own draft), then `POST /requests/{id}/submit` |
| Replanning or replacement | `POST /evaluation/replanning/apply`: dry run for the preview, then the real call. Approved messages go in the same call, so each candidate gets exactly one e-mail |
| Message with no changes | `POST /evaluation/candidate-messages` with an approval (`pending_action_id`, `approved_by`, `approved_at`, `content_sha256`) |
| Schedule a shortlist | `GET /requests/{id}/grid` and `/evaluation/skills`, then one `POST /evaluation/applications/{id}/interviews` per candidate. The backend sends the invitation itself, and the location is set to "À confirmer" |
| Remind evaluations | `POST /evaluation/interviews/{id}/remind`. This reminds every assessor of the interview who hasn't submitted yet |
| Declare unavailability | `POST /assessor/withdrawals` first, if interviews are affected, then `POST /assessor/unavailabilities`. If the second call fails, the agent still reports the withdrawal |
| List applications (recruiter) | `GET /requests/{id}/applications`, all pages. Backend status `received` is shown as `new` and `screening` as `in_review` |
| Shortlist or reject | `POST /applications/{id}/shortlist` or `/reject` with `{version, justification}`. Only at stage 6 and only from `screening`; the agent blocks other cases before the preview. The candidate is not e-mailed by this call |
| Evidence scope for CV search | `GET /requests/{id}/agent-access`, used by `app/roles/access.py` |

Every write sends an `Idempotency-Key`: the pending action id, or `<action id>:<application id>` or `<action id>:<interview id>`. A retry therefore never creates or sends anything twice. Decision routes have no idempotency on the backend; they use the `version` check instead, and if a retry gets `stale_version` the agent re-reads the application and reports success when the same decision and reason are already saved.

Every call also sends `X-AI-Assisted: true`, so `audit_logs.ai_assisted` and `candidate_messages.ai_assisted` mark what the assistant did.

Scheduling rules the agent follows so the backend accepts its proposals:

- An assessor is free only inside their declared availabilities (`/evaluation/assessors` lists the next 14 days). Time outside them, and every day after those 14, counts as busy.
- Calendar reads cover 56 days. The backend refuses ranges over 62 days. The backend works in UTC and the agent in Africa/Algiers local time; the client converts between them.

Backend errors are mapped to agent errors:

| Backend | Agent error |
|---|---|
| 401 | authentication |
| 403 | permission, shown with the backend's message |
| 404 | not found |
| 409 | stale data, or a business rule such as an overlap with an interview |
| 422 | invalid state |
| 429, 5xx, unreachable | backend unavailable |

## Still missing on the backend (for Takwa)

Until these routes exist, the agent says the action is unavailable. It never fakes the action.

Done in `backendfadoua` (commit 5ab8f0f) and now used: application listing, shortlist/reject decisions, and `agent-access`.

1. **Free candidate messages** (invitation, rejection) outside replanning.
2. **`Idempotency-Key` on `POST /requests`.** Today a retried submit could create two drafts. The agent reduces the risk by reusing the manager's own draft.
3. **Replacing an assessor without a prior withdrawal.** Today the backend allows replacement only on `to_reschedule` interviews.
4. Optional: closed days, candidate preferences, and past evaluation results for the scheduling suggestions.
5. `/evaluation/dashboard` cuts its lists at `QUEUE_LIMIT`. Interviews beyond that limit are invisible to the agent.
6. **Seed bug**: `backend/scripts/seed_evaluation_demo.py` stores `name_norm = name.lower()`, which keeps accents, while `normalize_name` removes them. A grid criterion therefore cannot use the skill "Bases de données" (422 `unknown_skill`).
7. **Demo seed gaps**: the evaluation demo request has no grid, and the demo recruiter has no assignment. A request at stage 6 with an assigned recruiter is needed to demo decisions live.

## Tests

- Frontend → agent → backend, checked live on 2026-12-22 through the Vite proxy: login and role mapping for
  every role, assistant history, first turn (JSON), follow-up turn (SSE stream), reopening a conversation,
  confirming an action (a second click changes nothing), manager draft, HR request list, and the candidate
  confirmation link.
- `agentic/tests/test_find_interviews.py`: interview search by recruitment, and no example values in tool
  descriptions (the model once copied them into an answer instead of calling the tool).

- `agentic/tests/backend/test_http_contract.py` checks every request body and every response fixture against the backend's own Pydantic schemas. No database is needed.
- `agentic/tests/test_stage7.py` covers replanning, replacement and the approval hash.
