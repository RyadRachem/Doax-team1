"""Workflow: organise the shortlist's interviews with a team of agents (supervisor + specialists).

Plan (before approval): one step, "orchestrate": the supervisor delegates to the evaluation plan, staffing and
scheduling agents, adapts to what they return, and submits a plan that must pass the validator.
After approval: the same steps as the code workflow: create the interviews, then interview kits (kit agents in
parallel), delivered to each assessor.
If the agents do not reach a valid proposal, ScheduleShortlist falls back to the code workflow.
"""

from collections.abc import Callable
from datetime import datetime

from app.agents.shortlist_crew import ShortlistCrew
from app.orchestration.engine import Replan, RunContext, StepDef, StepResult
from app.orchestration.kit_store import KitStore
from app.orchestration.kits import KitWriter
from app.orchestration.shortlist import ShortlistScheduling, fmt_dt


class OrchestratedShortlistScheduling(ShortlistScheduling):
    name = "orchestrated_shortlist"
    plan_seconds = 240

    def __init__(self, model_factory: Callable, kit_writer_factory: Callable[[], KitWriter],
                 kit_store: KitStore | None = None):
        super().__init__(kit_writer_factory, kit_store)
        self.model_factory = model_factory

    def plan(self, params: dict) -> list[StepDef]:
        steps = [StepDef("orchestrate", "Orchestration multi-agents", "plan", self._orchestrate),
                 StepDef("create", "Création des entretiens", "after_approval", self._create)]
        if params.get("with_kits", True):
            steps.append(StepDef("kits", "Kits d'entretien", "after_approval", self._kits))
        return steps

    def replan(self, step_id: str, result: StepResult, ctx: RunContext) -> Replan | None:
        return None  # the supervisor replans by itself, inside the step

    def _orchestrate(self, ctx: RunContext) -> StepResult:
        crew = ShortlistCrew(ctx, self.model_factory)
        outcome = crew.supervisor().run(crew.task())
        if ctx.state.get("nothing_to_do"):
            return StepResult("finished", ctx.state["nothing_to_do"])
        if outcome.final and outcome.final.get("status") == "submitted":
            placed = ctx.state["placed"]
            text = f"{len(placed)} entretien(s) proposé(s)"
            if placed:
                starts = sorted(datetime.fromisoformat(i["start"]) for i in placed)
                text += f", du {fmt_dt(starts[0])} au {fmt_dt(starts[-1])}"
            if ctx.state["ask_candidate"]:
                text += f" ; {len(ctx.state['ask_candidate'])} candidat(s) à contacter"
            return StepResult("done", text + ".")
        reason = outcome.error or (outcome.report.reason if outcome.report else "arrêt sans proposition")
        return StepResult("failed", f"le superviseur n'a pas abouti ({reason}).")
