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

## Phase 7: interviews and evaluations (stage 7)

Role checks go through one helper, `app/services/permissions.py` (`require_permission`), unit-tested.
Scope: the internal evaluator works on requests where he holds an `internal_evaluator` assignment in
force (out of scope = 404, as elsewhere). An assessor sees an interview only when he has an active
row on it in `interview_assignments` **and** an `assessor` assignment to its request in force
(created automatically when the evaluator staffs him; HR can end it). Any other interview returns
**404**. HR, manager and recruiter have no access to these routes yet.

| Resource / action | internal_evaluator | assessor |
|---|---|---|
| dashboard, interview list/detail, replanning queue | scoped | 403 |
| suggestions, compatible slots, conflict check, plan interview | scoped | 403 |
| modify (type, place), cancel, remind assessors, apply replanning | scoped | 403 |
| assessor directory, edit an assessor's skills, create skill | yes | 403 |
| skill catalogue (read) | yes | yes |
| my interviews, preparation | 403 | assigned |
| CV of the candidate | 403 | assigned, until his evaluation is submitted |
| evaluation: read | 403 | own (read-only once submitted) |
| evaluation: autosave draft, submit | 403 | own, assigned |
| withdraw (one interview or a period) | 403 | own, future interviews only |
| availability: list, add, edit, delete | 403 | own (a slot used by an interview cannot be removed) |
| propose an interview `POST /evaluator/interviews` | scoped | 403 |
| an assessor's calendar `GET /evaluator/assessors/{id}/calendar` (busy blocks only) | yes | 403 |
| free assessors for a slot `GET /evaluator/assessors/available` | yes | 403 |
| my calendar `GET /assessor/calendar` | 403 | own |
| accept, decline a proposal | 403 | assigned, answer pending, interview proposed |
| unavailability: add, delete | 403 | own |
| candidate confirmation `POST /public/candidate/{token}/confirm-interview` | open (token) | open (token) |
