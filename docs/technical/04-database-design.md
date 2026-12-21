# Document 4 — Database design and documentation

## 1. Overview

Doxa uses **two separate stores**, and keeps them separate on purpose.

| Store | Technology | Owner | Purpose |
|---|---|---|---|
| System of record | PostgreSQL 18 (Docker, host port 5433), SQLAlchemy 2.1, 12 Alembic migrations | Core backend | Users, recruitments, candidates, CVs, interviews, evaluations, audit |
| Agent state | SQLite files under `agentic/data/` | Agentic service | Conversations, pending actions, orchestration runs, interview kits, LLM cache and call log, traces, mock backend |
| CV evidence index | ChromaDB (vectors) + SQLite FTS5 (keywords) | CV pipeline | Passages, embeddings and evidence for grounded search |

The agentic service has **no database connection to PostgreSQL**. It reads and writes business data only
through the backend API, with the user's token. This keeps one authority for permissions and integrity.

**Storage strategy of the backend.**

- Surrogate `bigint` keys internally, and public `prefix_ULID` identifiers in the API (for example `req_…`,
  `int_…`). Internal ids never leave the server ([core/ids.py](../../backend/app/core/ids.py)).
- Timezone-aware timestamps (`DateTime(timezone=True)`), stored in UTC.
- **Optimistic concurrency.** Mutable entities carry `version`. An update must send the version it read,
  otherwise the result is 409 `stale_version`.
- **History is kept, not overwritten.** `request_versions`, `job_posting_versions`, versioned
  `evaluation_grids`, `status_history` and `audit_logs`.
- **Integrity in the database.** 52 `CHECK` constraints encode enumerations and business rules, for example
  "rejected ⇒ rejection code and text", "submitted evaluation ⇒ score and date", "withdrawn seat ⇒ reason
  and date" and "ends_at > starts_at".

The tables in section 3 were generated from the SQLAlchemy metadata (`Base.metadata`) of
[backend/app/models](../../backend/app/models), so they match the code exactly.

## 2. Entity relationship diagrams

The 37 tables are split into three diagrams, one per domain. `users` appears in each one, because most
tables reference the acting staff member.

### 2.1 Identity, requests and recruitment setup

```mermaid
erDiagram
    users ||--o{ refresh_tokens : "has"
    users ||--o{ audit_logs : "acts in"
    users ||--o{ status_history : "acts in"
    users ||--o{ idempotency_keys : "owns"
    users ||--o{ notifications : "receives"
    users ||--o{ email_log : "subject of"
    users ||--o{ user_skills : "masters"
    skills ||--o{ user_skills : "mastered by"
    users ||--o{ availabilities : "declares"
    users ||--o{ unavailabilities : "declares"
    users ||--o{ recruitment_requests : "manages"
    users ||--o{ assignments : "assigned"
    recruitment_requests ||--o{ assignments : "staffed by"
    recruitment_requests ||--o{ request_positions : "has"
    recruitment_requests ||--o{ request_skills : "requires"
    recruitment_requests ||--o{ request_versions : "snapshots"
    recruitment_requests ||--o{ request_comments : "reviewed in"
    recruitment_requests ||--o| job_postings : "published as"
    recruitment_requests ||--o| search_strategies : "sourced by"
    recruitment_requests ||--o{ evaluation_grids : "evaluated with"
    job_postings ||--o{ job_posting_versions : "snapshots"
    evaluation_grids ||--o{ grid_criteria : "contains"
    request_skills |o--o{ grid_criteria : "measured by"

    users {
        bigint id PK
        varchar public_id UK
        varchar email UK
        varchar role "manager|hr|recruiter|internal_evaluator|assessor"
        boolean is_active
        boolean must_change_password
        int version
    }
    recruitment_requests {
        bigint id PK
        varchar public_id UK
        bigint manager_id FK
        varchar title
        varchar status "draft|submitted|approved|returned|rejected|closed"
        smallint stage "1..9"
        int version
    }
    assignments {
        bigint id PK
        bigint user_id FK
        bigint request_id FK
        varchar role_in_request
        timestamptz starts_at
        timestamptz ends_at
    }
    request_skills {
        bigint id PK
        bigint request_id FK
        varchar name_norm
        varchar category "must|learnable|nice"
    }
    evaluation_grids {
        bigint id PK
        bigint request_id FK
        int version_no
        timestamptz locked_at
    }
    grid_criteria {
        bigint id PK
        bigint grid_id FK
        bigint skill_id FK
        int weight
        int scale_max
    }
    job_postings {
        bigint id PK
        bigint request_id FK,UK
        varchar status
    }
    search_strategies {
        bigint id PK
        bigint request_id FK,UK
        json channels
    }
```

### 2.2 Candidates, applications and CV profiles

```mermaid
erDiagram
    candidates ||--o{ applications : "submits"
    job_postings ||--o{ applications : "receives"
    applications ||--o{ candidate_documents : "attaches"
    applications ||--o{ cv_profiles : "profiled by"
    candidate_documents ||--o{ cv_profiles : "source of"
    users |o--o{ cv_profiles : "imported by"
    cv_profiles ||--o{ cv_experiences : "lists"
    cv_profiles ||--o{ cv_education : "lists"
    cv_profiles ||--o{ cv_projects : "lists"
    cv_profiles ||--o{ cv_skill_evidence : "proves"

    candidates {
        bigint id PK
        varchar public_id UK
        varchar full_name
        varchar email
    }
    applications {
        bigint id PK
        bigint candidate_id FK
        bigint posting_id FK
        varchar status "received|screening|shortlisted|evaluated|rejected|withdrawn|hired"
        int version
    }
    candidate_documents {
        bigint id PK
        bigint application_id FK
        varchar doc_type
        varchar sha256
    }
    cv_profiles {
        bigint id PK
        bigint application_id FK
        bigint document_id FK
        varchar schema_version "1.0"
        varchar document_language
        json skills
        int estimated_experience_months
        varchar payload_hash
    }
    cv_skill_evidence {
        bigint id PK
        bigint profile_id FK
        varchar skill
        varchar evidence_type
        int page
        varchar chunk_id
        text quotation
    }
    cv_experiences {
        bigint id PK
        bigint profile_id FK
        varchar kind
        varchar title
        varchar start_date "YYYY or YYYY-MM"
    }
```

### 2.3 Interviews and evaluations (stage 7)

```mermaid
erDiagram
    applications ||--o{ interviews : "interviewed in"
    users ||--o{ interviews : "plans"
    interviews ||--o{ interview_assignments : "seats"
    users ||--o{ interview_assignments : "sits as assessor"
    skills ||--o{ interview_assignments : "evaluated skill"
    interviews ||--o{ evaluations : "evaluated by"
    users ||--o{ evaluations : "writes"
    evaluations ||--o{ evaluation_scores : "scores"
    skills ||--o{ evaluation_scores : "scored skill"
    interviews ||--o{ interview_reminders : "reminded by"
    interviews ||--o{ reschedule_requests : "candidate asks"
    candidates ||--o{ candidate_messages : "receives"
    interviews ||--o{ candidate_messages : "primary interview"
    users ||--o{ candidate_messages : "approves"

    interviews {
        bigint id PK
        varchar public_id UK
        bigint application_id FK
        varchar type "hr|technical|situational|manager"
        varchar status "proposed|invited|confirmed|held|evaluated|to_reschedule|cancelled"
        timestamptz starts_at
        timestamptz ends_at
        varchar confirmation_token_hash UK
        int link_version
        int version
    }
    interview_assignments {
        bigint id PK
        bigint interview_id FK
        bigint skill_id FK
        bigint assessor_id FK
        varchar status "active|withdrawn"
        varchar response "pending|accepted|declined"
    }
    evaluations {
        bigint id PK
        bigint interview_id FK
        bigint assessor_id FK
        varchar status "draft|submitted"
        numeric score
        varchar recommendation
    }
    evaluation_scores {
        bigint id PK
        bigint evaluation_id FK
        bigint skill_id FK
        int score "1..5"
    }
    candidate_messages {
        bigint id PK
        varchar operation_key
        bigint candidate_id FK
        varchar kind "replanning|clarification|availability_request"
        varchar language "fr|en"
        varchar content_sha256
        bigint approved_by FK
        varchar status "queued|sent|failed|unknown"
    }
    reschedule_requests {
        bigint id PK
        bigint interview_id FK
        int interview_link_version
        json preferred_slots
        varchar status "open|resolved"
    }
```

**Cardinalities worth noting.**

| Relationship | Cardinality | Enforced by |
|---|---|---|
| request ↔ job posting | one-to-one (0..1) | `UNIQUE(job_postings.request_id)` |
| request ↔ search strategy | one-to-one (0..1) | `UNIQUE(search_strategies.request_id)` |
| candidates ↔ postings | many-to-many through `applications` | `UNIQUE(candidate_id, posting_id)` |
| users ↔ skills | many-to-many through `user_skills` | `UNIQUE(user_id, skill_id)` |
| interviews ↔ assessors | many-to-many through `interview_assignments`, one row per (interview, skill, assessor) | Status `active` or `withdrawn` keeps history |
| interview ↔ evaluation per assessor | one per assessor | `UNIQUE(interview_id, assessor_id)` |
| candidate message per operation | one per candidate per approval | `UNIQUE(operation_key, candidate_id)` |
| idempotency key | one per user | `UNIQUE(user_id, key)` |

`assignments.application_id` has no foreign key. It is an optional narrowing column.

## 3. Table documentation (PostgreSQL)

### Identity, security and audit

#### `users`

Staff accounts with one role each. Candidates are not users.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `full_name` | varchar(200) | no |  |  |
| `email` | varchar(254) | no | UQ |  |
| `password_hash` | varchar(255) | no |  | Argon2 hash |
| `role` | varchar(30) | no |  |  |
| `is_active` | boolean | no |  | (default `true`) |
| `must_change_password` | boolean | no |  | Forces a password change at next login (default `true`) |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |

**Constraints:** `UNIQUE(email)`; `CHECK role IN ('manager','hr','recruiter','internal_evaluator','assessor')`

#### `refresh_tokens`

Rotating refresh tokens grouped in families, so a reused token revokes its whole family.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `user_id` | bigint | no | FK → users.id |  |
| `family_id` | varchar(40) | no |  | Rotation family; reuse of a rotated token revokes the family |
| `token_hash` | varchar(64) | no | UQ | SHA-256 of the token (never stored in clear) |
| `expires_at` | timestamptz | no |  |  |
| `rotated_at` | timestamptz | yes |  |  |
| `revoked_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `UNIQUE(token_hash)`

#### `audit_logs`

Who did what to which entity, with before/after JSON. Marks AI-assisted operations.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `actor_id` | bigint | yes | FK → users.id |  |
| `action` | varchar(80) | no |  |  |
| `entity_type` | varchar(40) | no |  |  |
| `entity_id` | varchar(40) | yes |  |  |
| `before` | json | yes |  | Entity state before the change |
| `after` | json | yes |  | Entity state after the change |
| `request_id` | varchar(64) | yes |  |  |
| `actor_role` | varchar(30) | yes |  |  |
| `ai_assisted` | boolean | no |  | True when the change came through the agentic service (default `false`) |
| `operation_key` | varchar(100) | yes |  | Idempotency / operation key of the originating request |
| `at` | timestamptz | no |  | (default `now()`) |

#### `status_history`

Every status or stage transition of any entity (requests, interviews, applications…).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `entity_type` | varchar(30) | no |  |  |
| `entity_id` | bigint | no |  |  |
| `from_status` | varchar(30) | yes |  |  |
| `to_status` | varchar(30) | no |  |  |
| `actor_id` | bigint | yes | FK → users.id |  |
| `reason` | text | yes |  |  |
| `at` | timestamptz | no |  | (default `now()`) |

#### `idempotency_keys`

Stored response per (user, key) so a retried write returns the first result.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `user_id` | bigint | no | FK → users.id |  |
| `key` | varchar(100) | no |  |  |
| `endpoint` | varchar(120) | no |  |  |
| `request_sha256` | varchar(64) | no |  | Hash of the request body: same key with another body is rejected |
| `status_code` | integer | yes |  |  |
| `response` | json | yes |  | Stored response for replay (idempotency_keys) / assessor answer to a proposal (interview_assignments) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `UNIQUE(user_id,key)`

#### `email_log`

Every email attempt and its outcome, including failures, for retries and audit.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `purpose` | varchar(40) | no |  |  |
| `recipient` | varchar(254) | no |  |  |
| `status` | varchar(10) | no |  | Lifecycle status (see check constraint) |
| `error` | varchar(300) | yes |  |  |
| `missing_hash` | varchar(64) | yes |  | Hash of the missing-items list, to avoid re-sending the same reminder |
| `attempt` | integer | no |  | (default `1`) |
| `subject_user_id` | bigint | yes | FK → users.id |  |
| `object_ref` | varchar(40) | yes |  | Public id of the related object |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `CHECK status IN ('sent','failed','unknown')`

#### `notifications`

In-app notifications (no read endpoint yet, D27).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `user_id` | bigint | no | FK → users.id |  |
| `kind` | varchar(40) | no |  | Category of the record (see check constraint) |
| `entity_type` | varchar(30) | no |  |  |
| `entity_ref` | varchar(40) | no |  |  |
| `message` | varchar(500) | no |  |  |
| `read_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

### Skills and assessor calendar

#### `skills`

Global skill catalogue used for assessor qualification and interview seats.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `label` | varchar(120) | no | UQ |  |

**Constraints:** `UNIQUE(label)`

#### `user_skills`

Which assessor masters which skill, with a level from 1 to 5 (many-to-many users ↔ skills).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `user_id` | bigint | no | FK → users.id |  |
| `skill_id` | bigint | no | FK → skills.id |  |
| `level` | integer | no |  | Skill level (user_skills: 1-5) |

**Constraints:** `CHECK level BETWEEN 1 AND 5`; `UNIQUE(user_id,skill_id)`

#### `availabilities`

Time ranges an assessor declares as available.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `user_id` | bigint | no | FK → users.id |  |
| `starts_at` | timestamptz | no |  |  |
| `ends_at` | timestamptz | no |  | End of the period (NULL = open-ended for assignments) |

**Constraints:** `CHECK ends_at > starts_at`

#### `unavailabilities`

Time ranges an assessor cannot attend. Removed from availabilities.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `user_id` | bigint | no | FK → users.id |  |
| `starts_at` | timestamptz | no |  |  |
| `ends_at` | timestamptz | no |  | End of the period (NULL = open-ended for assignments) |
| `reason` | varchar(300) | yes |  |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `CHECK ends_at > starts_at`

### Recruitment requests (stages 1-5)

#### `recruitment_requests`

The manager's hiring request: the root of a recruitment, carrying status and stage 1-9.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `manager_id` | bigint | no | FK → users.id |  |
| `title` | varchar(200) | yes |  |  |
| `reason` | varchar(100) | yes |  |  |
| `reason_details` | text | yes |  |  |
| `start_date` | date | yes |  |  |
| `responsibilities` | text | yes |  |  |
| `languages` | json | no |  |  |
| `tools` | json | no |  |  |
| `status` | varchar(20) | no |  | Lifecycle status (see check constraint) |
| `stage` | smallint | no |  | Workflow stage 1-9 (default `1`) |
| `rejection_code` | varchar(40) | yes |  | Required when status = rejected |
| `rejection_text` | text | yes |  |  |
| `submissions` | integer | no |  | Number of submissions so far (default `0`) |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |

**Constraints:** `CHECK stage BETWEEN 1 AND 9`; `CHECK status IN ('draft','submitted','approved','returned','rejected','closed')`; `CHECK status <> 'rejected' OR (rejection_code IS NOT NULL AND rejection_text IS NOT NULL)`

#### `request_positions`

Positions to fill per location for a request.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `request_id` | bigint | no | FK → recruitment_requests.id |  |
| `location` | varchar(200) | yes |  |  |
| `count` | integer | yes |  |  |

**Constraints:** `CHECK count IS NULL OR count >= 1`

#### `request_skills`

Skills required by a request, categorised must / learnable / nice.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `request_id` | bigint | no | FK → recruitment_requests.id |  |
| `name` | varchar(120) | no |  |  |
| `name_norm` | varchar(120) | no |  | Normalised name, unique per request |
| `category` | varchar(10) | no |  | must, learnable or nice |
| `level` | varchar(40) | yes |  | Skill level (user_skills: 1-5) |
| `years` | integer | yes |  |  |

**Constraints:** `UNIQUE(request_id,name_norm)`; `CHECK category IN ('must','learnable','nice')`; `CHECK years IS NULL OR years >= 0`

#### `request_versions`

Snapshot of the request at each submission (D14).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `request_id` | bigint | no | FK → recruitment_requests.id |  |
| `version_no` | integer | no |  | Business version number (distinct from the concurrency counter) |
| `snapshot` | json | no |  | Full JSON copy at that version |
| `author_id` | bigint | no | FK → users.id |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `UNIQUE(request_id,version_no)`

#### `request_comments`

HR comments, returns and rejections on a request.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `request_id` | bigint | no | FK → recruitment_requests.id |  |
| `author_id` | bigint | no | FK → users.id |  |
| `kind` | varchar(10) | no |  | Category of the record (see check constraint) |
| `body` | text | no |  |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `CHECK kind IN ('comment','return','reject')`

#### `assignments`

A staff member assigned to a recruitment in a role, for a period. Drives data scope.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `user_id` | bigint | no | FK → users.id |  |
| `request_id` | bigint | no | FK → recruitment_requests.id |  |
| `application_id` | bigint | yes |  | Application concerned |
| `role_in_request` | varchar(30) | no |  | recruiter, internal_evaluator or assessor |
| `starts_at` | timestamptz | no |  | (default `now()`) |
| `ends_at` | timestamptz | yes |  | End of the period (NULL = open-ended for assignments) |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |

**Constraints:** `CHECK role_in_request IN ('recruiter','internal_evaluator','assessor')`; `CHECK ends_at IS NULL OR ends_at > starts_at`

#### `job_postings`

The job posting written by the recruiter (one per request).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `request_id` | bigint | no | FK → recruitment_requests.id, UQ |  |
| `status` | varchar(20) | no |  | Lifecycle status (see check constraint) |
| `title` | varchar(200) | yes |  |  |
| `responsibilities` | text | yes |  |  |
| `work_location` | varchar(300) | yes |  |  |
| `qualifications` | text | yes |  |  |
| `employment_terms` | text | yes |  |  |
| `required_documents` | json | no |  |  |
| `review_comment` | text | yes |  |  |
| `submissions` | integer | no |  | Number of submissions so far (default `0`) |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |

**Constraints:** `CHECK status IN ('draft','submitted','approved','returned')`; `UNIQUE(request_id)`

#### `job_posting_versions`

Snapshot of the posting at each submission.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `posting_id` | bigint | no | FK → job_postings.id |  |
| `version_no` | integer | no |  | Business version number (distinct from the concurrency counter) |
| `snapshot` | json | no |  | Full JSON copy at that version |
| `author_id` | bigint | no | FK → users.id |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `UNIQUE(posting_id,version_no)`

#### `search_strategies`

Sourcing channels for a request (one per request).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `request_id` | bigint | no | FK → recruitment_requests.id, UQ |  |
| `status` | varchar(20) | no |  | Lifecycle status (see check constraint) |
| `channels` | json | no |  |  |
| `review_comment` | text | yes |  |  |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |

**Constraints:** `CHECK status IN ('draft','submitted','approved','returned')`; `UNIQUE(request_id)`

#### `evaluation_grids`

Versioned evaluation grid of a request. Locked at first use; edits create a new version.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `request_id` | bigint | no | FK → recruitment_requests.id |  |
| `version_no` | integer | no |  | Business version number (distinct from the concurrency counter) |
| `locked_at` | timestamptz | yes |  | Set at first use; after that, edits create a new version |
| `change_reason` | text | yes |  |  |
| `created_by` | bigint | no | FK → users.id |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |

**Constraints:** `UNIQUE(request_id,version_no)`

#### `grid_criteria`

Criteria of a grid version: label, weight, scale and meanings.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `grid_id` | bigint | no | FK → evaluation_grids.id |  |
| `skill_id` | bigint | yes | FK → request_skills.id |  |
| `position` | integer | no |  | Display order |
| `label` | varchar(200) | no |  |  |
| `weight` | integer | no |  | Weight in percent, shown but never summed (D19) |
| `scale_max` | integer | no |  | Top of the scoring scale |
| `score_meanings` | json | no |  | Meaning of each score value |

**Constraints:** `CHECK scale_max BETWEEN 2 AND 20`; `CHECK weight > 0 AND weight <= 100`

### Candidates, applications and CVs (stage 6)

#### `candidates`

People who apply. Contact data is nullable (imported CVs may lack it).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `full_name` | varchar(200) | yes |  |  |
| `email` | varchar(254) | yes |  |  |
| `phone` | varchar(40) | yes |  |  |
| `city` | varchar(120) | yes |  |  |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |

#### `applications`

One candidate's application to one posting (many-to-many candidates ↔ postings).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `candidate_id` | bigint | no | FK → candidates.id |  |
| `posting_id` | bigint | no | FK → job_postings.id |  |
| `status` | varchar(20) | no |  | Lifecycle status (see check constraint) |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |

**Constraints:** `UNIQUE(candidate_id,posting_id)`; `CHECK status IN ('received','screening','shortlisted','evaluated','rejected','withdrawn','hired')`

#### `candidate_documents`

Files attached to an application, identified by SHA-256.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `application_id` | bigint | no | FK → applications.id | Application concerned |
| `doc_type` | varchar(20) | no |  |  |
| `sha256` | varchar(64) | no |  | SHA-256 of the file content |
| `original_filename` | varchar(255) | yes |  |  |
| `content_type` | varchar(100) | yes |  |  |
| `size_bytes` | bigint | yes |  |  |
| `storage_key` | varchar(500) | yes |  | Where the file is stored |
| `uploaded_at` | timestamptz | no |  | (default `now()`) |

**Constraints:** `CHECK doc_type IN ('cv','cover_letter','diploma','transcript','certificate','portfolio','other')`; `CHECK sha256 ~ '^[a-f0-9]{64}$'`; `CHECK size_bytes >= 0`

#### `cv_profiles`

Structured CV extracted from a document (schema 1.0), imported by the CV pipeline.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `application_id` | bigint | no | FK → applications.id | Application concerned |
| `document_id` | bigint | no | FK → candidate_documents.id |  |
| `schema_version` | varchar(10) | no |  |  |
| `document_sha256` | varchar(64) | no |  | Hash of the source document |
| `document_language` | varchar(20) | no |  |  |
| `contact` | json | yes |  |  |
| `skills` | json | no |  |  |
| `technologies` | json | no |  |  |
| `certifications` | json | no |  |  |
| `languages` | json | no |  |  |
| `quality_flags` | json | no |  | Extraction warnings (OCR needed, missing sections…) |
| `estimated_experience_months` | integer | yes |  | Total experience estimate |
| `stated_seniority` | varchar(100) | yes |  |  |
| `payload_hash` | varchar(64) | no |  | Hash of the imported payload (idempotent import) |
| `imported_by` | bigint | yes | FK → users.id |  |
| `imported_at` | timestamptz | no |  | (default `now()`) |

**Constraints:** `UNIQUE(application_id,document_id)`; `CHECK document_sha256 ~ '^[a-f0-9]{64}$'`; `CHECK estimated_experience_months IS NULL OR estimated_experience_months >= 0`; `CHECK schema_version = '1.0'`

#### `cv_experiences`

Experience lines of a CV profile.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `profile_id` | bigint | no | FK → cv_profiles.id |  |
| `position` | integer | no |  | Display order |
| `kind` | varchar(20) | no |  | Category of the record (see check constraint) |
| `title` | varchar(300) | no |  |  |
| `organization` | varchar(300) | yes |  |  |
| `start_date` | varchar(7) | yes |  |  |
| `end_date` | varchar(7) | yes |  |  |
| `responsibilities` | json | no |  |  |
| `technologies` | json | no |  |  |

**Constraints:** `CHECK start_date IS NULL OR start_date ~ '^[0-9]{4}(-(0[1-9]|1[0-2]))?$'`; `CHECK kind IN ('employment','internship','freelance','unknown')`; `CHECK end_date IS NULL OR end_date = 'present' OR end_date ~ '^[0-9]{4}(-(0[1-9]|1[0-2]))?$'`

#### `cv_education`

Education lines of a CV profile.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `profile_id` | bigint | no | FK → cv_profiles.id |  |
| `position` | integer | no |  | Display order |
| `qualification` | varchar(300) | no |  |  |
| `institution` | varchar(300) | yes |  |  |
| `graduation_year` | integer | yes |  |  |

**Constraints:** `CHECK graduation_year IS NULL OR graduation_year BETWEEN 1000 AND 9999`

#### `cv_projects`

Projects of a CV profile.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `profile_id` | bigint | no | FK → cv_profiles.id |  |
| `position` | integer | no |  | Display order |
| `name` | varchar(300) | no |  |  |
| `kind` | varchar(20) | no |  | Category of the record (see check constraint) |
| `description` | text | yes |  |  |
| `technologies` | json | no |  |  |

**Constraints:** `CHECK kind IN ('professional','academic','personal','unknown')`

#### `cv_skill_evidence`

One piece of evidence for a skill: type, page, chunk and exact quotation.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `profile_id` | bigint | no | FK → cv_profiles.id |  |
| `position` | integer | no |  | Display order |
| `skill` | varchar(200) | no |  |  |
| `evidence_type` | varchar(30) | no |  | professional_project, academic_project, training_only or mentioned_only |
| `page` | integer | no |  |  |
| `chunk_id` | varchar(100) | no |  | Indexed passage the quotation comes from |
| `quotation` | text | no |  | Exact text from the CV |
| `confidence` | float | yes |  | 0-1 confidence of the classification |
| `duration_months` | integer | yes |  |  |

**Constraints:** `CHECK evidence_type IN ('professional_project','academic_project','training_only','mentioned_only')`; `CHECK duration_months IS NULL OR duration_months >= 0`; `CHECK page >= 1`; `CHECK confidence IS NULL OR confidence BETWEEN 0 AND 1`

### Interviews and evaluations (stage 7)

#### `interviews`

An interview of an application: type, time, place, status, candidate confirmation.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `application_id` | bigint | no | FK → applications.id | Application concerned |
| `type` | varchar(20) | no |  |  |
| `status` | varchar(20) | no |  | Lifecycle status (see check constraint) |
| `starts_at` | timestamptz | no |  |  |
| `ends_at` | timestamptz | no |  | End of the period (NULL = open-ended for assignments) |
| `duration_minutes` | integer | no |  |  |
| `location` | varchar(500) | no |  |  |
| `preparation` | text | yes |  |  |
| `planned_by` | bigint | no | FK → users.id | Staff member who planned the interview |
| `confirmation_token_hash` | varchar(64) | yes | UQ | Hash of the candidate confirmation token |
| `confirmed_at` | timestamptz | yes |  | When the candidate confirmed |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |
| `link_version` | integer | no |  | Incremented on change; invalidates older signed links (default `1`) |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |

**Constraints:** `CHECK duration_minutes BETWEEN 15 AND 480`; `UNIQUE(confirmation_token_hash)`; `CHECK type IN ('hr','technical','situational','manager')`; `CHECK ends_at > starts_at`; `CHECK status IN ('proposed','invited','confirmed','held','evaluated','to_reschedule','cancelled')`

#### `interview_assignments`

An assessor seated on an interview to evaluate one skill; can be withdrawn.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `interview_id` | bigint | no | FK → interviews.id |  |
| `skill_id` | bigint | no | FK → skills.id |  |
| `assessor_id` | bigint | no | FK → users.id |  |
| `status` | varchar(20) | no |  | Lifecycle status (see check constraint) |
| `response` | varchar(10) | no |  | Stored response for replay (idempotency_keys) / assessor answer to a proposal (interview_assignments) (default `pending`) |
| `responded_at` | timestamptz | yes |  |  |
| `withdrawal_reason` | text | yes |  | Required when status = withdrawn |
| `withdrawn_at` | timestamptz | yes |  |  |
| `created_by` | bigint | no | FK → users.id |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `CHECK response IN ('pending','accepted','declined')`; `CHECK status IN ('active','withdrawn')`; `CHECK status = 'active' OR (withdrawal_reason IS NOT NULL AND withdrawn_at IS NOT NULL)`

#### `evaluations`

One assessor's evaluation of one interview (draft, then submitted).

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `interview_id` | bigint | no | FK → interviews.id |  |
| `assessor_id` | bigint | no | FK → users.id |  |
| `status` | varchar(20) | no |  | Lifecycle status (see check constraint) |
| `general_assessment` | text | yes |  |  |
| `recommendation` | varchar(20) | yes |  | favorable, reserved or unfavorable |
| `score` | numeric(3, 2) | yes |  | Overall score (evaluations) / score 1-5 (evaluation_scores) |
| `submitted_at` | timestamptz | yes |  |  |
| `updated_at` | timestamptz | no |  | Last update time (UTC) (default `now()`) |
| `version` | integer | no |  | Optimistic-concurrency counter, checked on update (default `1`) |

**Constraints:** `CHECK status IN ('draft','submitted')`; `CHECK status = 'draft' OR (submitted_at IS NOT NULL AND score IS NOT NULL)`; `UNIQUE(interview_id,assessor_id)`; `CHECK recommendation IS NULL OR recommendation IN ('favorable','reserved','unfavorable')`

#### `evaluation_scores`

Score and observation per skill inside an evaluation.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `evaluation_id` | bigint | no | FK → evaluations.id |  |
| `skill_id` | bigint | no | FK → skills.id |  |
| `score` | integer | yes |  | Overall score (evaluations) / score 1-5 (evaluation_scores) |
| `observation` | text | yes |  |  |

**Constraints:** `CHECK score IS NULL OR score BETWEEN 1 AND 5`; `UNIQUE(evaluation_id,skill_id)`

#### `interview_reminders`

Scheduled reminders for an interview, tied to the link version.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `interview_id` | bigint | no | FK → interviews.id |  |
| `kind` | varchar(30) | no |  | Category of the record (see check constraint) |
| `due_at` | timestamptz | no |  | When the reminder is due |
| `interview_link_version` | integer | no |  | Link version the record refers to |
| `status` | varchar(10) | no |  | Lifecycle status (see check constraint) |
| `sent_at` | timestamptz | yes |  |  |
| `cancelled_at` | timestamptz | yes |  |  |
| `cancel_reason` | varchar(60) | yes |  |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `CHECK status IN ('scheduled','sending','sent','failed','unknown','cancelled')`

#### `reschedule_requests`

A candidate's request for another time, via the signed link.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `interview_id` | bigint | no | FK → interviews.id |  |
| `interview_link_version` | integer | no |  | Link version the record refers to |
| `message` | text | no |  |  |
| `preferred_slots` | json | no |  | Slots proposed by the candidate |
| `status` | varchar(10) | no |  | Lifecycle status (see check constraint) |
| `resolution` | varchar(20) | yes |  | rescheduled, kept, cancelled or other |
| `resolution_note` | text | yes |  |  |
| `resolved_by` | bigint | yes | FK → users.id |  |
| `resolved_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `CHECK status IN ('open','resolved')`; `CHECK resolution IS NULL OR resolution IN ('rescheduled','kept','cancelled','other')`; `CHECK status = 'open' OR (resolution IS NOT NULL AND resolved_at IS NOT NULL)`

#### `candidate_messages`

Approved candidate emails (replanning, clarification, availability request) with content hash and approver.

| Field | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | bigint | no | PK | Internal surrogate key |
| `public_id` | varchar(40) | no | UQ | Public identifier exposed by the API: prefix + ULID (e.g. `req_…`) |
| `operation_key` | varchar(100) | no |  | Idempotency / operation key of the originating request |
| `kind` | varchar(30) | no |  | Category of the record (see check constraint) |
| `candidate_id` | bigint | no | FK → candidates.id |  |
| `primary_interview_id` | bigint | no | FK → interviews.id | Main interview of the message |
| `interview_ids` | json | no |  | All interviews covered by the message |
| `language` | varchar(2) | no |  |  |
| `subject` | varchar(200) | no |  |  |
| `body` | text | no |  |  |
| `content_sha256` | varchar(64) | no |  | SHA-256 of the approved message content |
| `approved_by` | bigint | no | FK → users.id | Staff member who approved the text |
| `approved_at` | timestamptz | no |  |  |
| `ai_assisted` | boolean | no |  | True when the change came through the agentic service |
| `status` | varchar(10) | no |  | Lifecycle status (see check constraint) |
| `attempts` | integer | no |  | Delivery attempts |
| `last_error` | varchar(300) | yes |  |  |
| `sent_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz | no |  | Creation time (UTC) (default `now()`) |

**Constraints:** `CHECK kind IN ('replanning','clarification','availability_request')`; `CHECK language IN ('fr','en')`; `CHECK status IN ('queued','sent','failed','unknown')`; `UNIQUE(operation_key,candidate_id)`

## 4. Agentic service stores (SQLite)

These tables are created with `CREATE TABLE IF NOT EXISTS` at start-up. Most payloads are stored as JSON
documents validated by Pydantic models. Foreign keys are logical (by id), not declared, except
`messages.conversation_id`, `ai_action_log.run_id` and `annotations`.

### 4.1 `agentic/data/agentic.db` ([database/connection.py](../../agentic/app/database/connection.py))

| Table | Purpose | Key fields |
|---|---|---|
| `conversations` | Manager and assistant conversations | `id` PK, `owner_id`, `kind` (manager or assistant), `state` (JSON), `updated_at` |
| `messages` | Messages of a conversation | `id` PK, `conversation_id` → conversations, `role`, `content`, `created_at` |
| `pending_actions` | Drafts and proposals that wait for a click | `id` PK (`act_…`), `conversation_id`, `owner_id`, `action_type`, `status`, `payload` (JSON `PendingAction`), `expires_at` |
| `plan_runs` | Orchestration runs, paused while waiting for approval | `id` PK (`run_…`), `owner_id`, `workflow`, `status`, `payload` (JSON `PlanRun`) |
| `interview_kits` | Question kits per interview | `interview_id` PK, `recruitment_id`, `application_id`, `payload` |
| `mock_*` (7 tables) | Stand-in backend: interviews, notifications, idempotency, unavailability, applications, hiring requests | Used only when `BACKEND_MODE=mock` |
| `agent_runs` | One row per agent run ("what I did") | `run_id` PK, `user_id`, `role`, `status`, `pending_action_id` UNIQUE, `confirmation_status`, `confirmed_by`, `model`, `tokens` ([audit.py](../../agentic/app/audit.py)) |
| `ai_action_log` | Ordered tool and model calls of a run | `run_id` → agent_runs, `tool`, `params`, `prompt_name`, `prompt_version`, `model`, token counts, `cache_hit` |
| `action_payloads` | Exact payload of a pending action | `pending_action_id` PK |
| `backend_audit_log` | Mock-backend writes made "via ai" | `run_id`, `pending_action_id`, `confirmed_by`, `entity`, `previous_version`, `version` |

### 4.2 `agentic/data/llm.sqlite3` ([llm.py](../../agentic/app/llm.py))

| Table | Purpose |
|---|---|
| `llm_call_log` | Every model call: prompt name, version and hash, model, temperature, tokens, latency, cache hit, error, provider, input hash |
| `llm_cache` | Reply per cache key (prompt hash and version, policy, input, model, provider, temperature) |
| `token_reservations` | Tokens reserved before a call, so the quota guard counts calls that are still in flight |

### 4.3 CV pipeline stores

| File / table | Purpose | Source |
|---|---|---|
| `cv_profiles`, `candidate_evidence` | Extraction results keyed by source SHA-256, schema version, prompt version and model | [ingestion/service.py](../../agentic/app/ingestion/service.py) |
| `active`, `link_versions` | Which profile is active for each (application, document) | same |
| `processing` | Per-file processing status, quality flags and tokens | same |
| `passages` + FTS5 `terms` | Indexed passages with page and line range, and the keyword index | [rag/hybrid.py](../../agentic/app/rag/hybrid.py) |
| `proofs` | Skill evidence per application for ranking checks | same |
| Chroma collection | 384-dimension E5 vectors with metadata `application_id`, document and version | [rag/vector_store.py](../../agentic/app/rag/vector_store.py) |

## 5. Database workflow: the lifecycle of the data

```mermaid
flowchart LR
    C["Create<br/>POST with Pydantic validation<br/>+ CHECK constraints"] --> S["Store<br/>transaction per request<br/>audit_logs + status_history"]
    S --> R["Retrieve<br/>scoped SELECT:<br/>role + assignment in force"]
    R --> P["Process<br/>agent plans in code<br/>(local time, solver, validator)"]
    P --> U["Update<br/>version check (409 stale)<br/>row locks for scheduling<br/>idempotency key"]
    U --> S
    U --> H["History<br/>versions / snapshots<br/>withdrawn instead of deleted"]
```

| Phase | How it works | Example |
|---|---|---|
| Creation | Pydantic schemas reject malformed input (422). Database `CHECK` constraints are the last line | An interview with `ends_at ≤ starts_at` is impossible |
| Validation | The workflow engine allows only listed transitions per role and status | Only HR can approve a submitted request |
| Storage | One transaction per request (`get_db`, D7). Audit and status history are written in the same transaction | A rolled-back request leaves no audit row. Failed-login audit uses an independent session (D6) |
| Retrieval | Scope is applied in SQL. Out-of-scope objects return 404, not 403 | An assessor sees only interviews where they hold an active seat and an assignment in force |
| Processing by agents | The agent reads through the API, converts to local time and computes the plan in code | Withdrawal rescheduling uses the replanning queue and its suggestions |
| Update | Optimistic `version`. Scheduling locks assessor rows in ascending id order, retries a deadlock once, then returns 409 (D21) | Two evaluators cannot double-book an assessor |
| Deletion | Rare. Business records are withdrawn, cancelled or versioned instead | A withdrawn assessor seat keeps its reason and date |

## 6. Design decisions

- **Normalisation.** The core entities are in third normal form: skills, criteria, seats and scores have
  their own tables. JSON is used deliberately for snapshots (`request_versions.snapshot`), lists that are
  always read whole (`languages`, `tools`, `channels`, `preferred_slots`), and imported CV structures that
  follow an external schema (`cv_profiles.skills`).
- **Consistency over convenience.** Business rules live in `CHECK` constraints *and* in the service layer.
  A bug in one layer is caught by the other.
- **Concurrency.** Optimistic versions protect forms. Pessimistic row locks protect scheduling, where two
  users racing for the same assessor is a real risk.
- **Auditability.** Every change can be traced to an actor and a request id. Changes that came through the
  agent are flagged `ai_assisted` with their `operation_key` (migration 0008).
- **Idempotency in the database.** `idempotency_keys` stores the first response. Agent retries are therefore
  safe end to end.
- **Scalability.** Composite indexes cover the hot paths, for example `ix_assignments_user_request_ends(user_id, request_id, ends_at)` for scope checks and `ix_interviews_period(starts_at, ends_at)` and `ix_availabilities_user_period` for overlap checks. No load test has been run;
  partitioning is not needed at the scale of the demo data. The in-process rate
  limiter and the dashboard's `QUEUE_LIMIT` are the first limits to revisit (Document 6).
- **Separate agent store.** Agent state has a different lifetime and trust level than the system of
  record. Keeping it in SQLite means the agent can be reset without touching business data.
