"""The real Doxa backend over HTTP (branch backendfadoua, routes without a global /api prefix).

Every call carries the signed-in user's own Bearer token, so the backend enforces roles and scope.
The backend speaks in UTC-aware timestamps; the agent works in Africa/Algiers local time without a
time zone. Conversion happens only here.

Where the backend has no route yet, the method raises BackendUnavailableError with a clear message
instead of inventing data. See docs/backend-integration.md for the full mapping and what is pending.
"""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from app.core.exceptions import (
    AuthenticationError,
    BackendUnavailableError,
    InvalidStateError,
    NotFoundError,
    PermissionDeniedError,
    StaleDataError,
)
from app.core.permissions import Role, UserContext
from app.manager.draft import normalize
from app.schemas.recruitment import (
    HRBriefing,
    HRReview,
    RecruitmentDraft,
    SkillCategory,
    SkillRequirement,
    SubmittedRequest,
)
from app.schemas.scheduling import (
    Application,
    Assessor,
    AssessorSeat,
    CandidatePreference,
    Interview,
    InterviewTemplate,
    MissingEvaluation,
    RescheduleChange,
    ShortlistedCandidate,
    Unavailability,
)

ZONE = ZoneInfo("Africa/Algiers")
PAGE_SIZE = 100
MAX_ROWS = 2000  # a runaway pagination must not loop forever

# Backend interview statuses -> the agent's simpler vocabulary (see app/schemas/scheduling.py).
STATUS_FROM_BACKEND = {
    "proposed": "proposed",
    "invited": "scheduled",
    "confirmed": "scheduled",
    "held": "completed",
    "evaluated": "completed",
    "to_reschedule": "needs_rescheduling",
    "cancelled": "cancelled",
}
TYPE_FROM_BACKEND = {"technical": "technique", "hr": "rh", "situational": "situationnel", "manager": "manager"}
TYPE_TO_BACKEND = {
    "technique": "technical", "technical": "technical", "rh": "hr", "hr": "hr",
    "situationnel": "situational", "situational": "situational", "mise en situation": "situational",
    "manager": "manager",
}
CATEGORY_FROM_BACKEND = {"must": SkillCategory.must_have, "learnable": SkillCategory.learnable,
                         "nice": SkillCategory.nice_to_have}
REASON_LABELS = {"departure": "Départ", "new_position": "Création de poste", "workload": "Surcroît d'activité",
                 "new_initiative": "Nouveau projet"}
ISSUE_LABELS = {
    "title": "l'intitulé du poste", "reason": "le motif", "responsibilities": "les missions",
    "location": "le lieu", "position_allocation": "la répartition des postes par ville",
    "headcount": "le nombre de postes", "start_date": "une date de démarrage exacte (AAAA-MM-JJ)",
    "skill_name": "le nom d'une compétence", "duplicate_skill": "une compétence en double",
    "skill_category": "la priorité de chaque compétence", "too_many_skills": "moins de compétences",
    "must_have_skill": "au moins une compétence indispensable",
}
# 409 codes that mean "your request is refused as it is", not "the data moved since the preview".
NOT_STALE_409 = {"overlaps_interview", "unavailability_overlap", "availability_overlap", "nothing_to_remind",
                 "already_done", "already_resolved", "already_exists", "assignment_exists",
                 "idempotency_in_progress", "grid_required", "interview_past", "interview_not_in_future",
                 "wrong_stage", "invalid_status"}
# Backend application status -> the agent's words (new and in_review are the agent's names).
APPLICATION_STATUS = {"received": "new", "screening": "in_review"}
DECISION_ROUTES = {"shortlisted": "shortlist", "rejected": "reject"}
SHORTLIST_STAGE = 6
# Calendar reads: the backend refuses ranges over 62 days (proposals.MAX_RANGE_DAYS); planning looks 2 weeks out.
CALENDAR_DAYS = 56
# GET /evaluation/assessors lists each assessor's declared availability for the next 14 days only, and the
# backend accepts an interview only inside one declared window. Outside them (and beyond) counts as busy.
AVAILABILITY_DAYS = 14
OUTSIDE_AVAILABILITY = "hors disponibilités déclarées"
LOCATION_TBD = "À confirmer"


def local_naive(value: str) -> datetime:
    """Backend timestamp (aware) -> local Algiers time without zone, as the agent's models expect."""
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise BackendUnavailableError("Le backend a renvoyé une heure sans fuseau horaire.")
    return dt.astimezone(ZONE).replace(tzinfo=None)


def aware(dt: datetime) -> str:
    """Agent time (naive = Algiers) -> ISO timestamp with offset, as the backend requires."""
    return (dt if dt.tzinfo else dt.replace(tzinfo=ZONE)).isoformat()


def content_sha256(messages: list[dict]) -> str:
    """Same canonical hash as backend app/services/messages.py:compute_content_sha256."""
    payload = [{"candidate_id": m["candidate_id"], "subject": m["subject"], "body": m["body"]}
               for m in sorted(messages, key=lambda m: m["candidate_id"])]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def approval(user: UserContext, pending_action_id: str, messages: list[dict]) -> dict:
    """The proof the backend checks before sending: who approved which exact text, and when."""
    return {"pending_action_id": pending_action_id, "approved_by": user.user_id,
            "approved_at": datetime.now(UTC).isoformat(), "content_sha256": content_sha256(messages)}


def _label(candidate: dict) -> str:
    return candidate.get("full_name") or candidate["id"]


class HttpBackendClient:
    """Real backend over HTTP, with the user's own token so the backend enforces permissions."""

    # The backend reminds every assessor still missing on an interview, not one chosen assessor.
    reminds_whole_interview = True
    # Shortlist / reject: only at stage 6, from an application already in review (received ones are sorted
    # first), and a shortlisted application must be reopened before it can be rejected.
    decision_stage = SHORTLIST_STAGE
    decidable_from = {"shortlisted": {"in_review"}, "rejected": {"in_review"}}

    def __init__(self, base_url: str, timeout: float = 10, transport: httpx.BaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._transport = transport  # tests only

    # ---- transport ----

    def _request(self, user: UserContext, method: str, path: str, headers: dict | None = None,
                 **kwargs) -> dict | list:
        if not user.token:
            raise PermissionDeniedError("Bearer token required.")
        # X-AI-Assisted marks the backend audit log and message records (an indicator, never a permission).
        all_headers = {"Authorization": f"Bearer {user.token}", "X-AI-Assisted": "true", **(headers or {})}
        try:
            with httpx.Client(trust_env=False, follow_redirects=False, transport=self._transport) as client:
                response = client.request(method, f"{self.base_url}{path}", headers=all_headers,
                                          timeout=self.timeout, **kwargs)
        except httpx.HTTPError as exc:
            raise BackendUnavailableError(f"Backend injoignable : {exc.__class__.__name__}") from exc
        if response.status_code == 204:
            return {}
        if response.status_code >= 400:
            raise self._error(response)
        return response.json()

    @staticmethod
    def _error(response: httpx.Response) -> Exception:
        try:
            body = response.json()
        except ValueError:
            body = {}
        body = body if isinstance(body, dict) else {}
        code, message = str(body.get("code") or ""), str(body.get("message") or "").strip()
        details = body.get("details") if isinstance(body.get("details"), list) else []
        codes = sorted({str(d.get("code")) for d in details if isinstance(d, dict) and d.get("code")})
        status = response.status_code
        if status == 401:
            return AuthenticationError("Session backend invalide ou expirée.")
        if status == 403:
            return PermissionDeniedError("Accès refusé par le backend" + (f" : {message}" if message else "."))
        if status == 404:
            return NotFoundError("Ressource introuvable.")
        if status == 409:
            if code in NOT_STALE_409:
                return InvalidStateError(message or "Opération refusée par le backend.")
            return StaleDataError("Les données ont changé entre-temps" + (f" ({message})." if message else "."))
        if status == 422:
            text = message or "Requête refusée par le backend."
            return InvalidStateError(text + (f" [{', '.join(codes)}]" if codes else ""))
        if status == 429:
            return BackendUnavailableError("Trop de requêtes vers le backend. Réessayez dans une minute.")
        return BackendUnavailableError(f"Erreur backend ({status}).")

    def _pages(self, user: UserContext, path: str, params: dict | None = None) -> list[dict]:
        rows, seen, page = [], set(), 1
        while True:
            data = self._request(user, "GET", path, params={**(params or {}), "page": page,
                                                            "page_size": PAGE_SIZE})
            for item in data["items"]:
                key = item.get("id")
                if key is not None and key in seen:
                    raise StaleDataError("La liste a changé pendant la lecture.")
                seen.add(key)
                rows.append(item)
            if len(rows) >= data["total"] or not data["items"]:
                return rows
            if len(rows) >= MAX_ROWS:
                raise BackendUnavailableError("Liste trop longue : affinez la recherche.")
            page += 1

    # ---- hiring requests (manager, HR) ----

    def _requests(self, user: UserContext, **params) -> list[dict]:
        try:
            return self._pages(user, "/requests", params or None)
        except PermissionDeniedError:
            return []  # roles without access to requests (assessor) simply see none

    def get_existing_requests(self, user: UserContext) -> list[dict]:
        return [dict(request_id=r["id"], job_title=r["title"] or "", department=None, status=r["status"],
                     created_at=(r.get("created_at") or "")[:10], skills=[s["name"] for s in r["skills"]])
                for r in self._requests(user)]

    def get_recruitments(self, user: UserContext) -> list[dict]:
        """A backend request, once approved, is what the agent calls a recruitment (same id)."""
        return [dict(recruitment_id=r["id"], request_id=r["id"], job_title=r["title"] or r["id"],
                     department=None, status="open" if r["status"] == "approved" else r["status"],
                     stage=r.get("stage"), filled=None, days_to_fill=None)
                for r in self._requests(user)]

    @staticmethod
    def _labelled(draft) -> dict:
        data = draft.model_dump(mode="json")
        data["reason"] = REASON_LABELS.get(data.get("reason") or "", data.get("reason"))
        return data

    @classmethod
    def _preview(cls, draft):
        from app.roles.preview import preview_request  # local import: roles imports manager modules

        return preview_request(cls._labelled(draft))

    def _editable(self, user: UserContext, request_id: str) -> dict:
        current = self._request(user, "GET", f"/requests/{request_id}")
        if current["status"] not in ("draft", "returned"):
            raise InvalidStateError("Cette demande a déjà été envoyée à la DRH : elle ne peut plus être modifiée ici.")
        return current

    def save_request_draft(self, user: UserContext, draft, request_id: str | None) -> dict:
        """Create or update this conversation's backend draft: no completeness check, no submission, no e-mail."""
        from app.roles.preview import draft_payload

        payload = draft_payload(self._labelled(draft))
        if request_id:
            current = self._editable(user, request_id)
            return self._request(user, "PATCH", f"/requests/{request_id}", json={**payload, "version": current["version"]})
        return self._request(user, "POST", "/requests", json=payload)

    def create_or_update_request(self, user: UserContext, draft, request_id: str | None) -> dict:
        """The complete request as a backend draft, ready to submit (the conversation's own request if known)."""
        from app.roles.preview import preview_request  # local import: roles imports manager modules

        labelled = self._labelled(draft)
        if not (labelled.get("reason") or "").strip():
            labelled["reason"] = "À préciser avec la DRH"  # listed for HR in the additional information
        preview = preview_request(labelled)
        if preview.issues:
            raise InvalidStateError("Avant l'envoi, précisez encore : "
                                    + ", ".join(ISSUE_LABELS.get(i, i) for i in preview.issues) + ".")
        payload = preview.payload
        if request_id:
            current = self._editable(user, request_id)
            return self._request(user, "PATCH", f"/requests/{request_id}", json={**payload, "version": current["version"]})
        # POST /requests has no idempotency key: reusing our own unsent draft with the same title keeps a retry
        # from leaving a second draft behind.
        existing = [r for r in self._requests(user, status="draft")
                    if r["manager"]["id"] == user.user_id and normalize(r["title"] or "") == normalize(payload["title"])]
        if existing:
            return self._request(user, "PATCH", f"/requests/{existing[0]['id']}",
                                 json={**payload, "version": existing[0]["version"]})
        return self._request(user, "POST", "/requests", json=payload)

    def submit_request(self, user: UserContext, row: dict) -> str:
        submitted = self._request(user, "POST", f"/requests/{row['id']}/submit", json={"version": row["version"]})
        return submitted["id"]

    def submission_issues(self, draft) -> list[str]:
        """Keys of what the backend would still refuse in this draft (same check as submit_hiring_request)."""
        return list(self._preview(draft).issues)

    def submit_hiring_request(self, user: UserContext, request: SubmittedRequest) -> str:
        """Create (or reuse) the backend draft, then submit it at its version."""
        row = self.create_or_update_request(user, request.draft, request.request_id or None)
        return self.submit_request(user, row)

    @staticmethod
    def _submitted(row: dict) -> SubmittedRequest:
        positions = row.get("positions") or []
        draft = RecruitmentDraft(
            job_title=row["title"],
            headcount=sum(p["count"] or 0 for p in positions) or None,
            location=", ".join(p["location"] for p in positions if p["location"]) or None,
            start_date=row["start_date"],
            responsibilities=[x.strip() for x in (row["responsibilities"] or "").splitlines() if x.strip()],
            skills=[SkillRequirement(name=s["name"], category=CATEGORY_FROM_BACKEND.get(s["category"]))
                    for s in row["skills"]],
        )
        summary = f"Motif : {row['reason']}" if row.get("reason") else ""
        return SubmittedRequest(request_id=row["id"], manager_id=row["manager"]["id"], conversation_id="",
                                draft=draft, review=HRReview(complete=row["status"] != "draft", summary=summary),
                                briefing=HRBriefing(), status=row["status"], submitted_at=row["updated_at"])

    def get_hiring_request(self, user: UserContext, request_id: str) -> SubmittedRequest:
        return self._submitted(self._request(user, "GET", f"/requests/{request_id}"))

    def list_hiring_requests(self, user: UserContext) -> list[SubmittedRequest]:
        return [self._submitted(r) for r in self._requests(user) if r["status"] != "draft"]

    # ---- scheduling: reads ----

    def get_assignments(self, user: UserContext) -> set[str]:
        """The backend already scopes /requests to the user's active assignments."""
        return {r["recruitment_id"] for r in self.get_recruitments(user)}

    def get_assessors(self, user: UserContext) -> list[Assessor]:
        if user.role != Role.internal_evaluator:
            return []  # the assessor directory is internal-evaluator only in the backend
        return [Assessor(assessor_id=a["id"], name=a["full_name"], skills=[s["label"] for s in a["skills"]])
                for a in self._pages(user, "/evaluation/assessors")]

    @staticmethod
    def interview(iv: dict) -> Interview:
        seats: dict[str, list[str]] = {}
        for a in iv["assessors"]:
            if a["status"] == "active":
                seats.setdefault(a["assessor_id"], []).append(a["skill_label"])
        return Interview(
            interview_id=iv["id"], recruitment_id=iv["request_id"], application_id=iv["application_id"],
            candidate_label=_label(iv["candidate"]), candidate_language=iv.get("email_language") or "fr",
            start=local_naive(iv["starts_at"]), end=local_naive(iv["ends_at"]),
            type=TYPE_FROM_BACKEND.get(iv["type"], iv["type"]),
            assessors=[AssessorSeat(assessor_id=k, criteria=v) for k, v in seats.items()],
            status=STATUS_FROM_BACKEND.get(iv["status"], iv["status"]),
            candidate_confirmed=bool(iv.get("confirmed_at")), version=iv["version"])

    def get_interviews(self, user: UserContext) -> list[Interview]:
        if user.role == Role.internal_evaluator:
            return [self.interview(iv) for iv in self._pages(user, "/evaluation/interviews")]
        if user.role == Role.assessor:
            # The assessor's own list has no application, request or version: only what they may see.
            return [Interview(
                interview_id=iv["id"], recruitment_id="", application_id="",
                candidate_label=iv["candidate_name"] or iv["id"],
                start=local_naive(iv["starts_at"]), end=local_naive(iv["ends_at"]),
                type=TYPE_FROM_BACKEND.get(iv["type"], iv["type"]),
                assessors=[AssessorSeat(assessor_id=user.user_id, criteria=[s["label"] for s in iv["my_skills"]])],
                status=STATUS_FROM_BACKEND.get(iv["status"], iv["status"]))
                for iv in self._pages(user, "/assessor/interviews", {"when": "upcoming"})]
        return []  # recruiters, managers and HR have no interview route in the backend

    def get_unavailability(self, user: UserContext) -> list[Unavailability]:
        now = datetime.now(UTC)
        window = {"from": now.isoformat(), "to": (now + timedelta(days=CALENDAR_DAYS)).isoformat()}
        if user.role == Role.assessor:
            events = self._request(user, "GET", "/assessor/calendar", params=window)
            return [Unavailability(assessor_id=user.user_id, start=local_naive(e["start"]),
                                   end=local_naive(e["end"]), reason=e.get("title"))
                    for e in events if e["type"] == "unavailability"]
        if user.role != Role.internal_evaluator:
            return []
        # Busy blocks (interviews and declared unavailability alike): treating both as busy is safe.
        out = []
        for row in self._pages(user, "/evaluation/assessors"):
            for block in self._request(user, "GET", f"/evaluator/assessors/{row['id']}/calendar", params=window):
                out.append(Unavailability(assessor_id=row["id"], start=local_naive(block["start"]),
                                          end=local_naive(block["end"]), reason=block.get("status")))
            out += self.outside_availability(row["id"], row.get("availabilities") or [], now)
        return out

    @staticmethod
    def outside_availability(assessor_id: str, windows: list[dict], now: datetime) -> list[Unavailability]:
        """Every working day of the planning horizon, minus the windows the assessor declared, as busy time.

        The backend only books an assessor inside a declared window, so the planner must not offer anything
        else. Days past the 14 days the backend lists are fully busy: unknown is not free."""
        from app.scheduling.availability import WORK_END, WORK_START
        free = sorted((local_naive(w["starts_at"]), local_naive(w["ends_at"])) for w in windows)
        today = now.astimezone(ZONE).date()
        out = []
        for offset in range(CALENDAR_DAYS + 1):
            day = today + timedelta(days=offset)
            cursor, end = datetime.combine(day, WORK_START), datetime.combine(day, WORK_END)
            if offset <= AVAILABILITY_DAYS:
                for start, stop in free:
                    if stop <= cursor or start >= end:
                        continue
                    if start > cursor:
                        out.append(Unavailability(assessor_id=assessor_id, start=cursor, end=start,
                                                  reason=OUTSIDE_AVAILABILITY))
                    cursor = max(cursor, stop)
            if cursor < end:
                out.append(Unavailability(assessor_id=assessor_id, start=cursor, end=end,
                                          reason=OUTSIDE_AVAILABILITY))
        return out

    def get_candidate_preferences(self, user: UserContext) -> dict[str, CandidatePreference]:
        return {}  # no backend data: candidates state preferences through their reschedule link

    def get_closed_days(self, user: UserContext) -> set:
        return set()  # the backend enforces working days and hours itself when an interview is created

    def get_past_evaluations(self, user: UserContext) -> dict[str, dict[str, int]]:
        return {}

    def apply_interview_changes(self, user: UserContext, changes: list[RescheduleChange], reason: str,
                                idempotency_key: str) -> dict:
        raise BackendUnavailableError("Avec le backend, les replanifications passent par Stage7 "
                                      "(/evaluation/replanning/apply).")

    # ---- shortlist scheduling ----

    def _dashboard(self, user: UserContext) -> dict:
        return self._request(user, "GET", "/evaluation/dashboard")

    def get_shortlist(self, user: UserContext, recruitment_id: str) -> list[ShortlistedCandidate]:
        """Shortlisted applications of this recruitment that have no interview yet."""
        out = []
        for a in self._dashboard(user)["to_schedule"]:
            if a["request_id"] != recruitment_id:
                continue
            language = a.get("cv_language") if a.get("cv_language") in ("fr", "en") else a.get("email_language")
            out.append(ShortlistedCandidate(application_id=a["id"], candidate_label=_label(a["candidate"]),
                                            language=language or "fr", rank=len(out) + 1))
        return out

    def _skills(self, user: UserContext) -> dict[str, dict]:
        return {normalize(s["label"]): s for s in self._request(user, "GET", "/evaluation/skills")}

    def get_interview_template(self, user: UserContext, recruitment_id: str) -> InterviewTemplate:
        """Criteria = the recruitment's evaluation grid, matched to the assessor skill catalogue."""
        try:
            grid = self._request(user, "GET", f"/requests/{recruitment_id}/grid")
        except NotFoundError as exc:
            raise InvalidStateError("Grille d'évaluation introuvable pour ce recrutement.") from exc
        catalogue = self._skills(user)
        criteria, unknown = [], []
        for c in grid["criteria"]:
            name = c.get("skill") or c["label"]
            skill = catalogue.get(normalize(name))
            (criteria.append(skill["label"]) if skill else unknown.append(name))
        if unknown:
            raise InvalidStateError("Critères de la grille sans compétence d'évaluateur correspondante : "
                                    + ", ".join(unknown) + ". Ajoutez-les au catalogue des compétences.")
        title = next((r["job_title"] for r in self.get_recruitments(user) if r["recruitment_id"] == recruitment_id),
                     recruitment_id)
        return InterviewTemplate(recruitment_id=recruitment_id, job_title=title,
                                 criteria=list(dict.fromkeys(criteria)))

    def create_interviews(self, user: UserContext, interviews: list[Interview], idempotency_key: str) -> dict:
        """One backend call per interview, each with its own idempotency key derived from the run.

        A retry after a partial failure replays the interviews already created (same key, same
        stored answer) and creates only the missing ones. The backend invites the candidate itself.
        """
        catalogue = self._skills(user)
        created = {}
        for iv in interviews:
            assignments = []
            for seat in iv.assessors:
                for criterion in seat.criteria:
                    skill = catalogue.get(normalize(criterion))
                    if skill is None:
                        raise InvalidStateError(f"Compétence inconnue du backend : {criterion}.")
                    assignments.append({"skill_id": skill["id"], "assessor_id": seat.assessor_id})
            body = {"type": TYPE_TO_BACKEND.get(normalize(iv.type), "technical"),
                    "duration_minutes": int((iv.end - iv.start).total_seconds() // 60),
                    "location": LOCATION_TBD, "starts_at": aware(iv.start), "assignments": assignments}
            row = self._request(user, "POST", f"/evaluation/applications/{iv.application_id}/interviews",
                                headers={"Idempotency-Key": f"{idempotency_key}:{iv.application_id}"}, json=body)
            created[iv.application_id] = row["id"]
        return {"created": created, "notifications_sent": len(created)}

    # ---- candidate e-mails ----

    def send_candidate_messages(self, user: UserContext, messages: list[dict], idempotency_key: str) -> dict:
        raise BackendUnavailableError("Le backend n'envoie que des e-mails liés à un entretien, approuvés "
                                      "depuis une carte de replanification. Messages libres : en attente.")

    def send_approved_messages(self, user: UserContext, messages: list[dict], pending_action_id: str) -> list:
        """E-mails that change no slot (clarification, availability request), exactly as approved."""
        return self._request(user, "POST", "/evaluation/candidate-messages",
                             headers={"Idempotency-Key": pending_action_id},
                             json={"approval": approval(user, pending_action_id, messages), "messages": messages})

    # ---- assessor unavailability ----

    def declare_unavailability(self, user: UserContext, block: Unavailability, interview_ids: list[str],
                               idempotency_key: str) -> dict:
        """Withdraw from the interviews in the period first (the backend refuses an unavailability that
        overlaps a booked interview), then record the unavailability."""
        period = {"starts_at": aware(block.start), "ends_at": aware(block.end)}
        withdrawn = []
        if interview_ids:
            out = self._request(user, "POST", "/assessor/withdrawals",
                                json={**period, "reason": block.reason or "Indisponibilité"})
            withdrawn = out["withdrawn_interviews"]
        try:
            event = self._request(user, "POST", "/assessor/unavailabilities", json={**period, "reason": block.reason})
        except (InvalidStateError, StaleDataError) as exc:
            if not withdrawn:
                raise
            # The withdrawal is committed: report it, never hide it behind the second failure.
            return {"withdrawn_interviews": withdrawn, "unavailability_error": exc.message}
        return {"withdrawn_interviews": withdrawn, "unavailability_id": event["id"]}

    # ---- applications (recruiter, stages 5 and 6) ----

    @staticmethod
    def application(item: dict, recruitment_id: str) -> Application:
        """A row of GET /requests/{id}/applications. No contact details reach the agent."""
        return Application(application_id=item["id"], recruitment_id=recruitment_id,
                           candidate_label=item.get("candidate_name") or item["candidate_id"],
                           status=APPLICATION_STATUS.get(item["status"], item["status"]),
                           skills=list(item.get("skills") or []), version=item["version"])

    def get_applications(self, user: UserContext, recruitment_id: str) -> list[Application]:
        if user.role != Role.recruiter:
            return []  # the decision tools are the recruiter's
        rows = self._pages(user, f"/requests/{recruitment_id}/applications")
        return sorted((self.application(r, recruitment_id) for r in rows), key=lambda a: a.application_id)

    def decide_application(self, user: UserContext, application_id: str, decision: str, reason: str,
                           expected_version: int, idempotency_key: str) -> dict:
        """POST /applications/{id}/shortlist | reject at the version the user saw.

        The route has no idempotency key; the version plays that role. A retry after a lost response gets
        409 stale_version: if the application already has the requested status, that retry succeeded."""
        if decision not in DECISION_ROUTES:
            raise InvalidStateError("Décision inconnue.")
        try:
            out = self._request(user, "POST", f"/applications/{application_id}/{DECISION_ROUTES[decision]}",
                                json={"version": expected_version, "justification": reason},
                                headers={"Idempotency-Key": idempotency_key})  # audit operation key
        except StaleDataError:
            current = self._request(user, "GET", f"/applications/{application_id}")
            if current["status"] != decision or (current.get("decision_reason") or "") != reason:
                raise
            out = current
        return {"application_id": out["id"], "after": out["status"], "version": out["version"],
                "reason": out.get("decision_reason"), "decided_at": out.get("decided_at"),
                "idempotency_key": idempotency_key}

    # ---- evaluation forms ----

    def get_missing_evaluations(self, user: UserContext) -> list[MissingEvaluation]:
        if user.role != Role.internal_evaluator:
            return []
        out = []
        for pending in self._dashboard(user)["pending_evaluations"]:
            iv = pending["interview"]
            for person in pending["missing_assessors"]:
                criteria = [a["skill_label"] for a in iv["assessors"]
                            if a["assessor_id"] == person["id"] and a["status"] == "active"]
                out.append(MissingEvaluation(interview_id=iv["id"], recruitment_id=iv["request_id"],
                                             candidate_label=_label(iv["candidate"]), assessor_id=person["id"],
                                             criteria=criteria, ended_at=local_naive(iv["ends_at"])))
        return out

    def send_evaluation_reminders(self, user: UserContext, items: list[MissingEvaluation],
                                  idempotency_key: str) -> dict:
        emails = 0
        for interview_id in sorted({i.interview_id for i in items}):
            out = self._request(user, "POST", f"/evaluation/interviews/{interview_id}/remind",
                                headers={"Idempotency-Key": f"{idempotency_key}:{interview_id}"})
            emails += out["reminded"]
        return {"reminded": sorted({i.assessor_id for i in items}), "emails": emails}
