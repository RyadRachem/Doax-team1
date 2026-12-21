"""Action: an assessor declares that they are unavailable (CDC: « un évaluateur opérationnel se désiste »).

The assessor only blocks their OWN time. They do not move anyone: the internal evaluator of each affected
recruitment is notified and then asks the assistant to reschedule (action reschedule_after_withdrawal).
"""

from collections.abc import Callable
from datetime import date

from app.actions.base import ActionSpec, PrepareResult
from app.actions.reschedule import clean_time_window, time_window
from app.core.exceptions import StaleDataError
from app.core.permissions import Role, UserContext
from app.guardrails.access import visible_interviews
from app.orchestration.shortlist import fmt_dt
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingAction, PendingActionCard
from app.schemas.scheduling import ACTIVE_INTERVIEW_STATUSES, Interview, Unavailability
from app.tools.backend_client import BackendClient


class DeclareUnavailability(ActionSpec):
    action_type = "declare_unavailability"
    title = "Déclarer une indisponibilité"
    allowed_roles = {Role.assessor}
    required = ["date", "reason"]
    slot_descriptions = {
        "date": "le jour où vous n'êtes pas disponible",
        "reason": "le motif (il est transmis à l'évaluateur interne)",
    }

    def __init__(self, today: Callable[[], date] = date.today):
        self.today = today

    def clean(self, params: dict) -> tuple[dict, str | None]:
        params, error = clean_time_window(params)
        if not error and params.get("date") and date.fromisoformat(params["date"]) < self.today():
            error = "Cette date est déjà passée."
        if params.get("reason"):
            params["reason"] = " ".join(str(params["reason"]).split())[:300]
        return params, error

    @staticmethod
    def _affected(params: dict, user: UserContext, backend: BackendClient) -> list[Interview]:
        start, end = time_window(params)
        mine = visible_interviews(user, backend)  # an assessor sees only their own interviews
        return sorted((i for i in mine if i.status in ACTIVE_INTERVIEW_STATUSES and i.start < end and start < i.end),
                      key=lambda i: i.start)

    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        start, end = time_window(params)
        affected = self._affected(params, user, backend)
        preview = {"start": start.isoformat(), "end": end.isoformat(), "reason": params["reason"],
                   "interviews": [[i.interview_id, i.version] for i in affected]}
        n = len(affected)
        summary = (f"Indisponibilité du {fmt_dt(start)} à {end:%H:%M} : {n} entretien(s) concerné(s)."
                   if n else f"Indisponibilité du {fmt_dt(start)} à {end:%H:%M} : aucun entretien concerné.")
        effects = ["Votre indisponibilité est enregistrée : aucun nouvel entretien ne vous sera proposé sur ce "
                   "créneau."]
        if n:
            effects.append(f"L'évaluateur interne est prévenu et reprogramme le(s) {n} entretien(s) ; vous ne "
                           f"modifiez rien vous-même.")
        card = PendingActionCard(
            action_id="", action_type=self.action_type, title=f"Indisponibilité · {fmt_dt(start)}–{end:%H:%M}",
            summary=f"Motif : {params['reason']}",
            rows=[CardRow(label=i.candidate_label, before=fmt_dt(i.start), kind="affected_interview",
                          note="à reprogrammer par l'évaluateur interne") for i in affected],
            effects=effects, status=ActionStatus.draft, confirm_url="", cancel_url="")
        return PrepareResult("ready", summary, preview=preview, card=card)

    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        fresh = self._affected(action.params, user, backend)
        if [[i.interview_id, i.version] for i in fresh] != action.preview["interviews"]:
            raise StaleDataError("Vos entretiens ont changé depuis la proposition.")
        start, end = time_window(action.params)
        block = Unavailability(assessor_id=user.user_id, start=start, end=end, reason=action.params["reason"])
        result = backend.declare_unavailability(user, block, [i.interview_id for i in fresh],
                                                idempotency_key=action.id)
        message = "Indisponibilité enregistrée."
        if fresh:
            message += f" L'évaluateur interne est prévenu pour {len(fresh)} entretien(s)."
        if result.get("unavailability_error"):
            # Real backend: the withdrawal went through, the calendar block did not. Say both.
            message = (f"Désistement enregistré pour {len(result.get('withdrawn_interviews', []))} entretien(s). "
                       f"Indisponibilité non enregistrée : {result['unavailability_error']}")
        card = ActionResultCard(action_id=action.id, action_type=self.action_type, status=ActionStatus.executed,
                                title="Indisponibilité déclarée", message=message,
                                details=[f"{i.candidate_label} : {fmt_dt(i.start)}" for i in fresh])
        return result, card
