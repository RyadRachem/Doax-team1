"""Workflow: schedule the interviews of a recruitment's shortlisted candidates, then prepare interview kits.

Plan (before approval):
  1. shortlist     who still needs an interview
  2. criteria      what is evaluated, for how long
  3. assessors     who is qualified for each criterion
  4. availability  interviews, absences, closed days, candidate preferences
  5. schedule      place every candidate  ──blocked──► Replanner:
                                              a) search the following week too
                                              b) still nothing: ask those candidates for their availability
Pause: the schedule is shown on a card. Nothing is created yet.
After approval:
  6. create        create the interviews in the backend (status "proposed"), assessors are notified
  7. kits          one interview kit per candidate (AI, checked; template if the model fails)
"""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta

from app.manager.draft import normalize
from app.orchestration.engine import Replan, RunContext, StepDef, StepResult, Workflow
from app.orchestration.kit_store import KitStore
from app.orchestration.kits import InterviewKit, KitWriter, check_draft, template_kit
from app.scheduling.availability import WORK_END, WORK_START, WORKING_WEEKDAYS, Calendar
from app.scheduling.shortlist_planner import OUTSIDE_HOURS, schedule_candidates
from app.scheduling.validator import validate_schedule
from app.schemas.scheduling import (
    ACTIVE_INTERVIEW_STATUSES,
    CandidatePreference,
    Interview,
    ShortlistedCandidate,
    Unavailability,
)

logger = logging.getLogger(__name__)

MAX_CANDIDATES = 20
MAX_WEEKS = 2
KIT_WORKERS = 4
_DAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


def fmt_day(day: date) -> str:
    return f"{_DAYS[day.weekday()]} {day:%d/%m}"


def fmt_dt(moment: datetime) -> str:
    return f"{_DAYS[moment.weekday()]} {moment:%d/%m %H:%M}"


def _labels(items: list[dict]) -> str:
    return ", ".join(u["candidate_label"] for u in items)


class ShortlistScheduling(Workflow):
    name = "schedule_shortlist"

    def __init__(self, kit_writer_factory: Callable[[], KitWriter], kit_store: KitStore | None = None):
        self.kit_writer_factory = kit_writer_factory
        self.kit_store = kit_store

    # ---- Planner ----

    def plan(self, params: dict) -> list[StepDef]:
        steps = [
            StepDef("shortlist", "Shortlist", "plan", self._shortlist),
            StepDef("criteria", "Critères d'évaluation", "plan", self._criteria),
            StepDef("assessors", "Évaluateurs qualifiés", "plan", self._assessors),
            StepDef("availability", "Disponibilités", "plan", self._availability),
            StepDef("schedule", "Planning", "plan", self._schedule),
            StepDef("create", "Création des entretiens", "after_approval", self._create),
        ]
        if params.get("with_kits", True):
            steps.append(StepDef("kits", "Kits d'entretien", "after_approval", self._kits))
        return steps

    # ---- Replanner ----

    def replan(self, step_id: str, result: StepResult, ctx: RunContext) -> Replan | None:
        state = ctx.state
        if step_id != "schedule" or not state.get("unplaced"):
            return None
        # Hours outside working time: more days will not help, the candidate must be asked.
        hopeless = [u for u in state["unplaced"] if u["code"] == OUTSIDE_HOURS]
        others = [u for u in state["unplaced"] if u["code"] != OUTSIDE_HOURS]
        parts = []
        if others and state["weeks"] < MAX_WEEKS:
            state["weeks"] += 1
            parts.append(f"pas de créneau pour {_labels(others)} : recherche étendue à la semaine suivante")
            to_ask = hopeless
        else:
            to_ask = hopeless + others
        if to_ask:
            state["ask_candidate"] += to_ask
            parts.append(f"{_labels(to_ask)} : à contacter pour {'ses' if len(to_ask) == 1 else 'leurs'} "
                         f"disponibilités")
        state["unplaced"] = []
        summary = " ; ".join(parts)
        return Replan(summary[0].upper() + summary[1:] + ".", "schedule")

    def signature(self, state: dict) -> list:
        placed = sorted([i["application_id"], i["start"], sorted(s["assessor_id"] for s in i["assessors"])]
                        for i in state.get("placed", []))
        asked = sorted(u["application_id"] for u in state.get("ask_candidate", []))
        return [placed, asked]

    def recheck(self, ctx: RunContext) -> list[str]:
        """The approved proposal against fresh data: shortlist, interviews, absences, holidays, preferences."""
        state, user, backend = ctx.state, ctx.user, ctx.backend
        shortlist = {c.application_id for c in backend.get_shortlist(user, ctx.params["recruitment_id"])}
        problems = [f"{c['candidate_label']} n'est plus dans la shortlist."
                    for c in state["candidates"] if c["application_id"] not in shortlist]
        return problems + validate_schedule(
            placed=[Interview.model_validate(i) for i in state["placed"]],
            to_contact=[u["application_id"] for u in state["ask_candidate"]],
            candidates=[ShortlistedCandidate.model_validate(c) for c in state["candidates"]],
            criteria=state["criteria"], duration_minutes=state["duration"], max_per_day=state["max_per_day"],
            assessors=backend.get_assessors(user), existing=backend.get_interviews(user),
            unavailability=backend.get_unavailability(user), closed_days=backend.get_closed_days(user),
            preferences=backend.get_candidate_preferences(user), today=ctx.today)

    # ---- plan steps ----

    def _shortlist(self, ctx: RunContext) -> StepResult:
        rid = ctx.params["recruitment_id"]
        shortlist = ctx.backend.get_shortlist(ctx.user, rid)
        if not shortlist:
            return StepResult("finished", "la shortlist de ce recrutement est vide.")
        busy = {i.application_id for i in ctx.backend.get_interviews(ctx.user)
                if i.recruitment_id == rid and (i.status in ACTIVE_INTERVIEW_STATUSES
                                                or i.status == "needs_rescheduling")}
        todo = sorted((c for c in shortlist if c.application_id not in busy), key=lambda c: c.rank)
        done = [c.candidate_label for c in shortlist if c.application_id in busy]
        ctx.state["already_scheduled"] = done
        if not todo:
            return StepResult("finished", f"les {len(shortlist)} candidats shortlistés ont déjà un entretien.")
        if len(todo) > MAX_CANDIDATES:
            return StepResult("failed", f"{len(todo)} candidats : au-delà de {MAX_CANDIDATES}, planifiez par lots.")
        ctx.state["candidates"] = [c.model_dump(mode="json") for c in todo]
        extra = f" ({len(done)} déjà planifié(s))" if done else ""
        return StepResult("done", f"{len(todo)} candidat(s) à planifier{extra}.")

    def _criteria(self, ctx: RunContext) -> StepResult:
        template = ctx.backend.get_interview_template(ctx.user, ctx.params["recruitment_id"])
        if not template.criteria:
            return StepResult("failed", "aucun critère d'évaluation n'est défini pour ce recrutement.")
        duration = ctx.params.get("duration_minutes") or template.duration_minutes
        ctx.state.update(criteria=template.criteria, duration=duration, interview_type=template.interview_type,
                         max_per_day=template.max_per_assessor_per_day, job_title=template.job_title)
        return StepResult("done", f"{', '.join(template.criteria)} · {duration} min.")

    def _assessors(self, ctx: RunContext) -> StepResult:
        assessors = ctx.backend.get_assessors(ctx.user)
        qualified, missing = {}, []
        for criterion in ctx.state["criteria"]:
            ids = sorted(a.assessor_id for a in assessors if normalize(criterion) in {normalize(s) for s in a.skills})
            qualified[criterion] = ids
            if not ids:
                missing.append(criterion)
        if missing:
            return StepResult("failed", f"aucun évaluateur qualifié pour : {', '.join(missing)}. Ajoutez un "
                                        f"évaluateur ayant cette compétence, puis relancez.")
        names = {a.assessor_id: a.name for a in assessors}
        ctx.state.update(qualified=qualified, names=names)
        return StepResult("done", " · ".join(f"{c} : {', '.join(names[i] for i in ids)}"
                                             for c, ids in qualified.items()))

    def _availability(self, ctx: RunContext) -> StepResult:
        user, backend = ctx.user, ctx.backend
        wanted = {c["application_id"] for c in ctx.state["candidates"]}
        prefs = {k: v for k, v in backend.get_candidate_preferences(user).items() if k in wanted}
        unavailability = backend.get_unavailability(user)
        closed = sorted(d.isoformat() for d in backend.get_closed_days(user))
        ctx.state.update(
            interviews=[i.model_dump(mode="json") for i in backend.get_interviews(user)],
            unavailability=[u.model_dump(mode="json") for u in unavailability],
            closed_days=closed, preferences={k: v.model_dump(mode="json") for k, v in prefs.items()},
            weeks=1, placed=[], unplaced=[], ask_candidate=[])

        week = self._days(ctx, weeks=1, skip_past=False, skip_closed=False)
        notes = []
        for assessor_id in sorted({a for ids in ctx.state["qualified"].values() for a in ids}):
            away = [d for d in week if any(
                u.assessor_id == assessor_id and u.start <= datetime.combine(d, WORK_START)
                and u.end >= datetime.combine(d, WORK_END) for u in unavailability)]
            if away:
                notes.append(f"{ctx.state['names'][assessor_id]} absent {', '.join(fmt_day(d) for d in away)}")
        closed_week = [d for d in week if d.isoformat() in closed]
        if closed_week:
            notes.append(f"jour fermé : {', '.join(fmt_day(d) for d in closed_week)}")
        if prefs:
            notes.append(f"{len(prefs)} candidat(s) avec des préférences horaires")
        return StepResult("done", "; ".join(notes) + "." if notes else "aucune contrainte particulière.")

    def _schedule(self, ctx: RunContext) -> StepResult:
        state = ctx.state
        handled = {i["application_id"] for i in state["placed"]} | {u["application_id"]
                                                                    for u in state["ask_candidate"]}
        todo = [ShortlistedCandidate.model_validate(c) for c in state["candidates"]
                if c["application_id"] not in handled]
        calendar = Calendar([Interview.model_validate(i) for i in state["interviews"] + state["placed"]],
                            [Unavailability.model_validate(u) for u in state["unavailability"]])
        placed, unplaced = schedule_candidates(
            candidates=todo, criteria=state["criteria"], duration=timedelta(minutes=state["duration"]),
            qualified=state["qualified"], calendar=calendar,
            preferences={k: CandidatePreference.model_validate(v) for k, v in state["preferences"].items()},
            days=self._days(ctx, weeks=state["weeks"]), recruitment_id=ctx.params["recruitment_id"],
            max_per_day=state["max_per_day"], interview_type=state["interview_type"])
        state["placed"] += [i.model_dump(mode="json") for i in placed]
        state["unplaced"] = [{"application_id": c.application_id, "candidate_label": c.candidate_label,
                              "code": code, "reason": reason} for c, code, reason in unplaced]
        total = len(state["placed"])
        if state["unplaced"]:
            details = "; ".join(f"{u['candidate_label']} : {u['reason']}" for u in state["unplaced"])
            return StepResult("blocked", f"{total} entretien(s) placé(s), {len(state['unplaced'])} sans créneau "
                                         f"({details}).")
        text = f"{total} entretien(s) proposé(s)"
        if state["placed"]:
            starts = sorted(datetime.fromisoformat(i["start"]) for i in state["placed"])
            text += f", du {fmt_dt(starts[0])} au {fmt_dt(starts[-1])}"
        if state["ask_candidate"]:
            text += f" ; {len(state['ask_candidate'])} candidat(s) à contacter pour leurs disponibilités"
        return StepResult("done", text + ".")

    @staticmethod
    def _days(ctx: RunContext, weeks: int, skip_past: bool = True, skip_closed: bool = True) -> list[date]:
        first = date.fromisoformat(ctx.params["week_start"])  # a Sunday
        closed = set(ctx.state.get("closed_days", []))
        days = [first + timedelta(days=n) for n in range(7 * weeks)]
        return [d for d in days if d.weekday() in WORKING_WEEKDAYS
                and not (skip_past and d <= ctx.today) and not (skip_closed and d.isoformat() in closed)]

    # ---- after approval ----

    def _create(self, ctx: RunContext) -> StepResult:
        planned = [Interview.model_validate(i) for i in ctx.state["placed"]]
        if not planned:
            ctx.state["created"] = {}
            return StepResult("done", "aucun entretien à créer (tous les candidats seront contactés).")
        suffix = ctx.run_id.removeprefix("run_")[:8].upper()
        interviews = [i.model_copy(update={"interview_id": f"INT-{suffix}-{n}"})
                      for n, i in enumerate(planned, start=1)]
        result = ctx.backend.create_interviews(ctx.user, interviews, idempotency_key=ctx.run_id)
        if "created" in result:  # real backend: its own interview ids; it invites the candidates itself
            ctx.state["created"] = dict(result["created"])
            return StepResult("done", f"{len(result['created'])} entretien(s) créé(s) dans le backend, "
                                      f"invitations envoyées par le backend.")
        ctx.state["created"] = {i.application_id: i.interview_id for i in interviews}
        return StepResult("done", f"{len(interviews)} entretien(s) créé(s) au statut « proposé », "
                                  f"{result.get('notifications_sent', 0)} évaluateur(s) prévenu(s).")

    def _kits(self, ctx: RunContext) -> StepResult:
        state = ctx.state
        candidates = [ShortlistedCandidate.model_validate(c) for c in state["candidates"]]
        slots = {i["application_id"]: fmt_dt(datetime.fromisoformat(i["start"])) for i in state["placed"]}
        criteria, job_title = state["criteria"], state["job_title"]

        drafts: dict[str, tuple] = {}
        try:
            writer = self.kit_writer_factory()
        except Exception as exc:  # e.g. no API key: every kit uses the template
            logger.warning("kit writer unavailable: %s", type(exc).__name__)
            writer = None
        if writer is not None:
            pool = ThreadPoolExecutor(max_workers=KIT_WORKERS)
            futures = {pool.submit(writer.write, c, criteria, job_title): c for c in candidates}
            finished, _ = wait(futures, timeout=ctx.time_left())
            pool.shutdown(wait=False, cancel_futures=True)  # slow calls are abandoned, not awaited
            for future in finished:
                candidate = futures[future]
                try:
                    drafts[candidate.application_id] = check_draft(future.result(), criteria, candidate.language)
                except Exception as exc:
                    logger.warning("kit for %s failed: %s", candidate.application_id, type(exc).__name__)

        kits = []
        for c in candidates:
            if c.application_id in drafts:
                draft, notes = drafts[c.application_id]
                by, note = "ai", "; ".join(dict.fromkeys(notes)) or None
            else:
                draft, by, note = template_kit(c, criteria), "template", "modèle type (IA indisponible ou trop lente)"
            kits.append(InterviewKit(application_id=c.application_id, candidate_label=c.candidate_label,
                                     language=c.language, interview_id=state.get("created", {}).get(c.application_id),
                                     slot=slots.get(c.application_id), summary=draft.summary,
                                     focus_points=draft.focus_points, questions=draft.questions,
                                     generated_by=by, note=note))
        state["kits"] = [k.model_dump(mode="json") for k in kits]
        delivered = self.kit_store.save(ctx.params["recruitment_id"], kits) if self.kit_store else 0
        ai = sum(1 for k in kits if k.generated_by == "ai")
        text = f"{len(kits)} kit(s) prêt(s)"
        if ai < len(kits):
            text += f" ({ai} par l'IA, {len(kits) - ai} avec le modèle type)"
        if delivered:
            text += f", visibles par les évaluateurs de {delivered} entretien(s)"
        return StepResult("done", text + ".")
