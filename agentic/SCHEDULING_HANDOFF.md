# Scheduling and candidate email handoff

Agent integration against backend 25549ae. This document describes existing operations and decisions still needed. No new backend routes or payload keys are assumed.

## What works at the agent boundary

The authenticated internal evaluator uses the same bearer token for all reads. The agent resolves times in Africa/Algiers. It prepares local action and audit records. The backend remains the authority for interview state, candidate identity, access, availability and delivery.

| Backend operation | Agent use |
| --- | --- |
| GET /auth/me | Require an authenticated identity and enforce must_change_password. |
| GET /evaluation/interviews | Page through the window, include overlaps and disambiguate assessors. |
| GET /evaluation/interviews/{id} | Read the candidate's interview version, schedule, panel and meeting details. |
| GET /evaluation/replanning | Use recorded vacancies and ranked eligible alternatives. The assessor must have withdrawn already. |
| POST /evaluation/slots | Query available times with assessor_ids, duration_minutes, application_id, interview_id, from_time and limit. |
| POST /evaluation/replanning/apply | Validate changes with dry_run=true. Check applied=false, emails_queued=0 and the interview IDs. |
| POST /public/candidate/{token}/confirm-interview | Existing backend attendance operation. It takes a backend-issued token. Agent demo tokens are incompatible. |

The chat card shows one row per interview. The effects list contains one grouped draft per candidate per language. FR and EN are alternatives for review because InterviewOut does not specify CV language. Demo records use application ID for grouping and the fixture language. The private withdrawal reason stays on the evaluator card. A candidate receives only their own meeting details. Missing preparation or location triggers a warning. Link labels in HTTP previews are placeholders.

Frontend consumers should hide Confirm when preview_only is true or confirm_url is empty. Render drafts as plain text. Cancel can dismiss the local proposal. Direct calls to the confirmation handler still cannot commit a live change.

## Preference interpretation

The public form is demo-only. Only a signed POST specific to the interview and purpose reaches preparation. A deterministic parser reduces text to scheduling vocabulary before saving the draft. It never delegates candidate text to a chat agent. Relative dates are resolved at intake. An unqualified weekday means the next occurrence, including seven days ahead if today is that weekday.

| Request | Proposal |
| --- | --- |
| Thursday 10:00 / jeudi 10h | Look for the exact time, otherwise label a later slot as an alternative. |
| Thursday morning if possible | Require the entire interview to finish by noon that Thursday. |
| Je suis disponible après 14h | Look for a start strictly later than 14:00. |
| Any day except Monday | Exclude Mondays. |
| I have an exam this week / two competing dates | Ask for a date and time. Leave the appointment unchanged. |

This is a bounded parser. The demo checks five working days. HTTP mode examines the first ten returned options. An empty match means clarification is needed within that search window. It does not establish that the entire calendar is full.

## Decisions for the backend team

1. Confirm the authorized roles and workflow for reporting another assessor's absence. The current evaluator preview requires an existing withdrawal.
2. Supply the authoritative candidate language, role and missing meeting details. Agree whether the backend renders an approved template version or accepts a validated draft. Bind the approved content to the interview versions. Avoid sending both a default template and a second agent email.
3. Provide one authenticated operation for committing the approved batch, or equivalent guarantees through existing operations. Recheck versions, panel availability, candidate conflicts and access at commit. Release replaced slots, invalidate obsolete reminders and links, and schedule the replacements. Keep same-time replacements eligible for a notification. Support clarification-only and availability-request emails without moving an appointment.
4. Group notifications by candidate, including separate interview-scoped links for each scheduled appointment. GET only displays a form. Require explicit POST, purpose, expiry, interview binding and version checks. Route each submitted request to the correct evaluator without exposing internal chat or impersonating an employee.
5. Persist a stable idempotency key for the approved action and a distinct delivery identity for each candidate. Record the actor, AI involvement, changed versions and resulting notification state. Specify how the agent can retrieve a previous result after a timeout.
6. Expose the delivery outcome and authorized retry mechanism. After a committed move, retry only the missing delivery. Never repeat the move to repair an email.

## How to report outcomes

| Evidence | What the evaluator should see |
| --- | --- |
| Preview or cancellation | No schedule change or email. |
| Version or slot conflict | Stale card. Prepare a fresh proposal and require a new decision. |
| Duplicate confirmation | Reuse the saved result. No further action. |
| Applied with emails_queued | Schedule changed. Delivery pending. |
| EmailLog sent | Sender accepted the message. Inbox receipt is unverified. |
| EmailLog failed | Schedule remains changed. Check failed recipients before retrying delivery. |
| Timeout or absent receipt | Outcome unknown. Reconcile against the backend before retrying. |

The last four live outcomes require backend integration. In the demo, app/actions/schedule_delivery.py distinguishes recorded, partial, failed and unknown notification outcomes independently from the schedule update. The demo outbox does not send SMTP.

## Riadh's verification scope

Use synthetic records. Review bilingual output, two interviews for one candidate, missing details, exact and approximate time requests, stale drafts and double clicks. Check that a notification failure after a successful move does not repeat the move. Once backend support exists, verify old reminder suppression, scoped link expiry, retry behavior and actual SMTP delivery in a test inbox. No tests were run for this follow-up.
