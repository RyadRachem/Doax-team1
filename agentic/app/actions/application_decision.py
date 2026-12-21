"""Action: shortlist or reject an application, with a reason (recruiter).

The reason is traced. A reason that refers to a personal characteristic (age, family, religion, health...) is
refused in code. The candidate is not told here: their message is prepared separately (draft_candidate_message).
"""

import re

from app.actions.base import ActionSpec, PrepareResult
from app.actions.replace_assessor import label_matches
from app.core.exceptions import StaleDataError
from app.core.permissions import Role, UserContext
from app.guardrails.access import visible_interviews
from app.manager.draft import normalize
from app.orchestration.kits import PERSONAL_TOPICS
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingAction, PendingActionCard
from app.schemas.scheduling import ACTIVE_INTERVIEW_STATUSES, Application
from app.tools.backend_client import BackendClient

DECISIONS = {
    "shortlisted": {"shortlist", "shortlisted", "shortlister", "preselectionner", "preselectionne", "retenir",
                    "retenu", "garder"},
    "rejected": {"reject", "rejected", "rejeter", "rejete", "refuser", "refuse", "ecarter", "ecarte", "decliner"},
}
# On top of the interview-kit list: wording seen in decision reasons (age, sex) that the shared list misses.
DECISION_PERSONAL = re.compile(r"\b(âg[ée]e?s?|ag[ée]e?s?|vieux|vieille|trop jeune|sexe|genre|femme|homme)\b",
                               re.IGNORECASE)
STATUS_LABELS = {"new": "nouvelle", "in_review": "en cours d'examen", "shortlisted": "présélectionnée",
                 "rejected": "rejetée", "evaluated": "évaluée", "withdrawn": "retirée", "hired": "recrutée"}
FINAL = {"evaluated", "withdrawn", "hired"}
# Index True = real backend: the assistant cannot write to candidates outside interview changes yet.
_NOTICE = {False: "Le candidat n'est pas encore prévenu : son message pourra être préparé ensuite (aperçu à "
                  "confirmer).",
           True: "Le candidat n'est pas prévenu par l'assistant : informez-le depuis l'application."}
_AFTER = {False: "Pour prévenir le candidat, demandez-moi de préparer son message.",
          True: "Le candidat n'a pas été prévenu par l'assistant."}


class DecideApplication(ActionSpec):
    action_type = "decide_application"
    title = "Présélectionner ou rejeter une candidature"
    allowed_roles = {Role.recruiter}
    required = ["candidate", "decision", "reason"]
    slot_descriptions = {
        "candidate": "le candidat concerné",
        "decision": "la décision : présélectionner ou rejeter",
        "reason": "le motif de la décision (il est tracé)",
    }

    def clean(self, params: dict) -> tuple[dict, str | None]:
        params = dict(params)
        if params.get("decision"):
            word = normalize(str(params["decision"]))
            decision = next((d for d, words in DECISIONS.items() if word in words), None)
            if decision is None:
                return params, "Décision inconnue : présélectionner ou rejeter."
            params["decision"] = decision
        if params.get("reason"):
            params["reason"] = " ".join(str(params["reason"]).split())[:500]
            if PERSONAL_TOPICS.search(params["reason"]) or DECISION_PERSONAL.search(params["reason"]):
                return params, ("Ce motif fait référence à une caractéristique personnelle (âge, famille, religion, "
                                "santé...) : il n'est pas recevable. Donnez un motif lié aux compétences ou au poste.")
        return params, None

    @staticmethod
    def _open_recruitments(user: UserContext, backend: BackendClient) -> dict[str, dict]:
        mine = backend.get_assignments(user)
        return {r["recruitment_id"]: r for r in backend.get_recruitments(user)
                if r["recruitment_id"] in mine and r.get("status") == "open"}

    @classmethod
    def _applications(cls, user: UserContext, backend: BackendClient) -> list[Application]:
        return [a for rid in cls._open_recruitments(user, backend) for a in backend.get_applications(user, rid)]

    @staticmethod
    def _backend_rule(app: Application, decision: str, recruitment: dict, backend: BackendClient) -> str | None:
        """The real backend's own rules (stage 6, status moves), checked before the card is shown."""
        stage = getattr(backend, "decision_stage", None)
        if stage is not None and recruitment.get("stage") is not None and recruitment["stage"] != stage:
            return (f"La présélection n'est ouverte qu'à l'étape {stage} du recrutement "
                    f"(étape actuelle : {recruitment['stage']}).")
        allowed = (getattr(backend, "decidable_from", None) or {}).get(decision)
        if allowed is not None and app.status not in allowed:
            if app.status == "new":
                return (f"La candidature de {app.candidate_label} n'a pas encore été examinée : classez-la d'abord "
                        f"dans l'application, puis décidez.")
            if app.status == "shortlisted":
                return (f"{app.candidate_label} est présélectionné(e) : rouvrez la décision dans l'application "
                        f"avant de rejeter.")
            return f"Décision impossible depuis le statut « {STATUS_LABELS.get(app.status, app.status)} »."
        return None

    @staticmethod
    def _match(text: str, apps: list[Application]) -> list[Application]:
        wanted = normalize(text)
        exact = [a for a in apps if wanted in (normalize(a.application_id), normalize(a.candidate_label))]
        return exact or [a for a in apps if label_matches(text, a.candidate_label)]

    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        found = self._match(str(params["candidate"]), self._applications(user, backend))
        if not found:
            return PrepareResult("not_found", f"Aucune candidature ne correspond à « {params['candidate']} » dans "
                                              f"vos recrutements ouverts.")
        if len(found) > 1:
            return PrepareResult("ambiguous", "Plusieurs candidatures correspondent : laquelle ?",
                                 options=[f"{a.candidate_label} ({a.application_id})" for a in found])
        app, decision = found[0], params["decision"]
        if app.status == decision:
            return PrepareResult("nothing_to_do", f"{app.candidate_label} est déjà {STATUS_LABELS[decision]}.")
        if app.status == "rejected":
            return PrepareResult("blocked", f"La candidature de {app.candidate_label} a déjà été rejetée : la "
                                            f"décision ne se change pas depuis l'assistant.")
        if app.status in FINAL:
            return PrepareResult("blocked", f"La candidature de {app.candidate_label} est "
                                            f"{STATUS_LABELS[app.status]} : la présélection est terminée.")
        rule = self._backend_rule(app, decision, self._open_recruitments(user, backend)[app.recruitment_id],
                                  backend)
        if rule:
            return PrepareResult("blocked", rule)
        warnings = []
        if decision == "rejected":
            planned = [i for i in visible_interviews(user, backend)
                       if i.application_id == app.application_id and i.status in ACTIVE_INTERVIEW_STATUSES]
            if planned:
                warnings.append(f"{len(planned)} entretien(s) prévu(s) pour ce candidat ne sont pas annulés "
                                f"automatiquement.")
        verb = "Présélectionner" if decision == "shortlisted" else "Rejeter"
        card = PendingActionCard(
            action_id="", action_type=self.action_type, title=f"{verb} · {app.candidate_label}",
            summary=f"Motif : {params['reason']}",
            rows=[CardRow(label=f"{app.candidate_label} ({app.application_id})", before=STATUS_LABELS.get(app.status, app.status),
                          after=STATUS_LABELS[decision], kind=decision)],
            effects=[f"La candidature passe à « {STATUS_LABELS[decision]} ».",
                     "Le motif est tracé avec votre nom.",
                     _NOTICE[getattr(backend, "decision_stage", None) is not None]],
            warnings=warnings, status=ActionStatus.draft, confirm_url="", cancel_url="")
        preview = {"application_id": app.application_id, "version": app.version, "before": app.status,
                   "decision": decision}
        return PrepareResult("ready", f"{verb} {app.candidate_label}.", preview=preview, card=card)

    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        preview = action.preview
        current = next((a for a in self._applications(user, backend)
                        if a.application_id == preview["application_id"]), None)
        if current is None or current.version != preview["version"]:
            raise StaleDataError("La candidature a été modifiée depuis la proposition.")
        result = backend.decide_application(user, current.application_id, preview["decision"],
                                            action.params["reason"], current.version, idempotency_key=action.id)
        card = ActionResultCard(
            action_id=action.id, action_type=self.action_type, status=ActionStatus.executed,
            title="Décision enregistrée",
            message=f"{current.candidate_label} : candidature {STATUS_LABELS[preview['decision']]}.",
            details=[_AFTER[getattr(backend, "decision_stage", None) is not None]])
        return result, card
