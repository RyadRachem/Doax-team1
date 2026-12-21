"""Action: reschedule the interviews of an assessor who withdraws (CDC example for the action chatbot)."""

from datetime import date, datetime, time

from app.actions.base import ActionSpec, PrepareResult
from app.actions.candidate_magic_link import draft
from app.core.exceptions import StaleDataError
from app.core.permissions import Role, UserContext
from app.guardrails.access import find_assessors_by_name
from app.scheduling.rescheduler import plan_withdrawal
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingAction, PendingActionCard
from app.schemas.scheduling import ChangeKind, InterviewSnapshot, ReschedulePlan
from app.tools.backend_client import BackendClient, HttpBackendClient
from app.actions.stage7 import Stage7, ZONE, envelope
from app.actions.schedule_delivery import notify_after_change

_DAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
_KIND_LABELS = {
    ChangeKind.substitute: "Remplaçant, même créneau",
    ChangeKind.new_slot: "Nouveau créneau",
    ChangeKind.needs_candidate_input: "À reprogrammer avec le candidat",
}


def clean_time_window(params: dict) -> tuple[dict, str | None]:
    """date (AAAA-MM-JJ) + start_time / end_time (HH:MM, whole working day by default)."""
    params = dict(params)
    if str(params.get("date","")).casefold() in {"today","aujourd'hui","aujourd’hui"}:
        params["date"] = datetime.now(ZONE).date().isoformat()
    params.setdefault("start_time", "09:00")
    params.setdefault("end_time", "17:00")
    try:
        day = date.fromisoformat(str(params["date"])) if params.get("date") else None
        start = time.fromisoformat(str(params["start_time"]))
        end = time.fromisoformat(str(params["end_time"]))
    except ValueError:
        return params, "Date ou heure illisible : utilisez AAAA-MM-JJ et HH:MM."
    if end <= start:
        return params, "L'heure de fin doit être après l'heure de début."
    if day:
        params["date"] = day.isoformat()
    params["start_time"], params["end_time"] = start.strftime("%H:%M"), end.strftime("%H:%M")
    return params, None


def time_window(params: dict) -> tuple[datetime, datetime]:
    day = date.fromisoformat(params["date"])
    return (datetime.combine(day, time.fromisoformat(params["start_time"])),
            datetime.combine(day, time.fromisoformat(params["end_time"])))


def fmt_slot(snapshot: InterviewSnapshot) -> str:
    s = snapshot.start
    return f"{_DAYS[s.weekday()]} {s:%Y-%m-%d %H:%M} · {', '.join(snapshot.assessor_names)}"


class RescheduleAfterWithdrawal(ActionSpec):
    action_type = "reschedule_after_withdrawal"
    title = "Reprogrammer après un désistement"
    # Spec rule R12: the internal evaluator or the recruiter of the recruitment can launch it.
    allowed_roles = {Role.internal_evaluator, Role.recruiter}
    required = ["assessor", "date", "reason"]
    slot_descriptions = {
        "assessor": "le nom de l'évaluateur qui se désiste",
        "date": "le jour concerné",
        "reason": "le motif du désistement (obligatoire, il est tracé)",
    }

    def clean(self, params: dict) -> tuple[dict, str | None]:
        return clean_time_window(params)

    def _plan(self, params: dict, user: UserContext, backend: BackendClient):
        matches = find_assessors_by_name(params["assessor"], backend, user)
        if len(matches) != 1:
            return matches, None
        day = date.fromisoformat(params["date"])
        plan = plan_withdrawal(
            assessor=matches[0],
            window_start=datetime.combine(day, time.fromisoformat(params["start_time"])),
            window_end=datetime.combine(day, time.fromisoformat(params["end_time"])),
            reason=params["reason"],
            interviews=backend.get_interviews(user),
            assessors=backend.get_assessors(user),
            unavailability=backend.get_unavailability(user),
            preferences=backend.get_candidate_preferences(user),
            allowed_recruitments=backend.get_assignments(user),  # only the user's recruitments (R8, R13)
        )
        return matches, plan

    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        if isinstance(backend,HttpBackendClient):
            return Stage7(backend,user).withdrawal(params)
        matches, plan = self._plan(params, user, backend)
        if not matches:
            return PrepareResult("not_found", f"Aucun évaluateur ne s'appelle « {params['assessor']} ».")
        if plan is None:
            return PrepareResult("ambiguous", "Plusieurs évaluateurs correspondent : lequel ?",
                                 options=[a.name for a in matches])
        if not plan.changes:
            return PrepareResult(
                "nothing_to_do", f"{plan.assessor_name} n'a aucun entretien dans ce créneau sur vos recrutements.")
        card = self._card(plan)
        messages = self._messages(plan,backend,user,False)
        card.effects.extend(m["subject"]+"\n"+m["body"] for m in messages)
        card.warnings.append("Démo · vérifier le lieu et les consignes de préparation avant envoi.")
        return PrepareResult("ready", self._summary(plan), preview=plan.model_dump(mode="json"),card=card)

    @staticmethod
    def _messages(plan,backend,user,send):
        interviews = {i.interview_id:i for i in backend.get_interviews(user)}
        grouped, sections = {}, {}
        for change in plan.changes:
            kind = {"substitute":"replace","new_slot":"reschedule"}.get(change.kind.value,"ask")
            message = draft(interviews[change.interview_id],kind,change.after.start if change.after else None,send=send,section=True)
            key = change.application_id
            if key in grouped and grouped[key]["language"] != message["language"]:
                raise StaleDataError("Langues incohérentes pour le même destinataire.")
            grouped.setdefault(key,message)
            sections.setdefault(key,[]).append(message["body"])
        for key,message in grouped.items():
            message["body"] = envelope(message["name"],message["language"],sections[key])
            if len(sections[key]) > 1:
                # Each block contains its own interview-scoped links.
                message.pop("confirm_url",None)
                message.pop("reschedule_url",None)
        return list(grouped.values())

    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        if isinstance(backend,HttpBackendClient):
            return Stage7(backend,user).confirm(action)
        proposed = ReschedulePlan.model_validate(action.preview)
        _, fresh = self._plan(action.params, user, backend)
        # Re-plan with fresh data: if anything moved meanwhile, the user must see the new proposal first.
        if fresh is None or fresh.signature() != proposed.signature():
            raise StaleDataError("Le planning a changé depuis la proposition.")
        drafts = self._messages(fresh,backend,user,False)
        if not action.card or action.card.effects[-len(drafts):] != [m["subject"]+"\n"+m["body"] for m in drafts]:
            raise StaleDataError("Le contenu des messages a changé.")
        messages = self._messages(fresh,backend,user,True)
        result = backend.apply_interview_changes(user, fresh.changes, fresh.reason, idempotency_key=action.id)
        email_res, delivery, notice = notify_after_change(backend,user,messages,f"{action.id}:emails")
        result = {**result, "delivery":delivery, "email":email_res}
        details = [f"{c.candidate_label} : {_KIND_LABELS[c.kind].lower()}" for c in fresh.changes]
        card = ActionResultCard(
            action_id=action.id, action_type=self.action_type, status=ActionStatus.executed,
            title="Entretiens reprogrammés",
            message=f"{len(fresh.changes)} entretien(s) traité(s). {notice}",
            details=details)
        return result, card

    # ---- presentation ----

    @staticmethod
    def _summary(plan: ReschedulePlan) -> str:
        counts = {k: sum(1 for c in plan.changes if c.kind == k) for k in ChangeKind}
        parts = []
        if counts[ChangeKind.substitute]:
            parts.append(f"{counts[ChangeKind.substitute]} avec un remplaçant au même créneau")
        if counts[ChangeKind.new_slot]:
            parts.append(f"{counts[ChangeKind.new_slot]} déplacé(s)")
        if counts[ChangeKind.needs_candidate_input]:
            parts.append(f"{counts[ChangeKind.needs_candidate_input]} à reprogrammer avec le candidat")
        return (f"{len(plan.changes)} entretien(s) de {plan.assessor_name} concerné(s) : " + ", ".join(parts) + ".")

    def _card(self, plan: ReschedulePlan) -> PendingActionCard:
        rows, warnings = [], []
        for c in plan.changes:
            status = "confirmé" if c.candidate_confirmed else "non confirmé"
            rows.append(CardRow(label=f"{c.candidate_label} ({status})", before=fmt_slot(c.before),
                                after=fmt_slot(c.after) if c.after else None, kind=c.kind.value,
                                note=c.explanation))
            if c.kind == ChangeKind.new_slot and c.candidate_confirmed:
                warnings.append(f"{c.candidate_label} avait confirmé son créneau : il devra confirmer le nouveau.")
            if c.kind == ChangeKind.needs_candidate_input:
                warnings.append(f"{c.candidate_label} : aucune solution trouvée, il sera invité à proposer "
                                f"ses disponibilités.")
        candidates = len({c.application_id for c in plan.changes})
        effects = ["Les anciens créneaux sont libérés.",
                   f"{candidates} candidat(s) reçoivent un seul message chacun.",
                   f"Le désistement de {plan.assessor_name} est tracé avec son motif."]
        if any(c.kind == ChangeKind.substitute for c in plan.changes):
            effects.insert(0, "Les remplaçants reçoivent leur nouvelle affectation.")
        return PendingActionCard(
            action_id="", action_type=self.action_type,
            title=f"Reprogrammer {len(plan.changes)} entretien(s) · désistement de {plan.assessor_name}",
            summary=f"{_DAYS[plan.window_start.weekday()]} {plan.window_start:%Y-%m-%d %H:%M}–"
                    f"{plan.window_end:%H:%M} · Africa/Algiers · motif : {plan.reason}",
            rows=rows, effects=effects, warnings=warnings, status=ActionStatus.draft,
            confirm_url="", cancel_url="")
