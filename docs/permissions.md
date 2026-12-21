# Permissions (phase 1)

Legend: yes = allowed, 403 = wrong role. An object outside the user's scope returns 404.
Extended phase by phase; the role tests are written from this table.

| Resource / action | manager | hr | recruiter | internal_evaluator | assessor |
|---|---|---|---|---|---|
| auth: login, refresh | open | open | open | open | open |
| auth: logout, change-password, me | yes | yes | yes | yes | yes |
| users: create, list, read, update | 403 | yes | 403 | 403 | 403 |

While `must_change_password` is true, only `/auth/change-password`, `/auth/logout` and `/auth/me` work.

## Phase 2: requests, review, assignments

Scope rules (applied in SQL): manager = own requests; hr = all; recruiter / internal_evaluator = approved or closed
requests with an assignment in force (`starts_at <= now < ends_at`, role matching); assessor = none yet.

| Resource / action | manager | hr | recruiter | internal_evaluator | assessor |
|---|---|---|---|---|---|
| requests: create, edit (draft or returned), submit | own | 403 | 403 | 403 | 403 |
| requests: list, read, versions | own | all | assigned | assigned | 403 |
| requests: tracking, comments (read, write) | own | all | 403 | 403 | 403 |
| requests: review approve / return / reject | 403 | yes | 403 | 403 | 403 |
| assignments: create, end | 403 | yes | 403 | 403 | 403 |
| assignments: list | own (empty) | all | own | own | own |

## Phase 3: posting, strategy, grid

| Resource / action | manager | hr | recruiter | internal_evaluator | assessor |
|---|---|---|---|---|---|
| posting: create, edit, submit (stage 3) | 403 | 403 | assigned | 403 | 403 |
| posting: read, versions | own | all | assigned | 403 | 403 |
| posting: approve, return (stage 3) | 403 | yes | 403 | 403 | 403 |
| strategy: create, edit, submit (stage 4) | 403 | 403 | assigned | 403 | 403 |
| strategy: read | own | all | assigned | 403 | 403 |
| strategy: approve, return (stage 4) | 403 | yes | 403 | 403 | 403 |
| strategy: mark channel done (approved, stage >= 5) | 403 | 403 | assigned | 403 | 403 |
| grid: create, edit, new version after lock (approved request) | own | 403 | 403 | 403 | 403 |
| grid: read current | own | all | assigned | assigned | 403 (phase 7: own interviews) |
| grid: versions | own | all | 403 | 403 | 403 |
