"""The only place that talks to the backend. Swap MockBackendClient for HttpBackendClient when the API exists.

Endpoint paths in HttpBackendClient are our proposal (see docs/agentic-contracts.md), to agree with the backend team.
"""

import json
import uuid
from collections import defaultdict
from datetime import date
from typing import Protocol

import httpx

from app.core.exceptions import BackendUnavailableError, NotFoundError, PermissionDeniedError, StaleDataError
from app.core.permissions import Role, UserContext
from app.database.connection import connect
from app.scheduling.conflicts import find_conflicts
from app.schemas.recruitment import SubmittedRequest
from app.schemas.scheduling import (
    Assessor,
    CandidatePreference,
    ChangeKind,
    Interview,
    InterviewTemplate,
    RescheduleChange,
    ShortlistedCandidate,
    Unavailability,
)
from app.tools import mock_data


class BackendClient(Protocol):
    # hiring requests
    def get_existing_requests(self, user: UserContext) -> list[dict]: ...
    def get_recruitments(self, user: UserContext) -> list[dict]: ...
    def submit_hiring_request(self, user: UserContext, request: SubmittedRequest) -> str: ...
    def get_hiring_request(self, user: UserContext, request_id: str) -> SubmittedRequest: ...
    def list_hiring_requests(self, user: UserContext) -> list[SubmittedRequest]: ...
    # scheduling
    def get_assignments(self, user: UserContext) -> set[str]: ...
    def get_assessors(self, user: UserContext) -> list[Assessor]: ...
    def get_interviews(self, user: UserContext) -> list[Interview]: ...
    def get_unavailability(self, user: UserContext) -> list[Unavailability]: ...
    def get_candidate_preferences(self, user: UserContext) -> dict[str, CandidatePreference]: ...
    def apply_interview_changes(self, user: UserContext, changes: list[RescheduleChange], reason: str,
                                idempotency_key: str) -> dict: ...
    # shortlist scheduling
    def get_shortlist(self, user: UserContext, recruitment_id: str) -> list[ShortlistedCandidate]: ...
    def get_interview_template(self, user: UserContext, recruitment_id: str) -> InterviewTemplate: ...
    def get_closed_days(self, user: UserContext) -> set[date]: ...
    def get_past_evaluations(self, user: UserContext) -> dict[str, dict[str, int]]: ...
    def create_interviews(self, user: UserContext, interviews: list[Interview], idempotency_key: str) -> dict: ...
    def send_candidate_messages(self, user: UserContext, messages: list[dict], idempotency_key: str) -> dict: ...


class MockBackendClient:
    """Fake backend: reads mock_data and keeps what changes (requests, interviews, notifications) in SQLite."""

    def __init__(self, db_path: str, today: date | None = None):
        self.db_path = db_path
        self.monday = mock_data.next_monday(today)
        with connect(self.db_path) as db:
            if db.execute("SELECT COUNT(*) FROM mock_interviews").fetchone()[0] == 0:
                db.executemany("INSERT INTO mock_interviews (interview_id, payload) VALUES (?, ?)",
                               [(i["interview_id"], json.dumps(i)) for i in mock_data.build_interviews(self.monday)])

    # ---- hiring requests ----

    def get_existing_requests(self, user: UserContext) -> list[dict]:
        return [dict(r) for r in mock_data.HIRING_REQUESTS]

    def get_recruitments(self, user: UserContext) -> list[dict]:
        return [dict(r) for r in mock_data.RECRUITMENTS]

    def submit_hiring_request(self, user: UserContext, request: SubmittedRequest) -> str:
        request_id = request.request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"
        payload = request.model_copy(update={"request_id": request_id})
        with connect(self.db_path) as db:
            db.execute(
                "INSERT INTO mock_hiring_requests (request_id, manager_id, payload) VALUES (?, ?, ?)",
                (request_id, user.user_id, payload.model_dump_json()),
            )
        return request_id

    def get_hiring_request(self, user: UserContext, request_id: str) -> SubmittedRequest:
        with connect(self.db_path) as db:
            row = db.execute(
                "SELECT manager_id, payload FROM mock_hiring_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError("Demande introuvable.")
        if user.role != Role.hr and row["manager_id"] != user.user_id:
            # Same answer as "not found": never reveal that a request exists.
            raise NotFoundError("Demande introuvable.")
        return SubmittedRequest.model_validate(json.loads(row["payload"]))

    def list_hiring_requests(self, user: UserContext) -> list[SubmittedRequest]:
        query = "SELECT payload FROM mock_hiring_requests"
        params: tuple = ()
        if user.role != Role.hr:
            query += " WHERE manager_id = ?"
            params = (user.user_id,)
        with connect(self.db_path) as db:
            rows = db.execute(query + " ORDER BY created_at DESC", params).fetchall()
        return [SubmittedRequest.model_validate(json.loads(r["payload"])) for r in rows]

    # ---- scheduling: reads ----

    def get_assignments(self, user: UserContext) -> set[str]:
        return set(mock_data.ASSIGNMENTS.get(user.user_id, set()))

    def get_assessors(self, user: UserContext) -> list[Assessor]:
        return [Assessor.model_validate(a) for a in mock_data.ASSESSORS]

    def get_interviews(self, user: UserContext) -> list[Interview]:
        """All interviews: they are needed to know who is busy. What the user may SEE is filtered by guardrails."""
        with connect(self.db_path) as db:
            rows = db.execute("SELECT payload FROM mock_interviews ORDER BY interview_id").fetchall()
        return [Interview.model_validate(json.loads(r["payload"])) for r in rows]

    def get_unavailability(self, user: UserContext) -> list[Unavailability]:
        return [Unavailability.model_validate(u) for u in mock_data.build_unavailability(self.monday)]

    def get_candidate_preferences(self, user: UserContext) -> dict[str, CandidatePreference]:
        prefs = [CandidatePreference.model_validate(p) for p in mock_data.CANDIDATE_PREFERENCES]
        return {p.application_id: p for p in prefs}

    # ---- scheduling: write ----

    def apply_interview_changes(self, user: UserContext, changes: list[RescheduleChange], reason: str,
                                idempotency_key: str) -> dict:
        """All or nothing. Refuses if an interview changed since the plan (version), or if the result double-books."""
        with connect(self.db_path) as db:
            done = db.execute("SELECT result FROM mock_idempotency WHERE key = ?", (idempotency_key,)).fetchone()
            if done:
                return json.loads(done["result"])

            rows = db.execute("SELECT payload FROM mock_interviews").fetchall()
            interviews = {i.interview_id: i for i in
                          (Interview.model_validate(json.loads(r["payload"])) for r in rows)}

            notifications = []
            for change in changes:
                interview = interviews.get(change.interview_id)
                if interview is None or interview.version != change.expected_version:
                    raise StaleDataError(f"L'entretien {change.interview_id} a été modifié entre-temps.")
                if change.kind == ChangeKind.substitute:
                    for seat in interview.assessors:
                        if seat.assessor_id == change.withdrawn_assessor_id:
                            seat.assessor_id = change.substitute_assessor_id
                    notifications.append((change.substitute_assessor_id, "assessor_assigned",
                                          {"interview_id": interview.interview_id}))
                    notifications.append((interview.application_id, "candidate_assessor_changed",
                                          {"interview_id": interview.interview_id}))
                elif change.kind == ChangeKind.new_slot:
                    interview.start, interview.end = change.after.start, change.after.end
                    interview.status = "proposed"
                    interview.candidate_confirmed = False  # the candidate must confirm the new time
                    notifications.append((interview.application_id, "candidate_new_slot",
                                          {"interview_id": interview.interview_id,
                                           "old_start": change.before.start.isoformat(),
                                           "new_start": interview.start.isoformat()}))
                else:
                    interview.status = "needs_rescheduling"
                    notifications.append((interview.application_id, "candidate_slot_request",
                                          {"interview_id": interview.interview_id}))
                interview.version += 1

            problems = find_conflicts(list(interviews.values()))
            if problems:
                raise StaleDataError("Le planning n'est plus valide : " + " ".join(problems))

            for change in changes:
                i = interviews[change.interview_id]
                db.execute("UPDATE mock_interviews SET payload = ? WHERE interview_id = ?",
                           (i.model_dump_json(), i.interview_id))
            for recipient, kind, payload in notifications:
                db.execute("INSERT INTO mock_notifications (idempotency_key, recipient, kind, payload) "
                           "VALUES (?, ?, ?, ?)", (idempotency_key, recipient, kind, json.dumps(payload)))
            result = {"updated_interviews": [c.interview_id for c in changes],
                      "notifications_sent": len(notifications)}
            db.execute("INSERT INTO mock_idempotency (key, result) VALUES (?, ?)",
                       (idempotency_key, json.dumps(result)))
            return result

    # ---- shortlist scheduling ----

    def _check_assigned(self, user: UserContext, recruitment_id: str) -> None:
        if recruitment_id not in self.get_assignments(user):
            raise NotFoundError("Recrutement introuvable.")  # same answer as "not allowed"

    def get_shortlist(self, user: UserContext, recruitment_id: str) -> list[ShortlistedCandidate]:
        self._check_assigned(user, recruitment_id)
        return [ShortlistedCandidate.model_validate(c) for c in mock_data.SHORTLISTS.get(recruitment_id, [])]

    def get_interview_template(self, user: UserContext, recruitment_id: str) -> InterviewTemplate:
        self._check_assigned(user, recruitment_id)
        template = mock_data.INTERVIEW_TEMPLATES.get(recruitment_id)
        if template is None:
            raise NotFoundError("Aucun modèle d'entretien pour ce recrutement.")
        return InterviewTemplate.model_validate(template)

    def get_closed_days(self, user: UserContext) -> set[date]:
        return {date.fromisoformat(d) for d in mock_data.build_closed_days(self.monday)}

    def get_past_evaluations(self, user: UserContext) -> dict[str, dict[str, int]]:
        return {k: dict(v) for k, v in mock_data.PAST_EVALUATIONS.items()}

    def create_interviews(self, user: UserContext, interviews: list[Interview], idempotency_key: str) -> dict:
        """All or nothing. Refuses duplicates and double bookings. Notifies each assessor once."""
        for interview in interviews:
            self._check_assigned(user, interview.recruitment_id)
        with connect(self.db_path) as db:
            done = db.execute("SELECT result FROM mock_idempotency WHERE key = ?", (idempotency_key,)).fetchone()
            if done:
                return json.loads(done["result"])
            rows = db.execute("SELECT payload FROM mock_interviews").fetchall()
            existing = [Interview.model_validate(json.loads(r["payload"])) for r in rows]
            taken = {i.interview_id for i in existing}
            if any(i.interview_id in taken for i in interviews):
                raise StaleDataError("Un entretien avec cet identifiant existe déjà.")
            problems = find_conflicts(existing + interviews)
            if problems:
                raise StaleDataError("Le planning n'est plus valide : " + " ".join(problems))

            per_assessor = defaultdict(list)
            for interview in interviews:
                db.execute("INSERT INTO mock_interviews (interview_id, payload) VALUES (?, ?)",
                           (interview.interview_id, interview.model_dump_json()))
                for seat in interview.assessors:
                    per_assessor[seat.assessor_id].append(interview.interview_id)
            for assessor_id, ids in per_assessor.items():
                db.execute("INSERT INTO mock_notifications (idempotency_key, recipient, kind, payload) "
                           "VALUES (?, ?, ?, ?)", (idempotency_key, assessor_id, "assessor_assigned",
                                                   json.dumps({"interview_ids": ids})))
            result = {"created_interviews": [i.interview_id for i in interviews],
                      "notifications_sent": len(per_assessor)}
            db.execute("INSERT INTO mock_idempotency (key, result) VALUES (?, ?)",
                       (idempotency_key, json.dumps(result)))
            return result

    def list_notifications(self) -> list[dict]:
        """Mock only: what would have been sent."""
        with connect(self.db_path) as db:
            rows = db.execute("SELECT recipient, kind, payload, idempotency_key FROM mock_notifications "
                              "ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def send_candidate_messages(self, user: UserContext, messages: list[dict], idempotency_key: str) -> dict:
        with connect(self.db_path) as db:
            done = db.execute("SELECT result FROM mock_idempotency WHERE key = ?", (idempotency_key,)).fetchone()
            if done:
                return json.loads(done["result"])
            sent = []
            seen_recipients = set()
            for item in messages:
                cid = item["candidate_id"]
                if cid in seen_recipients:
                    continue
                seen_recipients.add(cid)
                db.execute(
                    "INSERT INTO mock_notifications (idempotency_key, recipient, kind, payload) VALUES (?, ?, ?, ?)",
                    (idempotency_key, cid, item.get("kind", "candidate_message"), json.dumps(item, ensure_ascii=False)),
                )
                sent.append(cid)
            result = {"sent_count": len(sent), "recipients": sent, "via": "ai", "confirmed_by": user.user_id}
            db.execute("INSERT INTO mock_idempotency (key, result) VALUES (?, ?)",
                       (idempotency_key, json.dumps(result)))
            return result


class HttpBackendClient:
    """Real backend over HTTP, with the user's own token so the backend enforces permissions."""

    def __init__(self, base_url: str, timeout: float = 10):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, user: UserContext, method: str, path: str, headers: dict | None = None,
                 **kwargs) -> dict | list:
        all_headers = {"Authorization": f"Bearer {user.token}"} if user.token else {}
        all_headers.update(headers or {})
        try:
            response = httpx.request(method, f"{self.base_url}{path}", headers=all_headers,
                                     timeout=self.timeout, **kwargs)
        except httpx.HTTPError as exc:
            raise BackendUnavailableError(f"Backend injoignable : {exc.__class__.__name__}") from exc
        if response.status_code == 403:
            raise PermissionDeniedError("Accès refusé par le backend.")
        if response.status_code == 404:
            raise NotFoundError("Ressource introuvable.")
        if response.status_code == 409:
            raise StaleDataError("Les données ont changé entre-temps.")
        if response.status_code >= 400:
            raise BackendUnavailableError(f"Erreur backend ({response.status_code}).")
        return response.json()

    def get_existing_requests(self, user: UserContext) -> list[dict]:
        return self._request(user, "GET", "/api/hiring-requests")

    def get_recruitments(self, user: UserContext) -> list[dict]:
        return self._request(user, "GET", "/api/recruitments")

    def submit_hiring_request(self, user: UserContext, request: SubmittedRequest) -> str:
        data = self._request(user, "POST", "/api/hiring-requests", json=request.model_dump(mode="json"))
        return data["request_id"]

    def get_hiring_request(self, user: UserContext, request_id: str) -> SubmittedRequest:
        return SubmittedRequest.model_validate(self._request(user, "GET", f"/api/hiring-requests/{request_id}"))

    def list_hiring_requests(self, user: UserContext) -> list[SubmittedRequest]:
        return [SubmittedRequest.model_validate(r) for r in self._request(user, "GET", "/api/hiring-requests")]

    def get_assignments(self, user: UserContext) -> set[str]:
        return set(self._request(user, "GET", "/api/me/assignments"))

    def get_assessors(self, user: UserContext) -> list[Assessor]:
        return [Assessor.model_validate(a) for a in self._request(user, "GET", "/api/assessors")]

    def get_interviews(self, user: UserContext) -> list[Interview]:
        return [Interview.model_validate(i) for i in self._request(user, "GET", "/api/interviews")]

    def get_unavailability(self, user: UserContext) -> list[Unavailability]:
        return [Unavailability.model_validate(u) for u in self._request(user, "GET", "/api/availability/blocked")]

    def get_candidate_preferences(self, user: UserContext) -> dict[str, CandidatePreference]:
        prefs = [CandidatePreference.model_validate(p) for p in
                 self._request(user, "GET", "/api/candidate-preferences")]
        return {p.application_id: p for p in prefs}

    def apply_interview_changes(self, user: UserContext, changes: list[RescheduleChange], reason: str,
                                idempotency_key: str) -> dict:
        return self._request(user, "POST", "/api/interviews/reschedule",
                             headers={"Idempotency-Key": idempotency_key},
                             json={"reason": reason, "changes": [c.model_dump(mode="json") for c in changes]})

    def get_shortlist(self, user: UserContext, recruitment_id: str) -> list[ShortlistedCandidate]:
        return [ShortlistedCandidate.model_validate(c) for c in
                self._request(user, "GET", f"/api/recruitments/{recruitment_id}/shortlist")]

    def get_interview_template(self, user: UserContext, recruitment_id: str) -> InterviewTemplate:
        return InterviewTemplate.model_validate(
            self._request(user, "GET", f"/api/recruitments/{recruitment_id}/interview-template"))

    def get_closed_days(self, user: UserContext) -> set[date]:
        return {date.fromisoformat(d) for d in self._request(user, "GET", "/api/calendar/closed-days")}

    def get_past_evaluations(self, user: UserContext) -> dict[str, dict[str, int]]:
        return self._request(user, "GET", "/api/assessors/past-evaluations")

    def create_interviews(self, user: UserContext, interviews: list[Interview], idempotency_key: str) -> dict:
        return self._request(user, "POST", "/api/interviews/batch", headers={"Idempotency-Key": idempotency_key},
                             json={"interviews": [i.model_dump(mode="json") for i in interviews]})

    def send_candidate_messages(self, user: UserContext, messages: list[dict], idempotency_key: str) -> dict:
        return self._request(user, "POST", "/api/notifications/send", headers={"Idempotency-Key": idempotency_key},
                             json={"messages": messages})
