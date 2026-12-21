# Agentic service: what we need from the backend

Proposal from the agentic team, to discuss with the backend team. Until these endpoints exist, the agentic service
uses mock data with the same shapes (`agentic/app/tools/mock_data.py`).

## 1. Login

- The frontend sends the user's JWT to the agentic service in `Authorization: Bearer <token>`.
- The agentic service sends the same token on every backend call, so **the backend decides who can see and do what**.
- Needed: `GET /api/me` → `{ "user_id", "role", "language" }`.
  Roles: `manager`, `hr`, `recruiter`, `internal_evaluator`, `assessor`, `candidate`.

## 2. Hiring requests (request assistant)

### `POST /api/hiring-requests`: store a request sent by a manager

Body (the agentic service builds it; the manager has confirmed it):

```json
{
  "request_id": "",
  "manager_id": "mgr-1",
  "conversation_id": "conv_a4307d2d97a6",
  "submitted_at": "2026-12-21T10:30:00+00:00",
  "status": "submitted",
  "draft": {
    "job_title": "Développeur backend",
    "department": "IT",
    "headcount": 2,
    "location": "Alger",
    "start_date": "2027-02-01",
    "urgency": "high",
    "reason": "workload",
    "responsibilities": ["Développer l'API du portail client"],
    "skills": [
      { "name": "Python", "category": "must_have", "reason": "utilisé dès le premier jour" },
      { "name": "Docker", "category": "learnable", "reason": "le tech lead peut former" }
    ],
    "experience": "1 à 3 ans",
    "team_context": "Équipe de 4, encadré par le tech lead",
    "mentoring_available": true
  },
  "review": {
    "complete": true,
    "missing": [],
    "warnings": [],
    "summary": "2 × Développeur backend à Alger début 2027-02-01. ..."
  },
  "briefing": {
    "similar_requests": [{ "request_id": "REQ-2026-055", "job_title": "Développeur Backend", "department": "IT",
                           "status": "approved", "created_at": "2026-12-10", "similarity": 0.73 }],
    "open_duplicates": [{ "request_id": "REQ-2026-055", "job_title": "Développeur Backend", "department": "IT",
                          "status": "open", "created_at": "", "similarity": 1.0 }],
    "matching_cvs": { "count": 4, "must_haves_used": ["Python", "PostgreSQL"], "examples": ["CAND-0101"] },
    "past_outcomes": [{ "recruitment_id": "REC-2026-007", "job_title": "Développeur Backend",
                        "filled": false, "days_to_fill": null }],
    "highlights": ["Un recrutement est déjà ouvert pour un poste proche : ..."]
  }
}
```

Response: `{ "request_id": "REQ-..." }`.

- `skills[].category` is one of `must_have`, `learnable`, `nice_to_have`.
- `urgency` is one of `low`, `medium`, `high`. `reason` is one of `departure`, `new_position`, `workload`,
  `new_initiative`.
- Store `draft` field by field (HR's screen filters and displays them). `review` and `briefing` can be stored as JSON.

### `GET /api/hiring-requests` and `GET /api/hiring-requests/{id}`

Same shape as above. HR sees all requests; a manager sees only their own. For a request the user may not see,
answer 404, not 403, so its existence is not revealed.

### Data the research step reads

| Endpoint | Fields used |
|---|---|
| `GET /api/hiring-requests` | `request_id`, `job_title`, `department`, `status`, `created_at`, `skills` (names) |
| `GET /api/recruitments` | `recruitment_id`, `request_id`, `job_title`, `department`, `status` (`open` / `closed`), `filled`, `days_to_fill` |

## 3. From Fadoua (AI pair)

| Function | Used for |
|---|---|
| `compare_roles(draft, context)` | similar existing requests |
| `search_cvs(request, context)` | CVs already in the system with the must-have skills |

## Open questions

1. Is the JWT signed with a shared secret we can verify, or do we always call `GET /api/me`?
2. Should HR's screen read the briefing from the backend (stored when the request is sent), or ask the agentic
   service again when the screen opens, so the numbers are fresh?
3. Does the backend want conversations stored in the central database? For now they live in the agentic
   service's own SQLite file.
