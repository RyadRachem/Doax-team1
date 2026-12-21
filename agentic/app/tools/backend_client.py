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
    Application,
    Assessor,
    CandidatePreference,
    ChangeKind,
    Interview,
    InterviewTemplate,
    MissingEvaluation,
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
    # assessor unavailability, application decisions, evaluation forms
    def declare_unavailability(self, user: UserContext, block: Unavailability, interview_ids: list[str],
                               idempotency_key: str) -> dict: ...
    def get_applications(self, user: UserContext, recruitment_id: str) -> list[Application]: ...
    def decide_application(self, user: UserContext, application_id: str, decision: str, reason: str,
                           expected_version: int, idempotency_key: str) -> dict: ...
    def get_missing_evaluations(self, user: UserContext) -> list[MissingEvaluation]: ...
    def send_evaluation_reminders(self, user: UserContext, items: list[MissingEvaluation],
                                  idempotency_key: str) -> dict: ...


class MockBackendClient:
    """Fake backend: reads mock_data and keeps what changes (requests, interviews, notifications) in SQLite."""

    def __init__(self, db_path: str, today: date | None = None):
        self.db_path = db_path
        self.monday = mock_data.next_monday(today)
        with connect(self.db_path) as db:
            if db.execute("SELECT COUNT(*) FROM mock_interviews").fetchone()[0] == 0:
                db.executemany("INSERT INTO mock_interviews (interview_id, payload) VALUES (?, ?)",
                               [(i["interview_id"], json.dumps(i)) for i in mock_data.build_interviews(self.monday)])
            if db.execute("SELECT COUNT(*) FROM mock_applications").fetchone()[0] == 0:
                db.executemany("INSERT INTO mock_applications (application_id, payload) VALUES (?, ?)",
                               [(a["application_id"], json.dumps(a)) for a in mock_data.APPLICATIONS])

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
        with connect(self.db_path) as db:
            declared = [json.loads(r["payload"]) for r in db.execute("SELECT payload FROM mock_unavailability")]
        return [Unavailability.model_validate(u) for u in mock_data.build_unavailability(self.monday) + declared]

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
        shortlisted = [a for a in self.get_applications(user, recruitment_id) if a.status == "shortlisted"]
        details = {c["application_id"]: c for c in mock_data.SHORTLISTS.get(recruitment_id, [])}
        known = [ShortlistedCandidate.model_validate(details[a.application_id]) for a in shortlisted
                 if a.application_id in details]
        added = [ShortlistedCandidate(application_id=a.application_id, candidate_label=a.candidate_label,
                                      language=a.candidate_language, rank=len(details) + n, skills=a.skills)
                 for n, a in enumerate((a for a in shortlisted if a.application_id not in details), 1)]
        return sorted(known, key=lambda c: c.rank) + added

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

    # ---- assessor unavailability, application decisions, evaluation forms ----

    def _staff_for(self, recruitment_id: str) -> list[str]:
        """Who handles a recruitment: its internal evaluators, else its recruiters."""
        assigned = [u for u, recs in mock_data.ASSIGNMENTS.items() if recruitment_id in recs]
        evaluators = [u for u in assigned if mock_data.USERS.get(u, {}).get("role") == "internal_evaluator"]
        return evaluators or [u for u in assigned if mock_data.USERS.get(u, {}).get("role") == "recruiter"]

    def _done(self, db, key: str) -> dict | None:
        row = db.execute("SELECT result FROM mock_idempotency WHERE key = ?", (key,)).fetchone()
        return json.loads(row["result"]) if row else None

    def _finish(self, db, key: str, result: dict, notifications: list[tuple[str, str, dict]]) -> dict:
        for recipient, kind, payload in notifications:
            db.execute("INSERT INTO mock_notifications (idempotency_key, recipient, kind, payload) VALUES (?, ?, ?, ?)",
                       (key, recipient, kind, json.dumps(payload, ensure_ascii=False)))
        db.execute("INSERT INTO mock_idempotency (key, result) VALUES (?, ?)", (key, json.dumps(result)))
        return result

    def declare_unavailability(self, user: UserContext, block: Unavailability, interview_ids: list[str],
                               idempotency_key: str) -> dict:
        """An assessor blocks a period for THEMSELF. The staff of each affected recruitment is told to reschedule."""
        if user.role != Role.assessor or block.assessor_id != user.user_id:
            raise PermissionDeniedError("Un évaluateur ne peut déclarer que sa propre indisponibilité.")
        with connect(self.db_path) as db:
            if done := self._done(db, idempotency_key):
                return done
            rows = db.execute("SELECT payload FROM mock_interviews").fetchall()
            interviews = {i.interview_id: i for i in (Interview.model_validate(json.loads(r["payload"])) for r in rows)}
            per_staff = defaultdict(list)
            for iid in interview_ids:
                interview = interviews.get(iid)
                if interview is None or not any(s.assessor_id == user.user_id for s in interview.assessors):
                    raise StaleDataError("Vos entretiens ont changé entre-temps.")
                for staff in self._staff_for(interview.recruitment_id):
                    per_staff[staff].append(iid)
            db.execute("INSERT INTO mock_unavailability (assessor_id, payload) VALUES (?, ?)",
                       (user.user_id, block.model_dump_json()))
            payload = {"assessor_id": user.user_id, "start": block.start.isoformat(), "end": block.end.isoformat(),
                       "reason": block.reason}
            notes = [(staff, "assessor_unavailable", {**payload, "interview_ids": ids}) for staff, ids in per_staff.items()]
            return self._finish(db, idempotency_key, {"recorded": True, "notified": sorted(per_staff)}, notes)

    def _applications(self, db) -> dict[str, Application]:
        rows = db.execute("SELECT payload FROM mock_applications").fetchall()
        return {a.application_id: a for a in (Application.model_validate(json.loads(r["payload"])) for r in rows)}

    def get_applications(self, user: UserContext, recruitment_id: str) -> list[Application]:
        self._check_assigned(user, recruitment_id)
        with connect(self.db_path) as db:
            apps = self._applications(db)
        return sorted((a for a in apps.values() if a.recruitment_id == recruitment_id), key=lambda a: a.application_id)

    def decide_application(self, user: UserContext, application_id: str, decision: str, reason: str,
                           expected_version: int, idempotency_key: str) -> dict:
        if decision not in ("shortlisted", "rejected"):
            raise PermissionDeniedError("Décision inconnue.")
        with connect(self.db_path) as db:
            if done := self._done(db, idempotency_key):
                return done
            app = self._applications(db).get(application_id)
            if app is None or app.recruitment_id not in self.get_assignments(user):
                raise NotFoundError("Candidature introuvable.")
            if app.version != expected_version:
                raise StaleDataError("La candidature a été modifiée entre-temps.")
            before = app.status
            app.status, app.version = decision, app.version + 1
            db.execute("UPDATE mock_applications SET payload = ? WHERE application_id = ?",
                       (app.model_dump_json(), application_id))
            result = {"application_id": application_id, "before": before, "after": decision, "version": app.version,
                      "reason": reason, "decided_by": user.user_id, "via": "ai"}
            return self._finish(db, idempotency_key, result, [])  # the candidate is told separately

    def get_missing_evaluations(self, user: UserContext) -> list[MissingEvaluation]:
        allowed = self.get_assignments(user)
        return [MissingEvaluation.model_validate(m) for m in mock_data.build_missing_evaluations(self.monday)
                if m["recruitment_id"] in allowed]

    def send_evaluation_reminders(self, user: UserContext, items: list[MissingEvaluation],
                                  idempotency_key: str) -> dict:
        """One reminder per assessor, listing all their missing forms."""
        allowed = self.get_assignments(user)
        if any(i.recruitment_id not in allowed for i in items):
            raise NotFoundError("Entretien introuvable.")
        per_assessor = defaultdict(list)
        for item in items:
            per_assessor[item.assessor_id].append(item.interview_id)
        with connect(self.db_path) as db:
            if done := self._done(db, idempotency_key):
                return done
            notes = [(a, "evaluation_form_reminder", {"interview_ids": ids}) for a, ids in per_assessor.items()]
            return self._finish(db, idempotency_key, {"reminded": sorted(per_assessor)}, notes)


class HttpBackendClient:
    """Real backend over HTTP, with the user's own token so the backend enforces permissions."""

    def __init__(self, base_url: str, timeout: float = 10):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, user: UserContext, method: str, path: str, headers: dict | None = None,
                 **kwargs) -> dict | list:
        all_headers = {"Authorization": f"Bearer {user.token}"} if user.token else {}
        if path.startswith("/api/"):
            raise BackendUnavailableError("Legacy API unavailable on backend 25549ae.")
        if not user.token:
            raise PermissionDeniedError("Bearer token required.")
        all_headers.update(headers or {})
        try:
            with httpx.Client(trust_env=False, follow_redirects=False) as client:
                response = client.request(method, f"{self.base_url}{path}", headers=all_headers,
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

    def declare_unavailability(self, user: UserContext, block: Unavailability, interview_ids: list[str],
                               idempotency_key: str) -> dict:
        return self._request(user, "POST", "/api/assessors/me/unavailability",
                             headers={"Idempotency-Key": idempotency_key},
                             json={**block.model_dump(mode="json"), "affected_interview_ids": interview_ids})

    def get_applications(self, user: UserContext, recruitment_id: str) -> list[Application]:
        return [Application.model_validate(a) for a in
                self._request(user, "GET", f"/api/recruitments/{recruitment_id}/applications")]

    def decide_application(self, user: UserContext, application_id: str, decision: str, reason: str,
                           expected_version: int, idempotency_key: str) -> dict:
        return self._request(user, "POST", f"/api/applications/{application_id}/decision",
                             headers={"Idempotency-Key": idempotency_key},
                             json={"decision": decision, "reason": reason, "expected_version": expected_version})

    def get_missing_evaluations(self, user: UserContext) -> list[MissingEvaluation]:
        return [MissingEvaluation.model_validate(m) for m in self._request(user, "GET", "/api/evaluations/missing")]

    def send_evaluation_reminders(self, user: UserContext, items: list[MissingEvaluation],
                                  idempotency_key: str) -> dict:
        return self._request(user, "POST", "/api/evaluations/reminders", headers={"Idempotency-Key": idempotency_key},
                             json={"items": [{"interview_id": i.interview_id, "assessor_id": i.assessor_id}
                                             for i in items]})
