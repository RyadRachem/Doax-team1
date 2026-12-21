"""Action: remind assessors of their missing evaluation forms (internal evaluator).

One reminder per assessor, listing all their missing forms, only for the evaluator's own recruitments.
"""

from collections import defaultdict

from app.actions.base import ActionSpec, PrepareResult
from app.core.exceptions import StaleDataError
from app.core.permissions import Role, UserContext
from app.guardrails.access import find_assessors_by_name
from app.manager.draft import normalize
from app.orchestration.shortlist import fmt_day
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingAction, PendingActionCard
from app.schemas.scheduling import MissingEvaluation
from app.tools.backend_client import BackendClient


class RemindMissingEvaluations(ActionSpec):
    action_type = "remind_missing_evaluations"
    title = "Relancer les fiches d'évaluation manquantes"
    allowed_roles = {Role.internal_evaluator}
    required: list[str] = []  # without filters: every missing form of the evaluator's recruitments
    slot_descriptions = {"assessor": "l'évaluateur à relancer", "recruitment": "le recrutement concerné"}

    def _missing(self, params: dict, user: UserContext, backend: BackendClient
                 ) -> tuple[PrepareResult | None, list[MissingEvaluation]]:
        allowed = backend.get_assignments(user)
        items = [m for m in backend.get_missing_evaluations(user) if m.recruitment_id in allowed]
        if params.get("assessor"):
            found = find_assessors_by_name(str(params["assessor"]), backend, user)
            if not found:
                return PrepareResult("not_found", f"Aucun évaluateur ne s'appelle « {params['assessor']} »."), []
            ids = {a.assessor_id for a in found}
            items = [m for m in items if m.assessor_id in ids]
        if params.get("recruitment"):
            wanted = normalize(str(params["recruitment"]))
            recs = {r["recruitment_id"] for r in backend.get_recruitments(user)
                    if r["recruitment_id"] in allowed and (normalize(r["recruitment_id"]) == wanted
                                                           or wanted in normalize(r["job_title"]))}
            items = [m for m in items if m.recruitment_id in recs]
        if getattr(backend, "reminds_whole_interview", False):
            # The real backend reminds every assessor still missing on an interview: show them all.
            chosen = {m.interview_id for m in items}
            items = [m for m in backend.get_missing_evaluations(user) if m.interview_id in chosen]
        return None, sorted(items, key=lambda m: (m.assessor_id, m.ended_at))

    @staticmethod
    def _signature(items: list[MissingEvaluation]) -> list[list[str]]:
        return sorted([m.interview_id, m.assessor_id] for m in items)

    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        refusal, items = self._missing(params, user, backend)
        if refusal:
            return refusal
        if not items:
            return PrepareResult("nothing_to_do", "Aucune fiche d'évaluation manquante sur vos recrutements.")
        names = {a.assessor_id: a.name for a in backend.get_assessors(user)}
        per_assessor = defaultdict(list)
        for m in items:
            per_assessor[m.assessor_id].append(m)
        rows = [CardRow(label=names.get(aid, aid), kind="reminder",
                        after=", ".join(f"{m.candidate_label} ({fmt_day(m.ended_at.date())})" for m in forms),
                        note=f"{len(forms)} fiche(s) manquante(s)")
                for aid, forms in per_assessor.items()]
        summary = f"{len(items)} fiche(s) manquante(s) chez {len(per_assessor)} évaluateur(s)."
        card = PendingActionCard(
            action_id="", action_type=self.action_type, title="Relancer les fiches d'évaluation", summary=summary,
            rows=rows, effects=[f"{len(per_assessor)} évaluateur(s) relancé(s) : un rappel par entretien et par "
                                f"évaluateur concerné." if getattr(backend, "reminds_whole_interview", False) else
                                f"{len(per_assessor)} évaluateur(s) reçoivent un seul rappel chacun, avec la liste "
                                f"de leurs fiches."],
            status=ActionStatus.draft, confirm_url="", cancel_url="")
        return PrepareResult("ready", summary, preview={"items": self._signature(items)}, card=card)

    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        refusal, fresh = self._missing(action.params, user, backend)
        if refusal or self._signature(fresh) != action.preview["items"]:
            raise StaleDataError("Des fiches ont été rendues ou ajoutées depuis la proposition.")
        result = backend.send_evaluation_reminders(user, fresh, idempotency_key=action.id)
        names = {a.assessor_id: a.name for a in backend.get_assessors(user)}
        reminded = result.get("reminded", [])
        card = ActionResultCard(action_id=action.id, action_type=self.action_type, status=ActionStatus.executed,
                                title="Rappels envoyés", message=f"{len(reminded)} évaluateur(s) relancé(s).",
                                details=[names.get(a, a) for a in reminded])
        return result, card
