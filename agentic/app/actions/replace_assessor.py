"""Action: put another assessor on an interview (internal evaluator, CDC « affecter les évaluateurs »).

Checked in code, never left to the model: the new assessor must evaluate every criterion of the seat they take,
be free at that time (no other interview, no declared unavailability) and not already be on the panel.
"""

from collections.abc import Callable
from datetime import date

from app.actions.base import ActionSpec, PrepareResult
from app.core.exceptions import StaleDataError
from app.core.permissions import Role, UserContext
from app.guardrails.access import find_assessors_by_name, visible_interviews
from app.manager.draft import normalize
from app.orchestration.shortlist import fmt_dt
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingAction, PendingActionCard
from app.schemas.scheduling import (
    ACTIVE_INTERVIEW_STATUSES,
    ChangeKind,
    Interview,
    InterviewSnapshot,
    RescheduleChange,
)
from app.actions.stage7 import Stage7
from app.tools.backend_client import BackendClient, HttpBackendClient


def label_matches(text: str, label: str) -> bool:
    """Whole words: « A » matches « Candidat A » but not « Candidat B » (which also contains the letter a)."""
    words = set(normalize(text).split())
    return bool(words) and words <= set(normalize(label).split())


def match_interviews(text: str, interviews: list[Interview]) -> list[Interview]:
    """By interview id, else by candidate label (« Candidat A », « A »)."""
    wanted = normalize(text)
    exact = [i for i in interviews if normalize(i.interview_id) == wanted or normalize(i.candidate_label) == wanted]
    return exact or [i for i in interviews if label_matches(text, i.candidate_label)]


class ReplaceAssessor(ActionSpec):
    action_type = "replace_assessor"
    title = "Changer l'évaluateur d'un entretien"
    allowed_roles = {Role.internal_evaluator}
    required = ["candidate", "new_assessor", "reason"]
    slot_descriptions = {
        "candidate": "le candidat (ou l'entretien) concerné",
        "new_assessor": "le nom du nouvel évaluateur",
        "reason": "le motif du changement (il est tracé)",
    }

    def __init__(self, today: Callable[[], date] = date.today):
        self.today = today

    def clean(self, params: dict) -> tuple[dict, str | None]:
        params = dict(params)
        if params.get("reason"):
            params["reason"] = " ".join(str(params["reason"]).split())[:300]
        return params, None

    def _plan(self, params: dict, user: UserContext, backend: BackendClient
              ) -> tuple[PrepareResult | None, RescheduleChange | None]:
        """(refusal, None) or (None, the change)."""
        upcoming = [i for i in visible_interviews(user, backend)
                    if i.status in ACTIVE_INTERVIEW_STATUSES and i.start.date() >= self.today()]
        found = match_interviews(str(params["candidate"]), upcoming)
        if not found:
            return PrepareResult("not_found", f"Aucun entretien à venir ne correspond à « {params['candidate']} » "
                                              f"dans vos recrutements."), None
        if len(found) > 1:
            return PrepareResult("ambiguous", "Plusieurs entretiens correspondent : lequel ?",
                                 options=[f"{i.candidate_label} · {fmt_dt(i.start)}" for i in found]), None
        interview = found[0]
        assessors = {a.assessor_id: a for a in backend.get_assessors(user)}
        names = {aid: a.name for aid, a in assessors.items()}

        # the seat that changes hands
        seats = interview.assessors
        if params.get("current_assessor"):
            ids = {a.assessor_id for a in find_assessors_by_name(str(params["current_assessor"]), backend, user)}
            seats = [s for s in seats if s.assessor_id in ids]
            if not seats:
                return PrepareResult("not_found", f"« {params['current_assessor']} » n'est pas dans le jury de "
                                                  f"{interview.candidate_label}."), None
        if len(seats) > 1:
            return PrepareResult("ambiguous", "Le jury compte plusieurs évaluateurs : lequel remplacer ?",
                                 options=[names.get(s.assessor_id, s.assessor_id) for s in seats]), None
        seat = seats[0]

        # the new assessor
        candidates = find_assessors_by_name(str(params["new_assessor"]), backend, user)
        if not candidates:
            return PrepareResult("not_found", f"Aucun évaluateur ne s'appelle « {params['new_assessor']} »."), None
        if len(candidates) > 1:
            return PrepareResult("ambiguous", "Plusieurs évaluateurs correspondent : lequel ?",
                                 options=[a.name for a in candidates]), None
        new = candidates[0]
        if new.assessor_id == seat.assessor_id:
            return PrepareResult("invalid", f"{new.name} est déjà l'évaluateur de ce créneau."), None
        if any(s.assessor_id == new.assessor_id for s in interview.assessors):
            return PrepareResult("invalid", f"{new.name} fait déjà partie de ce jury."), None
        skills = {normalize(s) for s in new.skills}
        missing = [c for c in seat.criteria if normalize(c) not in skills]
        if missing:
            return PrepareResult("blocked", f"{new.name} n'évalue pas : {', '.join(missing)}."), None
        busy = [i for i in backend.get_interviews(user)
                if i.interview_id != interview.interview_id and i.status in ACTIVE_INTERVIEW_STATUSES
                and any(s.assessor_id == new.assessor_id for s in i.assessors)
                and i.start < interview.end and interview.start < i.end]
        if busy:
            return PrepareResult("blocked", f"{new.name} a déjà un entretien à {fmt_dt(busy[0].start)}."), None
        away = [u for u in backend.get_unavailability(user)
                if u.assessor_id == new.assessor_id and u.start < interview.end and interview.start < u.end]
        if away:
            return PrepareResult("blocked", f"{new.name} est indisponible sur ce créneau."), None

        before = [names.get(s.assessor_id, s.assessor_id) for s in interview.assessors]
        after = [new.name if s.assessor_id == seat.assessor_id else names.get(s.assessor_id, s.assessor_id)
                 for s in interview.assessors]
        change = RescheduleChange(
            interview_id=interview.interview_id, expected_version=interview.version,
            application_id=interview.application_id, candidate_label=interview.candidate_label,
            candidate_language=interview.candidate_language, candidate_confirmed=interview.candidate_confirmed,
            kind=ChangeKind.substitute, withdrawn_assessor_id=seat.assessor_id, substitute_assessor_id=new.assessor_id,
            before=InterviewSnapshot(start=interview.start, end=interview.end, assessor_names=before),
            after=InterviewSnapshot(start=interview.start, end=interview.end, assessor_names=after),
            explanation=f"{new.name} évalue {', '.join(seat.criteria)} et est libre à ce créneau.")
        return None, change

    @staticmethod
    def _signature(change: RescheduleChange) -> list:
        return [change.interview_id, change.expected_version, change.withdrawn_assessor_id,
                change.substitute_assessor_id]

    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        if isinstance(backend, HttpBackendClient):
            return Stage7(backend, user).replace(params)
        refusal, change = self._plan(params, user, backend)
        if refusal:
            return refusal
        old, new = change.before.assessor_names, change.after.assessor_names
        replaced = next(o for o, n in zip(old, new, strict=True) if o != n)
        substitute = next(n for o, n in zip(old, new, strict=True) if o != n)
        summary = f"{change.candidate_label} ({fmt_dt(change.before.start)}) : {replaced} remplacé(e) par {substitute}."
        card = PendingActionCard(
            action_id="", action_type=self.action_type,
            title=f"Changer d'évaluateur · {change.candidate_label}", summary=f"Motif : {params['reason']}",
            rows=[CardRow(label=change.candidate_label, before=f"{fmt_dt(change.before.start)} · {', '.join(old)}",
                          after=f"{fmt_dt(change.after.start)} · {', '.join(new)}", kind="substitute",
                          note=change.explanation)],
            effects=[f"{substitute} reçoit son affectation.", "Le candidat est informé du changement de jury.",
                     f"Le changement est tracé avec son motif ; {replaced} est libéré(e) de ce créneau."],
            warnings=["Le candidat avait confirmé ce créneau : l'heure ne change pas."]
            if change.candidate_confirmed else [],
            status=ActionStatus.draft, confirm_url="", cancel_url="")
        return PrepareResult("ready", summary, preview={**change.model_dump(mode="json"), "reason": params["reason"]},
                             card=card)

    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        if isinstance(backend, HttpBackendClient):
            return Stage7(backend, user).confirm(action)
        proposed = RescheduleChange.model_validate({k: v for k, v in action.preview.items() if k != "reason"})
        refusal, fresh = self._plan(action.params, user, backend)
        if refusal or self._signature(fresh) != self._signature(proposed):
            raise StaleDataError("L'entretien ou les disponibilités ont changé depuis la proposition.")
        result = backend.apply_interview_changes(user, [fresh], action.params["reason"], idempotency_key=action.id)
        card = ActionResultCard(action_id=action.id, action_type=self.action_type, status=ActionStatus.executed,
                                title="Évaluateur changé",
                                message=f"{fresh.candidate_label} : jury mis à jour "
                                        f"({', '.join(fresh.after.assessor_names)}).",
                                details=[fresh.explanation])
        return result, card
