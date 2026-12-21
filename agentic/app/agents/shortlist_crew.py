"""The multi-agent team that organises the interviews of a shortlist.

    SUPERVISOR (LLM) ── delegates, reads results, decides next ──┐
        │ ask_evaluation_plan_agent   ask_staffing_agent   ask_scheduling_agent   submit_for_approval
        ▼                             ▼                    ▼                      ▼
    EVALUATION PLAN AGENT         STAFFING AGENT       SCHEDULING AGENT        VALIDATOR (code)
    get_shortlist · get_grid      find_assessors       get_availability        errors go back to
    get_request                   get_workload         propose_slots (solver)  the supervisor
                                  get_past_evaluations mark_to_contact
                                                       remove_slots · check_plan

Each agent only has its own tools. What an agent returns is checked by code before it enters the shared
workspace (ctx.state): criteria must come from the grid, assessors must be qualified, slots only come from the
solver, and the final plan must pass the validator. If an agent fails, safe defaults are used and the supervisor
is told.
"""

from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from app.agents.loop import AgentTool, ToolLoopAgent
from app.manager.draft import normalize
from app.orchestration.engine import RunContext
from app.orchestration.shortlist import MAX_CANDIDATES, MAX_WEEKS, ShortlistScheduling, fmt_day, fmt_dt
from app.runtime.budget import AgentLimits
from app.scheduling.availability import WORK_END, WORK_START, Calendar
from app.scheduling.shortlist_planner import schedule_candidates
from app.scheduling.validator import validate_schedule
from app.schemas.scheduling import (
    ACTIVE_INTERVIEW_STATUSES,
    Assessor,
    CandidatePreference,
    Interview,
    ShortlistedCandidate,
    Unavailability,
)

SUPERVISOR_CALLS = 10
SPECIALIST_CALLS = 8


# ---------------------------------------------------------------------------
# What each agent may send
# ---------------------------------------------------------------------------

class NoArgs(BaseModel):
    pass


class DelegateArgs(BaseModel):
    instruction: str = Field(..., max_length=500, description="Consigne claire pour l'agent, en une phrase")


class SubmitArgs(BaseModel):
    message: str = Field("", max_length=500, description="Résumé de la proposition pour l'utilisateur")


class StopArgs(BaseModel):
    reason: str = Field(..., max_length=500, description="Pourquoi aucune proposition n'est possible")


class SkillArgs(BaseModel):
    skill: str = Field(..., description="Compétence, ex. PostgreSQL")


class AssessorIdsArgs(BaseModel):
    assessor_ids: list[str] | None = Field(None, description="Identifiants ; vide = tous les évaluateurs qualifiés")


class ProposeArgs(BaseModel):
    application_ids: list[str] | None = Field(None, description="Candidats à placer ; vide = tous ceux non traités")
    weeks: int = Field(1, ge=1, le=MAX_WEEKS, description="1 = semaine demandée, 2 = semaine suivante incluse")
    avoid_assessors: list[str] | None = Field(None, description="assessor_id à éviter (ex. évaluateur saturé)")


class ContactArgs(BaseModel):
    application_ids: list[str]
    reason: str = Field(..., max_length=200)


class IdsArgs(BaseModel):
    application_ids: list[str]


# ---------------------------------------------------------------------------
# What each agent returns (checked by code afterwards)
# ---------------------------------------------------------------------------

class EvaluationPlanReport(BaseModel):
    criteria: list[str] = Field(..., description="Critères à évaluer, pris dans la grille")
    duration_minutes: int | None = Field(None, description="Seulement si l'utilisateur a demandé une durée")
    candidate_ids: list[str] | None = Field(None, description="application_id à planifier ; vide = tous")
    notes: str = Field("", description="1-2 phrases : tes choix et pourquoi")


class Pool(BaseModel):
    criterion: str
    assessor_ids: list[str]
    reason: str = ""


class Exclusion(BaseModel):
    assessor_id: str
    reason: str


class StaffingReport(BaseModel):
    pools: list[Pool] = Field(..., description="Pour chaque critère, les évaluateurs retenus")
    excluded: list[Exclusion] = Field(default_factory=list)
    notes: str = Field("", description="1-2 phrases, ex. goulot d'étranglement")


class SchedulingReport(BaseModel):
    summary: str = Field(..., description="1-2 phrases sur le planning obtenu")
    trade_offs: list[str] = Field(default_factory=list, description="Compromis faits")
    unresolved: list[str] = Field(default_factory=list, description="application_id encore sans solution")


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

SUPERVISOR_PROMPT = """Tu es le superviseur de l'organisation des entretiens chez Doxa.
Tu ne fais rien toi-même : tu délègues à des agents spécialisés, tu lis leurs résultats et tu décides de la suite.

Agents :
- ask_evaluation_plan_agent : quoi évaluer, pour quels candidats, combien de temps.
- ask_staffing_agent : quels évaluateurs retenir pour chaque critère.
- ask_scheduling_agent : propose le planning et cherche des alternatives.
Puis submit_for_approval : un contrôle automatique vérifie le planning ; s'il est valide, il est montré à
l'utilisateur, qui le validera ou non. Tu ne peux rien créer toi-même.

Ordre habituel : plan d'évaluation → staffing → planification → submit_for_approval.
Adapte la suite aux résultats :
- un agent signale un problème (candidats sans créneau, évaluateur saturé…) : redemande avec une consigne
  précise (« essaie la semaine suivante pour Candidat K et Candidat L », « évite Mehdi, surchargé »).
- submit_for_approval renvoie des problèmes : fais-les corriger par l'agent concerné, puis soumets à nouveau.
- un candidat « à contacter » (ses disponibilités sont hors des horaires de travail) est une solution acceptable :
  ne relance pas un agent pour lui.
- impossible (ex. aucun évaluateur qualifié pour un critère) : appelle stop_planning avec la raison.
Chaque consigne aux agents tient en une phrase, en français. Sois économe : pas d'appel inutile."""

EVALUATION_PROMPT = """Tu es l'agent « plan d'évaluation » de Doxa : tu décides quoi évaluer pendant les entretiens.
Consulte la shortlist (get_shortlist), la grille d'évaluation (get_grid) et, si utile, la demande d'embauche
(get_request).
Règles :
- Les critères viennent UNIQUEMENT de la grille. Par défaut, garde tous les critères de la grille ; n'en retire
  un que si l'utilisateur le demande.
- Par défaut, garde tous les candidats à planifier ; n'en retire que si l'utilisateur le demande.
- Ne donne une durée que si l'utilisateur en a demandé une.
Termine en appelant report."""

STAFFING_PROMPT = """Tu es l'agent « staffing » de Doxa : pour chaque critère, tu choisis les évaluateurs qui
pourront l'évaluer.
Appelle find_assessors pour chaque critère, puis get_workload et get_past_evaluations.
Règles :
- Ne retiens que des évaluateurs renvoyés par find_assessors pour ce critère.
- N'écarte quelqu'un que pour une raison claire (forte surcharge, absent toute la période) et écris-la dans
  excluded.
- Ne laisse jamais un critère sans évaluateur : si une seule personne est qualifiée, garde-la et signale le goulot
  d'étranglement dans notes.
Termine en appelant report."""

SCHEDULING_PROMPT = """Tu es l'agent « planification » de Doxa : tu places les entretiens des candidats.
Commence par get_availability, puis propose_slots (d'abord weeks=1). Lis chaque résultat :
- code « no_slot » ou « no_days » : réessaie propose_slots pour ces candidats avec weeks=2, ou en évitant un
  évaluateur saturé (avoid_assessors) ;
- code « outside_hours » : chercher plus loin est inutile, utilise mark_to_contact avec la raison.
Seul propose_slots place des entretiens : ne calcule jamais un créneau toi-même. Pour refaire un placement,
utilise remove_slots puis propose_slots.
Avant de terminer, vérifie avec check_plan. Chaque candidat doit être planifié ou « à contacter ».
Termine en appelant report."""


# ---------------------------------------------------------------------------
# The team
# ---------------------------------------------------------------------------

class ShortlistCrew:
    """The agents of one orchestration run, sharing ctx.state as their workspace."""

    def __init__(self, ctx: RunContext, model_factory):
        self.ctx = ctx
        self.state = ctx.state
        self.model_factory = model_factory

    # ---- entry point ----

    def task(self) -> str:
        p = self.ctx.params
        text = (f"Organise les entretiens des candidats shortlistés du recrutement {p['recruitment_id']} "
                f"({p['job_title']}), semaine du {fmt_day(date.fromisoformat(p['week_start']))}.")
        if p.get("duration_minutes"):
            text += f" Durée demandée : {p['duration_minutes']} min."
        if p.get("instruction"):
            text += f"\nPrécision de l'utilisateur : {p['instruction']}"
        return text

    def supervisor(self) -> ToolLoopAgent:
        tools = [
            AgentTool("ask_evaluation_plan_agent", "Délègue à l'agent plan d'évaluation.", DelegateArgs,
                      self.ask_evaluation_plan),
            AgentTool("ask_staffing_agent", "Délègue à l'agent staffing (après le plan d'évaluation).",
                      DelegateArgs, self.ask_staffing),
            AgentTool("ask_scheduling_agent", "Délègue à l'agent planification (après le staffing).",
                      DelegateArgs, self.ask_scheduling),
            AgentTool("submit_for_approval", "Soumet le planning au contrôle automatique puis à l'utilisateur.",
                      SubmitArgs, self.submit),
        ]
        return ToolLoopAgent("supervisor", "Superviseur", SUPERVISOR_PROMPT, tools, "stop_planning",
                             "Arrête : aucune proposition n'est possible.", StopArgs, self.model_factory,
                             self._limits(SUPERVISOR_CALLS, 80_000), self.ctx.log, log_tools=False)

    def _limits(self, calls: int, tokens: int = 40_000) -> AgentLimits:
        return AgentLimits(max_tool_calls=calls, max_seconds=max(5.0, self.ctx.time_left()), max_tokens=tokens)

    def _specialist(self, name: str, label: str, prompt: str, tools: list[AgentTool], report_model) -> ToolLoopAgent:
        return ToolLoopAgent(name, label, prompt, tools, "report", "Rend ton résultat final.", report_model,
                             self.model_factory, self._limits(SPECIALIST_CALLS), self.ctx.log)

    # ---- shared data, loaded by code ----

    def _assessors(self) -> list[Assessor]:
        if "_assessors" not in self.state:
            assessors = self.ctx.backend.get_assessors(self.ctx.user)
            self.state["_assessors"] = [a.model_dump(mode="json") for a in assessors]
            self.state["names"] = {a.assessor_id: a.name for a in assessors}
        return [Assessor.model_validate(a) for a in self.state["_assessors"]]

    def _load_shortlist(self) -> list[ShortlistedCandidate]:
        if "_todo" not in self.state:
            rid = self.ctx.params["recruitment_id"]
            shortlist = self.ctx.backend.get_shortlist(self.ctx.user, rid)
            busy = {i.application_id for i in self.ctx.backend.get_interviews(self.ctx.user)
                    if i.recruitment_id == rid and (i.status in ACTIVE_INTERVIEW_STATUSES
                                                    or i.status == "needs_rescheduling")}
            todo = sorted((c for c in shortlist if c.application_id not in busy), key=lambda c: c.rank)
            self.state["_todo"] = [c.model_dump(mode="json") for c in todo]
            self.state["_shortlist_size"] = len(shortlist)
            self.state["already_scheduled"] = [c.candidate_label for c in shortlist if c.application_id in busy]
        return [ShortlistedCandidate.model_validate(c) for c in self.state["_todo"]]

    def _load_template(self) -> dict:
        if "_template" not in self.state:
            template = self.ctx.backend.get_interview_template(self.ctx.user, self.ctx.params["recruitment_id"])
            self.state["_template"] = template.model_dump(mode="json")
        return self.state["_template"]

    def _load_calendar(self) -> None:
        if "interviews" in self.state:
            return
        user, backend = self.ctx.user, self.ctx.backend
        wanted = {c["application_id"] for c in self.state.get("candidates", self.state.get("_todo", []))}
        prefs = {k: v for k, v in backend.get_candidate_preferences(user).items() if k in wanted}
        self.state.update(
            interviews=[i.model_dump(mode="json") for i in backend.get_interviews(user)],
            unavailability=[u.model_dump(mode="json") for u in backend.get_unavailability(user)],
            closed_days=sorted(d.isoformat() for d in backend.get_closed_days(user)),
            preferences={k: v.model_dump(mode="json") for k, v in prefs.items()})
        self.state.setdefault("placed", [])
        self.state.setdefault("ask_candidate", [])

    def _labels(self) -> dict[str, str]:
        return {c["application_id"]: c["candidate_label"] for c in self.state.get("candidates", [])}

    # =========================================================================
    # 1. Evaluation plan agent
    # =========================================================================

    def ask_evaluation_plan(self, args: DelegateArgs) -> dict:
        self.ctx.log("delegate", f"Superviseur → Agent plan d'évaluation : {args.instruction}")
        todo = self._load_shortlist()
        if not todo:
            size = self.state["_shortlist_size"]
            message = ("la shortlist de ce recrutement est vide." if size == 0
                       else f"les {size} candidats shortlistés ont déjà un entretien.")
            self.state["nothing_to_do"] = message
            self.ctx.log("report", f"Agent plan d'évaluation : {message}")
            return {"final": True, "status": "nothing_to_do", "message": message}
        if len(todo) > MAX_CANDIDATES:
            return {"status": "impossible", "message": f"{len(todo)} candidats : au-delà de {MAX_CANDIDATES}, "
                                                       f"planifiez par lots."}
        template = self._load_template()

        agent = self._specialist("evaluation_plan", "Agent plan d'évaluation", EVALUATION_PROMPT, [
            AgentTool("get_shortlist", "Candidats shortlistés à planifier.", NoArgs, self._tool_shortlist),
            AgentTool("get_grid", "Grille d'évaluation du recrutement.", NoArgs, lambda a: dict(template)),
            AgentTool("get_request", "Demande d'embauche à l'origine du recrutement.", NoArgs, self._tool_request),
        ], EvaluationPlanReport)
        outcome = agent.run(f"{self.task()}\nConsigne du superviseur : {args.instruction}")

        checks = []
        grid = {normalize(c): c for c in template["criteria"]}
        if outcome.report:
            report = outcome.report
            criteria = list(dict.fromkeys(grid[normalize(c)] for c in report.criteria if normalize(c) in grid))
            unknown = [c for c in report.criteria if normalize(c) not in grid]
            if unknown:
                checks.append(f"critères hors grille ignorés : {', '.join(unknown)}")
        else:
            report, criteria = None, []
            checks.append(f"agent indisponible ({outcome.error}) : grille complète utilisée")
        if not criteria:
            criteria = list(template["criteria"])

        duration = self.ctx.params.get("duration_minutes")  # what the user asked always wins
        if not duration and report and report.duration_minutes:
            if 30 <= report.duration_minutes <= 180 and report.duration_minutes % 15 == 0:
                duration = report.duration_minutes
            else:
                checks.append(f"durée {report.duration_minutes} min refusée")
        duration = duration or template["duration_minutes"]

        by_id = {c.application_id: c for c in todo}
        chosen = [by_id[i] for i in (report.candidate_ids or []) if i in by_id] if report else []
        if not chosen:
            chosen = todo
        left_out = [c.candidate_label for c in todo if c not in chosen]

        self.state.update(
            candidates=[c.model_dump(mode="json") for c in chosen], criteria=criteria, duration=duration,
            interview_type=template["interview_type"], max_per_day=template["max_per_assessor_per_day"],
            job_title=template["job_title"],
            excluded_criteria=[c for c in template["criteria"] if c not in criteria], left_out=left_out)
        result = {"status": "ok", "criteria": criteria, "duration_minutes": duration,
                  "candidates": [c.candidate_label for c in chosen], "left_out": left_out,
                  "already_scheduled": self.state["already_scheduled"],
                  "notes": report.notes if report else "", "checks": checks}
        self.ctx.log("report", f"Agent plan d'évaluation : {', '.join(criteria)} · {duration} min · "
                               f"{len(chosen)} candidat(s)" + (f" ({'; '.join(checks)})" if checks else ""))
        return result

    def _tool_shortlist(self, args: NoArgs) -> dict:
        todo = self._load_shortlist()
        return {"to_schedule": [{"application_id": c.application_id, "candidate_label": c.candidate_label,
                                 "language": c.language, "rank": c.rank, "skills": c.skills} for c in todo],
                "already_scheduled": self.state["already_scheduled"]}

    def _tool_request(self, args: NoArgs) -> dict:
        rid = self.ctx.params["recruitment_id"]
        rec = next((r for r in self.ctx.backend.get_recruitments(self.ctx.user) if r["recruitment_id"] == rid), None)
        req = next((r for r in self.ctx.backend.get_existing_requests(self.ctx.user)
                    if rec and r["request_id"] == rec.get("request_id")), None)
        if req is None:
            return {"status": "not_found"}
        return {"job_title": req["job_title"], "skills": req.get("skills", [])}

    # =========================================================================
    # 2. Staffing agent
    # =========================================================================

    def _qualified(self, criterion: str) -> list[Assessor]:
        return sorted((a for a in self._assessors() if normalize(criterion) in {normalize(s) for s in a.skills}),
                      key=lambda a: a.assessor_id)

    def ask_staffing(self, args: DelegateArgs) -> dict:
        if "criteria" not in self.state:
            return {"status": "error", "message": "Appelle d'abord ask_evaluation_plan_agent."}
        self.ctx.log("delegate", f"Superviseur → Agent staffing : {args.instruction}")
        criteria = self.state["criteria"]
        qualified = {c: [a.assessor_id for a in self._qualified(c)] for c in criteria}
        missing = [c for c, ids in qualified.items() if not ids]
        if missing:
            message = (f"aucun évaluateur qualifié pour : {', '.join(missing)}. Il faut ajouter un évaluateur "
                       f"ayant cette compétence.")
            self.ctx.log("failed", f"Agent staffing : {message}")
            return {"status": "impossible", "message": message}

        agent = self._specialist("staffing", "Agent staffing", STAFFING_PROMPT, [
            AgentTool("find_assessors", "Évaluateurs qualifiés pour une compétence.", SkillArgs,
                      lambda a: {"assessors": [{"assessor_id": x.assessor_id, "name": x.name, "skills": x.skills}
                                               for x in self._qualified(a.skill)]}),
            AgentTool("get_workload", "Charge des évaluateurs sur la période (entretiens, absences).",
                      AssessorIdsArgs, self._tool_workload),
            AgentTool("get_past_evaluations", "Nombre d'évaluations déjà faites par compétence.", AssessorIdsArgs,
                      self._tool_past_evaluations),
        ], StaffingReport)
        outcome = agent.run(f"Critères à couvrir : {', '.join(criteria)}.\nConsigne du superviseur : "
                            f"{args.instruction}")

        names, checks, pools = self.state["names"], [], {}
        report = outcome.report
        if report is None:
            checks.append(f"agent indisponible ({outcome.error}) : tous les évaluateurs qualifiés sont gardés")
        proposed = {normalize(p.criterion): p for p in (report.pools if report else [])}
        for criterion in criteria:
            pool = proposed.get(normalize(criterion))
            ids = [i for i in (pool.assessor_ids if pool else []) if i in qualified[criterion]]
            dropped = [i for i in (pool.assessor_ids if pool else []) if i not in qualified[criterion]]
            if dropped:
                checks.append(f"{criterion} : non qualifiés retirés ({', '.join(dropped)})")
            if not ids:
                ids = qualified[criterion]
                if report:
                    checks.append(f"{criterion} : aucun évaluateur retenu, tous les qualifiés sont gardés")
            pools[criterion] = list(dict.fromkeys(ids))

        self.state["qualified"] = pools
        self.state["staffing_excluded"] = [e.model_dump() for e in (report.excluded if report else [])
                                           if e.assessor_id in names]
        result = {"status": "ok",
                  "pools": {c: [names[i] for i in ids] for c, ids in pools.items()},
                  "excluded": [{"name": names[e["assessor_id"]], "reason": e["reason"]}
                               for e in self.state["staffing_excluded"]],
                  "notes": report.notes if report else "", "checks": checks}
        self.ctx.log("report", "Agent staffing : " + " · ".join(
            f"{c} : {', '.join(names[i] for i in ids)}" for c, ids in pools.items())
            + (f" — {report.notes}" if report and report.notes else ""))
        return result

    def _period(self) -> tuple[date, date]:
        start = date.fromisoformat(self.ctx.params["week_start"])
        return start, start + timedelta(days=7 * MAX_WEEKS)

    def _tool_workload(self, args: AssessorIdsArgs) -> dict:
        self._load_calendar()
        first, last = self._period()
        ids = args.assessor_ids or sorted({a.assessor_id for c in self.state["criteria"] for a in self._qualified(c)})
        interviews = [Interview.model_validate(i) for i in self.state["interviews"]]
        blocked = [Unavailability.model_validate(u) for u in self.state["unavailability"]]
        out = []
        for assessor_id in ids:
            if assessor_id not in self.state["names"]:
                continue
            mine = [i for i in interviews if i.status in ACTIVE_INTERVIEW_STATUSES and first <= i.start.date() < last
                    and any(s.assessor_id == assessor_id for s in i.assessors)]
            away = sorted({fmt_day(u.start.date()) for u in blocked
                           if u.assessor_id == assessor_id and first <= u.start.date() < last})
            out.append({"assessor_id": assessor_id, "name": self.state["names"][assessor_id],
                        "interviews_in_period": len(mine), "unavailable_days": away})
        return {"period": f"{fmt_day(first)} → {fmt_day(last - timedelta(days=1))}", "assessors": out}

    def _tool_past_evaluations(self, args: AssessorIdsArgs) -> dict:
        past = self.ctx.backend.get_past_evaluations(self.ctx.user)
        ids = args.assessor_ids or list(self.state["names"])
        return {"past_evaluations": {self.state["names"][i]: past.get(i, {}) for i in ids
                                     if i in self.state["names"]}}

    # =========================================================================
    # 3. Scheduling agent
    # =========================================================================

    def ask_scheduling(self, args: DelegateArgs) -> dict:
        if "qualified" not in self.state:
            return {"status": "error", "message": "Appelle d'abord ask_staffing_agent."}
        self.ctx.log("delegate", f"Superviseur → Agent planification : {args.instruction}")
        self._load_calendar()
        agent = self._specialist("scheduling", "Agent planification", SCHEDULING_PROMPT, [
            AgentTool("get_availability", "Absences, jours fermés, charge par jour, préférences des candidats.",
                      NoArgs, self._tool_availability),
            AgentTool("propose_slots", "Place des candidats (solveur). Renvoie placés et sans créneau.",
                      ProposeArgs, self._tool_propose),
            AgentTool("mark_to_contact", "Marque des candidats « à contacter pour leurs disponibilités ».",
                      ContactArgs, self._tool_contact),
            AgentTool("remove_slots", "Retire des candidats du planning en cours.", IdsArgs, self._tool_remove),
            AgentTool("check_plan", "Vérifie le planning en cours (contrôle automatique).", NoArgs,
                      lambda a: {"problems": self._problems()}),
        ], SchedulingReport)
        labels = self._labels()
        outcome = agent.run(
            f"Candidats : {', '.join(f'{label} ({app})' for app, label in labels.items())}.\n"
            f"Critères : {', '.join(self.state['criteria'])} · {self.state['duration']} min · semaine du "
            f"{fmt_day(date.fromisoformat(self.ctx.params['week_start']))}.\nConsigne du superviseur : "
            f"{args.instruction}")
        status = self.draft_status()
        if outcome.report:
            self.ctx.log("report", f"Agent planification : {outcome.report.summary}")
            return {"status": "ok", "summary": outcome.report.summary, "trade_offs": outcome.report.trade_offs,
                    "draft": status}
        self.ctx.log("failed", f"Agent planification : {outcome.error}")
        return {"status": "error", "message": outcome.error, "draft": status}

    def draft_status(self) -> dict:
        labels, names = self._labels(), self.state["names"]
        placed = self.state.get("placed", [])
        handled = {i["application_id"] for i in placed} | {u["application_id"]
                                                           for u in self.state.get("ask_candidate", [])}
        return {
            "placed": [{"candidate": i["candidate_label"], "slot": fmt_dt(datetime.fromisoformat(i["start"])),
                        "assessors": [names[s["assessor_id"]] for s in i["assessors"]]} for i in placed],
            "to_contact": [f"{u['candidate_label']} : {u['reason']}" for u in self.state.get("ask_candidate", [])],
            "not_handled": [label for app, label in labels.items() if app not in handled],
        }

    def _days(self, weeks: int) -> list[date]:
        return ShortlistScheduling._days(self.ctx, weeks=weeks)

    def _tool_availability(self, args: NoArgs) -> dict:
        names, (first, last) = self.state["names"], self._period()
        pool_ids = sorted({i for ids in self.state["qualified"].values() for i in ids})
        blocked = [Unavailability.model_validate(u) for u in self.state["unavailability"]]
        calendar = self._calendar()
        days = self._days(MAX_WEEKS)
        assessors = []
        for assessor_id in pool_ids:
            away = [fmt_day(d) for d in days if any(
                u.assessor_id == assessor_id and u.start <= datetime.combine(d, WORK_START)
                and u.end >= datetime.combine(d, WORK_END) for u in blocked)]
            busy = {fmt_day(d): calendar.day_load(assessor_id, d) for d in days if calendar.day_load(assessor_id, d)}
            assessors.append({"name": names[assessor_id], "assessor_id": assessor_id, "absent": away,
                              "interviews_per_day": busy})
        closed = [fmt_day(date.fromisoformat(d)) for d in self.state["closed_days"]
                  if first <= date.fromisoformat(d) < last]
        labels = self._labels()
        prefs = [{"candidate": labels.get(k, k), "application_id": k, "windows": v["windows"], "note": v.get("note")}
                 for k, v in self.state["preferences"].items() if k in labels]
        return {"working_days": [fmt_day(d) for d in days], "closed_days": closed,
                "max_interviews_per_assessor_per_day": self.state["max_per_day"],
                "assessors": assessors, "candidate_preferences": prefs}

    def _calendar(self) -> Calendar:
        return Calendar([Interview.model_validate(i) for i in self.state["interviews"] + self.state["placed"]],
                        [Unavailability.model_validate(u) for u in self.state["unavailability"]])

    def _tool_propose(self, args: ProposeArgs) -> dict:
        labels = self._labels()
        handled = {i["application_id"] for i in self.state["placed"]} | {u["application_id"]
                                                                         for u in self.state["ask_candidate"]}
        wanted = [a for a in (args.application_ids or labels) if a in labels and a not in handled]
        if not wanted:
            return {"status": "nothing_to_do", "message": "Ces candidats sont déjà traités (ou inconnus).",
                    "draft": self.draft_status()}
        avoid, notes, pools = set(args.avoid_assessors or []), [], {}
        for criterion, ids in self.state["qualified"].items():
            kept = [i for i in ids if i not in avoid]
            if not kept:
                kept = ids
                notes.append(f"{criterion} : impossible d'éviter tout le monde, groupe complet gardé")
            pools[criterion] = kept

        candidates = [ShortlistedCandidate.model_validate(c) for c in self.state["candidates"]
                      if c["application_id"] in wanted]
        placed, unplaced = schedule_candidates(
            candidates=candidates, criteria=self.state["criteria"],
            duration=timedelta(minutes=self.state["duration"]), qualified=pools, calendar=self._calendar(),
            preferences={k: CandidatePreference.model_validate(v) for k, v in self.state["preferences"].items()},
            days=self._days(args.weeks), recruitment_id=self.ctx.params["recruitment_id"],
            max_per_day=self.state["max_per_day"], interview_type=self.state["interview_type"])
        self.state["placed"] += [i.model_dump(mode="json") for i in placed]
        names = self.state["names"]
        return {"placed": [{"candidate": i.candidate_label, "slot": fmt_dt(i.start),
                            "assessors": [names[s.assessor_id] for s in i.assessors]} for i in placed],
                "no_slot": [{"application_id": c.application_id, "candidate": c.candidate_label, "code": code,
                             "reason": reason} for c, code, reason in unplaced],
                "notes": notes}

    def _tool_contact(self, args: ContactArgs) -> dict:
        labels = self._labels()
        placed = {i["application_id"] for i in self.state["placed"]}
        asked = {u["application_id"] for u in self.state["ask_candidate"]}
        added = []
        for app in args.application_ids:
            if app in labels and app not in placed and app not in asked:
                self.state["ask_candidate"].append({"application_id": app, "candidate_label": labels[app],
                                                    "code": "contact", "reason": args.reason})
                added.append(labels[app])
        return {"marked": added, "draft": self.draft_status()}

    def _tool_remove(self, args: IdsArgs) -> dict:
        ids = set(args.application_ids)
        self.state["placed"] = [i for i in self.state["placed"] if i["application_id"] not in ids]
        self.state["ask_candidate"] = [u for u in self.state["ask_candidate"] if u["application_id"] not in ids]
        return {"draft": self.draft_status()}

    # =========================================================================
    # Validator
    # =========================================================================

    def _problems(self) -> list[str]:
        return validate_schedule(
            placed=[Interview.model_validate(i) for i in self.state["placed"]],
            to_contact=[u["application_id"] for u in self.state["ask_candidate"]],
            candidates=[ShortlistedCandidate.model_validate(c) for c in self.state["candidates"]],
            criteria=self.state["criteria"], duration_minutes=self.state["duration"],
            max_per_day=self.state["max_per_day"], assessors=self._assessors(),
            existing=[Interview.model_validate(i) for i in self.state["interviews"]],
            unavailability=[Unavailability.model_validate(u) for u in self.state["unavailability"]],
            closed_days={date.fromisoformat(d) for d in self.state["closed_days"]},
            preferences={k: CandidatePreference.model_validate(v) for k, v in self.state["preferences"].items()},
            today=self.ctx.today)

    def submit(self, args: SubmitArgs) -> dict:
        if "qualified" not in self.state or "interviews" not in self.state:
            return {"status": "rejected", "problems": ["Le planning n'est pas encore fait : délègue d'abord."]}
        problems = self._problems()
        if problems:
            self.ctx.log("rejected", f"Contrôle automatique : {len(problems)} problème(s) — {problems[0]}")
            return {"status": "rejected", "problems": problems, "draft": self.draft_status()}
        self.ctx.log("report", "Contrôle automatique : planning valide, soumis à votre validation.")
        self.state["supervisor_message"] = args.message
        return {"final": True, "status": "submitted"}

