# Decisions

| # | Decision | Why |
|---|---|---|
| D1 | **PostgreSQL 18 instead of MySQL 8** (team instruction, 2026-12-21). psycopg 3, deadlock code `40P01`, JSON column type, `SELECT ... FOR UPDATE` unchanged. Runs locally in Docker (`docker compose up -d`, host port 5433). The Neon database used at first is no longer referenced. | Team decision; Docker Desktop installed afterwards. |
| D2 | Tests run on the same database in an isolated `doxa_test` schema, dropped and rebuilt per session, truncated per test. The fixture refuses to run outside `doxa_test`. | Never touch dev data. |
| D3 | `DB_HOSTADDR` setting kept (empty by default). | Was needed for Neon when local DNS failed; harmless otherwise. |
| D4 | Middleware order: request id, access log, trusted hosts, CORS, security headers, **catch-all**, body limit, rate limit. | The first draft put the catch-all before CORS. Then a 500 would miss CORS and security headers, which the spec requires on 500. |
| D5 | Rate limit store is in-process (sliding window). | No Redis in the stack; deterministic tests. With N workers the real limit is N times higher. |
| D6 | Records that must survive a rolled-back request (failed-login audit, refresh-token reuse revocation, later the missing-list email log and `profile_conflict` audit) use `independent_session()`. | The request session rolls back on any error, including the 4xx that these records document. |
| D7 | `get_db` is used with `scope="function"`. | Commit happens before the response is sent, so a failed commit becomes an error response, and tests read committed data. |
| D8 | `must_change_password` gives 403 `password_change_required`. `change-password` returns a fresh token pair and needs at least 10 characters. | Not specified; minimal choices. |
| D9 | Access tokens stay valid for their 15 minutes after logout or password change (only refresh tokens are revoked). Disabled users and role changes take effect at once. | Matches the spec; no access-token denylist. |
| D10 | Port 5433 for the Postgres container, Mailpit on 1025/8025. | A native PostgreSQL 18 Windows service already listens on 5432 on the dev machine. |
| D11 | Drafts may be fully empty; completeness is checked only on submit. Blank strings count as missing. | Handwritten note "drafts may be incomplete". |
| D12 | HR sees all requests including drafts (spec: global read). Recruiters and evaluators see a request only when it is approved or closed and they hold an assignment in force for that role. | Staff must not see a manager's unfinished draft. |
| D13 | Request stage: draft/returned 1, submitted 2, approved 3, rejected stays 2. Stages 4-9 are advanced by later phases through the same transition table. | Section 7. |
| D14 | A request snapshot is stored on every submission (`request_versions`). | "Old versions visible" after a return. |
| D15 | The missing-list email is sent in the request thread, in its own transaction. SMTP errors are logged as `failed` and a failed attempt does not count as "already sent". | The 422 rolls the request back; failed sends must be retriable. |
| D16 | In-app notifications (e.g. to the manager when HR returns a request) are not built yet; they arrive in phase 8. | Phase plan. |
| D17 | Request stage 3->4 on posting approval and 4->5 on strategy approval, through `STAGE_TABLE` (same engine). Each stage move is written to `status_history` as `request_stage`. | The only stage moves listed in section 7 start at 5; these two follow from the brief's step order. |
| D18 | The posting is created explicitly (`POST .../posting`) and pre-filled: title and responsibilities from the request, location from the positions, qualifications from the must-have skills, required documents `["cv"]`. | "Posting pre-filled from the approved request". |
| D19 | Grid: editable in place until locked; after the lock, PUT with a reason creates version N+1 (locked at once) and keeps N. Effects on evaluations and assessors are wired in `services/grid_effects.py`, completed in phases 7 and 8. Weights are shown, no total is ever computed. | R6, section 1b. |
| D20 | Strategy actions are marked done by channel index; nothing is published. | "mark actions done (no real publishing)". |
