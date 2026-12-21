"""Action: organise the interviews of a recruitment's shortlist (CDC example for agentic orchestration).

Started from the orchestrator's own entry point (POST /orchestrations) or handed off by the chat assistant
(tool prepare_schedule_shortlist). Either way the same approval card comes back. This class connects the engine to
the approval card:
  prepare  = the team of agents plans until the pause -> approval card
             (if the agents do not reach a valid plan, the code planner takes over: the trace says so)
  confirm  = the validator checks the plan again with fresh data (problem -> "stale") -> resume after approval
"""

from collections.abc import Callable
from datetime import date, datetime, timedelta

from app.actions.base import ActionSpec, PrepareResult
from app.core.exceptions import AgentError, StaleDataError
from app.core.permissions import Role, UserContext
from app.manager.draft import normalize
from app.orchestration.agentic_shortlist import OrchestratedShortlistScheduling
from app.orchestration.engine import Engine, PlanRun, RunStatus, trace
from app.orchestration.shortlist import ShortlistScheduling, fmt_day, fmt_dt
from app.scheduling.availability import week_start_of
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingAction, PendingActionCard
from app.tools.backend_client import BackendClient
from app.tools.backend_http import LOCATION_TBD, HttpBackendClient

_NO = {"false", "non", "no", "0"}


class ScheduleShortlist(ActionSpec):
    action_type = "schedule_shortlist"
    title = "Planifier les entretiens de la shortlist"
    allowed_roles = {Role.internal_evaluator, Role.recruiter}
    required = ["recruitment"]
    slot_descriptions = {"recruitment": "le recrutement concerné (intitulé du poste ou référence)"}
    # also offered to the chat: the internal evaluator can ask the assistant (CDC example)

    def __init__(self, engine: Engine, today: Callable[[], date] = date.today, primary: str | None = None):
        self.engine = engine
        self.today = today
        # The team of agents if it is registered, else the code planner directly.
        self.primary = primary or (OrchestratedShortlistScheduling.name
                                   if OrchestratedShortlistScheduling.name in engine.workflows
                                   else ShortlistScheduling.name)

    def clean(self, params: dict) -> tuple[dict, str | None]:
        params = dict(params)
        today = self.today()
        this_week = week_start_of(today)
        try:
            day = date.fromisoformat(str(params["week_start"])) if params.get("week_start") else \
                this_week + timedelta(days=7)
        except ValueError:
            return params, "Date illisible : utilisez AAAA-MM-JJ."
        week = week_start_of(day)  # weeks run Sunday to Thursday
        if week < this_week:
            return params, "Cette semaine est déjà passée : choisissez une semaine à venir."
        params["week_start"] = week.isoformat()
        if params.get("duration_minutes") not in (None, ""):
            try:
                minutes = int(params["duration_minutes"])
            except (TypeError, ValueError):
                return params, "Durée illisible : donnez un nombre de minutes."
            if not 30 <= minutes <= 180 or minutes % 15:
                return params, "La durée doit être entre 30 et 180 minutes, par pas de 15."
            params["duration_minutes"] = minutes
        params["with_kits"] = str(params.get("with_kits", True)).strip().lower() not in _NO
        params["instruction"] = " ".join(str(params.get("instruction") or "").split())[:1000]
        return params, None

    # ---- prepare ----

    def _find_recruitment(self, text: str, user: UserContext, backend: BackendClient) -> list[dict]:
        mine = backend.get_assignments(user)
        options = [r for r in backend.get_recruitments(user)
                   if r["recruitment_id"] in mine and r.get("status") == "open"]
        wanted = normalize(text)
        exact = [r for r in options if normalize(r["recruitment_id"]) == wanted]
        return exact or [r for r in options if wanted and (wanted in normalize(r["job_title"])
                                                            or normalize(r["job_title"]) in wanted)]

    def _run_params(self, params: dict, recruitment: dict) -> dict:
        return {"recruitment_id": recruitment["recruitment_id"], "job_title": recruitment["job_title"],
                "week_start": params["week_start"], "duration_minutes": params.get("duration_minutes"),
                "with_kits": params["with_kits"], "instruction": params.get("instruction", "")}

    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        matches = self._find_recruitment(str(params["recruitment"]), user, backend)
        if not matches:
            mine = backend.get_assignments(user)
            options = [f"{r['job_title']} ({r['recruitment_id']})" for r in backend.get_recruitments(user)
                       if r["recruitment_id"] in mine and r.get("status") == "open"]
            return PrepareResult("not_found", f"Aucun de vos recrutements ouverts ne correspond à "
                                              f"« {params['recruitment']} ».", options=options)
        if len(matches) > 1:
            return PrepareResult("ambiguous", "Plusieurs recrutements correspondent : lequel ?",
                                 options=[f"{r['job_title']} ({r['recruitment_id']})" for r in matches])

        run_params = self._run_params(params, matches[0])
        run = self.engine.start(self.primary, user, run_params)
        if run.workflow != ShortlistScheduling.name and run.status not in (RunStatus.awaiting_approval,
                                                                            RunStatus.nothing_to_do):
            agents_run = run
            run = self.engine.start(ShortlistScheduling.name, user, run_params)
            self.engine.merge_fallback(run, agents_run)
        lines = trace(run)
        if run.status == RunStatus.nothing_to_do:
            return PrepareResult("nothing_to_do", run.steps[0].summary if run.steps else "Rien à planifier.")
        if run.status != RunStatus.awaiting_approval:
            return PrepareResult("blocked", f"Je n'ai pas pu préparer le planning : {run.error} "
                                            f"Étapes : {' | '.join(lines)}")
        if not run.state["placed"]:  # nothing would be created: no card to click
            reasons = "; ".join(f"{u['candidate_label']} : {u['reason']}" for u in run.state["ask_candidate"])
            return PrepareResult("nothing_to_do", f"Aucun entretien ne peut être placé ({reasons}). Il faut "
                                                  f"demander ses disponibilités à chaque candidat concerné.")
        preview = {"run_id": run.id, "workflow": run.workflow, "params": run.params}
        return PrepareResult("ready", self._summary(run), preview=preview, card=self._card(run, lines))

    def on_ready(self, action: PendingAction, user: UserContext) -> None:
        self.engine.link_action(action.preview["run_id"], user, action.id)

    # ---- confirm ----

    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        run_id = action.preview["run_id"]
        problems = self.engine.recheck(run_id, user)  # the validator, with fresh data
        if problems:
            reason = "Le planning n'est plus valide : " + " ".join(problems[:3])
            self.engine.mark_stale(run_id, user, reason)
            raise StaleDataError(reason)

        run = self.engine.resume(run_id, user)  # raises StaleDataError if the backend refuses the schedule
        if run.status != RunStatus.completed:
            raise AgentError(run.error or "L'exécution n'a pas abouti.")

        state = run.state
        created = state.get("created", {})
        details = [f"{i['candidate_label']} : {fmt_dt(datetime.fromisoformat(i['start']))}"
                   for i in state["placed"]]
        details += [f"{u['candidate_label']} : à contacter pour ses disponibilités" for u in state["ask_candidate"]]
        message = f"{len(created)} entretien(s) créé(s)."
        if "kits" in state:
            message += f" {len(state['kits'])} kit(s) d'entretien prêt(s)."
        card = ActionResultCard(action_id=action.id, action_type=self.action_type, status=ActionStatus.executed,
                                title="Entretiens planifiés", message=message, details=details,
                                details_url=f"/orchestrations/{run.id}")
        return {"run_id": run.id, "created_interviews": list(created.values())}, card

    # ---- presentation ----

    @staticmethod
    def _summary(run: PlanRun) -> str:
        state = run.state
        text = f"{len(state['placed'])} entretien(s) proposé(s)"
        if state["ask_candidate"]:
            text += f", {len(state['ask_candidate'])} candidat(s) à contacter pour leurs disponibilités"
        if run.replans:
            text += f" ({run.replans} ajustement(s) automatique(s) du plan)"
        return text + "."

    def _card(self, run: PlanRun, lines: list[str]) -> PendingActionCard:
        state, params = run.state, run.params
        names = state["names"]
        first_week_end = date.fromisoformat(params["week_start"]) + timedelta(days=6)
        rows, warnings = [], []
        for i in sorted(state["placed"], key=lambda x: x["start"]):
            start = datetime.fromisoformat(i["start"])
            panel = ", ".join(f"{names[s['assessor_id']]} ({', '.join(s['criteria'])})" for s in i["assessors"])
            language = " · CV en anglais" if i.get("candidate_language") == "en" else ""
            later = start.date() > first_week_end
            rows.append(CardRow(label=f"{i['candidate_label']}{language}", after=f"{fmt_dt(start)} · {panel}",
                                kind="new_interview", note="semaine suivante" if later else None))
        for u in state["ask_candidate"]:
            rows.append(CardRow(label=u["candidate_label"], kind="needs_candidate_input", note=u["reason"]))
            warnings.append(f"{u['candidate_label']} : aucun créneau possible ({u['reason']}). Il faudra lui "
                            f"demander ses disponibilités.")
        if any(r.note == "semaine suivante" for r in rows):
            warnings.append("Certains entretiens sont la semaine suivante, faute de créneau la semaine demandée.")
        if state.get("already_scheduled"):
            warnings.append(f"Déjà planifié(s), non modifié(s) : {', '.join(state['already_scheduled'])}.")

        effects = []
        if isinstance(self.engine.backend, HttpBackendClient):
            # Real backend: creating an interview invites the candidate at once, with its own template.
            if state["placed"]:
                effects += [f"{len(state['placed'])} entretien(s) créé(s) dans le backend.",
                            "Le backend envoie aussitôt l'invitation à chaque candidat (son modèle d'e-mail)."]
                warnings.append(f"Lieu « {LOCATION_TBD} » dans les invitations : précisez-le ensuite dans "
                                f"l'espace de l'évaluateur interne.")
        else:
            if state["placed"]:
                effects += [f"{len(state['placed'])} entretien(s) créé(s) au statut « proposé ».",
                            "Les évaluateurs reçoivent leur affectation."]
            effects.append("Les candidats ne sont pas encore prévenus : leurs invitations seront préparées et "
                           "confirmées séparément.")
        if params.get("with_kits", True):
            effects.append("Un kit d'entretien (questions par critère) est préparé pour chaque candidat.")
        return PendingActionCard(
            action_id="", action_type=self.action_type,
            title=f"Planifier {len(state['placed'])} entretien(s) · {params['job_title']}",
            summary=f"Semaine du {fmt_day(date.fromisoformat(params['week_start']))} · {state['duration']} min · "
                    f"critères : {', '.join(state['criteria'])}",
            rows=rows, effects=effects, warnings=warnings, trace=lines, details_url=f"/orchestrations/{run.id}",
            status=ActionStatus.draft, confirm_url="", cancel_url="")
