"""Orchestration engine: Planner -> Executor -> Replanner, with a pause for human approval.

    request ─► Planner: the workflow's steps for these parameters
                 │
                 ▼
             Executor: runs the "plan" steps one by one, keeps their results in the run state
                 │  a step is blocked? ─► Replanner: change the strategy, retry from a step (max N replans)
                 ▼
             PAUSE (awaiting_approval): the proposal is shown on a card. Nothing has changed yet.
                 │  user clicks Confirm (pending action from the action chatbot)
                 ▼
             Executor: runs the "after_approval" steps (write to the backend, then extra work) ─► completed

Limits (steps, replans, time) apply while planning. After approval every step runs to the end, because the
first one writes to the backend: stopping halfway would leave the work half done. Those steps bound their own
time instead (e.g. interview kits fall back to templates when the model is slow).

A run is saved in the database, so the pause can last (until the card expires) and the run can be inspected.
"""

import logging
import time as clock
import uuid
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from app.core.exceptions import AgentError, InvalidStateError, NotFoundError, StaleDataError
from app.core.permissions import UserContext
from app.database.connection import connect
from app.tools.backend_client import BackendClient

logger = logging.getLogger(__name__)

Phase = Literal["plan", "after_approval"]


class RunStatus(str, Enum):
    planning = "planning"
    awaiting_approval = "awaiting_approval"
    executing = "executing"
    completed = "completed"
    nothing_to_do = "nothing_to_do"
    failed = "failed"
    stopped = "stopped"        # a limit was reached
    stale = "stale"            # the data changed after the proposal


class StepStatus(str, Enum):
    pending = "pending"
    done = "done"
    blocked = "blocked"
    failed = "failed"
    skipped = "skipped"


class PlanStep(BaseModel):
    id: str
    title: str
    phase: Phase
    status: StepStatus = StepStatus.pending
    summary: str = ""
    attempts: int = 0


class RunEvent(BaseModel):
    """One line of the trace shown to the user ("what I did")."""

    kind: Literal["step", "replan", "pause", "resume", "stop", "agent", "fallback"]
    step_id: str | None = None
    status: str
    text: str
    at: str


class PlanRun(BaseModel):
    id: str
    workflow: str
    owner_id: str
    owner_role: str
    status: RunStatus
    params: dict
    steps: list[PlanStep]
    events: list[RunEvent] = Field(default_factory=list)
    state: dict = Field(default_factory=dict, description="Results of the steps (JSON only)")
    step_executions: int = 0
    replans: int = 0
    error: str | None = None
    action_id: str | None = None
    created_at: str
    updated_at: str


@dataclass
class StepResult:
    status: Literal["done", "blocked", "failed", "finished"]  # finished = nothing more to do, stop successfully
    summary: str


@dataclass
class Replan:
    summary: str      # what was changed, shown in the trace
    retry_step: str   # the step to run again (it and every step after it)


@dataclass
class RunContext:
    user: UserContext
    backend: BackendClient
    params: dict
    state: dict
    today: date
    run_id: str
    deadline: float
    log: Callable[[str, str], None] = lambda status, text: None  # (status, text) -> trace line

    def time_left(self) -> float:
        return max(0.0, self.deadline - clock.monotonic())


@dataclass
class StepDef:
    id: str
    title: str
    phase: Phase
    run: Callable[[RunContext], StepResult]


class Workflow(ABC):
    name: str
    plan_seconds: float | None = None  # overrides EngineLimits.plan_seconds (agents need more time)

    @abstractmethod
    def plan(self, params: dict) -> list[StepDef]:
        """Planner: the steps to run for these parameters, in order."""

    def replan(self, step_id: str, result: StepResult, ctx: RunContext) -> Replan | None:
        """Replanner: a step is blocked. Change the strategy in ctx.state and say what to retry, or give up."""
        return None

    @abstractmethod
    def signature(self, state: dict) -> list:
        """What approving would do (JSON-friendly). Same signature = same changes."""

    def recheck(self, ctx: "RunContext") -> list[str]:
        """At approval time, with fresh data: the problems that make the proposal invalid now (empty = still ok)."""
        return []


@dataclass
class EngineLimits:
    max_step_executions: int = 15
    max_replans: int = 3
    plan_seconds: float = 30
    after_approval_seconds: float = 120


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class RunStore:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def get(self, run_id: str, owner_id: str) -> PlanRun:
        with connect(self.db_path) as db:
            row = db.execute("SELECT payload FROM plan_runs WHERE id = ? AND owner_id = ?",
                             (run_id, owner_id)).fetchone()
        if row is None:
            raise NotFoundError("Exécution introuvable.")  # also when it belongs to someone else
        return PlanRun.model_validate_json(row["payload"])

    def insert(self, run: PlanRun) -> None:
        run.updated_at = _now()
        with connect(self.db_path) as db:
            db.execute("INSERT INTO plan_runs (id, owner_id, workflow, status, payload, updated_at) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (run.id, run.owner_id, run.workflow, run.status.value,
                                                     run.model_dump_json(), run.updated_at))

    def save(self, run: PlanRun) -> None:
        run.updated_at = _now()
        with connect(self.db_path) as db:
            db.execute("UPDATE plan_runs SET status = ?, payload = ?, updated_at = ? WHERE id = ?",
                       (run.status.value, run.model_dump_json(), run.updated_at, run.id))

    def transition(self, run: PlanRun, to: RunStatus, frm: RunStatus) -> bool:
        """Atomic: true for exactly one caller."""
        updated = run.model_copy(update={"status": to, "updated_at": _now()})
        with connect(self.db_path) as db:
            changed = db.execute("UPDATE plan_runs SET status = ?, payload = ?, updated_at = ? "
                                 "WHERE id = ? AND status = ?", (to.value, updated.model_dump_json(),
                                                                 updated.updated_at, run.id, frm.value)).rowcount
        if changed:
            run.status, run.updated_at = to, updated.updated_at
        return bool(changed)


class Engine:
    def __init__(self, store: RunStore, backend: BackendClient, workflows: dict[str, Workflow],
                 limits: EngineLimits | None = None, today: Callable[[], date] = date.today):
        self.store = store
        self.backend = backend
        self.workflows = workflows
        self.limits = limits or EngineLimits()
        self.today = today

    # ---- public ----

    def start(self, workflow_name: str, user: UserContext, params: dict) -> PlanRun:
        """Plan until the pause (or until it finishes, fails or hits a limit). Saved. Changes no data."""
        run = self._plan(workflow_name, user, params)
        self.store.insert(run)
        return run

    def dry_plan(self, workflow_name: str, user: UserContext, params: dict) -> PlanRun:
        """The same planning with fresh data, not saved: used at confirm time to detect changes."""
        return self._plan(workflow_name, user, params)

    def resume(self, run_id: str, user: UserContext) -> PlanRun:
        """After approval: run the remaining steps. Only one caller can resume a run."""
        run = self.store.get(run_id, user.user_id)
        if not self.store.transition(run, RunStatus.executing, frm=RunStatus.awaiting_approval):
            raise InvalidStateError(f"Cette exécution n'attend pas de validation (statut : {run.status.value}).")
        self._event(run, "resume", None, "ok", "Validation reçue : reprise de l'exécution.")
        workflow = self.workflows[run.workflow]
        ctx = self._context(run, user, self.limits.after_approval_seconds)
        self._execute(workflow, run, ctx, "after_approval", persist=True)
        if run.status == RunStatus.executing:
            run.status = RunStatus.completed
        self.store.save(run)
        if run.status == RunStatus.stale:
            raise StaleDataError(run.error or "Les données ont changé.")
        return run

    def recheck(self, run_id: str, user: UserContext) -> list[str]:
        run = self.store.get(run_id, user.user_id)
        ctx = self._context(run, user, self.limits.plan_seconds)
        return self.workflows[run.workflow].recheck(ctx)

    def merge_fallback(self, run: PlanRun, failed: PlanRun) -> None:
        """`run` replaced `failed`: its trace starts with what was tried before, then why it was replaced."""
        note = RunEvent(kind="fallback", status="ok", at=_now(),
                        text=f"Les agents n'ont pas abouti ({failed.error or failed.status.value}) : le "
                             f"planificateur de secours a pris le relais.")
        run.events = [*failed.events, note, *run.events]
        self.store.save(run)

    def mark_stale(self, run_id: str, user: UserContext, reason: str) -> None:
        run = self.store.get(run_id, user.user_id)
        if self.store.transition(run, RunStatus.stale, frm=RunStatus.awaiting_approval):
            run.error = reason
            self.store.save(run)

    def link_action(self, run_id: str, user: UserContext, action_id: str) -> None:
        run = self.store.get(run_id, user.user_id)
        run.action_id = action_id
        self.store.save(run)

    # ---- internals ----

    def _plan(self, workflow_name: str, user: UserContext, params: dict) -> PlanRun:
        workflow = self.workflows[workflow_name]
        now = _now()
        run = PlanRun(id=f"run_{uuid.uuid4().hex[:12]}", workflow=workflow_name, owner_id=user.user_id,
                      owner_role=user.role.value, status=RunStatus.planning, params=params,
                      steps=[PlanStep(id=s.id, title=s.title, phase=s.phase) for s in workflow.plan(params)],
                      created_at=now, updated_at=now)
        ctx = self._context(run, user, workflow.plan_seconds or self.limits.plan_seconds)
        self._execute(workflow, run, ctx, "plan", persist=False)
        if run.status == RunStatus.planning:
            run.status = RunStatus.awaiting_approval
            self._event(run, "pause", None, "ok", "Proposition prête : en attente de votre validation.")
        return run

    def _context(self, run: PlanRun, user: UserContext, seconds: float) -> RunContext:
        return RunContext(user=user, backend=self.backend, params=run.params, state=run.state, today=self.today(),
                          run_id=run.id, deadline=clock.monotonic() + seconds,
                          log=lambda status, text: self._event(run, "agent", None, status, text))

    def _execute(self, workflow: Workflow, run: PlanRun, ctx: RunContext, phase: Phase, persist: bool) -> None:
        """Executor. Sets run.status to failed / stopped / stale / nothing_to_do when it ends early."""
        defs = {d.id: d for d in workflow.plan(run.params)}
        order = [s for s in run.steps if s.phase == phase]
        enforce_limits = phase == "plan"
        i = 0
        while i < len(order):
            step = order[i]
            if step.status == StepStatus.done:  # already done before a restart
                i += 1
                continue
            if enforce_limits and run.step_executions >= self.limits.max_step_executions:
                return self._stop(run, "trop d'étapes")
            if enforce_limits and ctx.time_left() <= 0:
                return self._stop(run, "temps maximum dépassé")

            run.step_executions += 1
            step.attempts += 1
            try:
                result = defs[step.id].run(ctx)
            except StaleDataError as exc:
                step.status, step.summary = StepStatus.failed, exc.message
                self._event(run, "step", step.id, "failed", f"{step.title} : {exc.message}")
                run.status, run.error = RunStatus.stale, exc.message
                return
            except AgentError as exc:
                result = StepResult("failed", exc.message)
            except Exception as exc:  # a broken step must not crash the run
                logger.exception("step %s of run %s failed", step.id, run.id)
                result = StepResult("failed", f"Erreur interne ({type(exc).__name__}).")

            step.summary = result.summary
            self._event(run, "step", step.id, result.status, f"{step.title} : {result.summary}")

            if result.status == "done":
                step.status = StepStatus.done
                i += 1
            elif result.status == "finished":
                step.status = StepStatus.done
                for rest in run.steps:
                    if rest.status == StepStatus.pending:
                        rest.status = StepStatus.skipped
                run.status = RunStatus.nothing_to_do
                return
            elif result.status == "blocked":
                step.status = StepStatus.blocked
                if not enforce_limits:
                    run.status, run.error = RunStatus.failed, result.summary
                    return
                if run.replans >= self.limits.max_replans:
                    return self._stop(run, "nombre maximum de replanifications atteint")
                decision = workflow.replan(step.id, result, ctx)
                if decision is None:
                    run.status, run.error = RunStatus.failed, result.summary
                    return
                ids = [s.id for s in order]
                if decision.retry_step not in ids[:i + 1]:
                    raise ValueError(f"replan must retry a step already run, got {decision.retry_step}")
                run.replans += 1
                self._event(run, "replan", step.id, "ok", decision.summary)
                i = ids.index(decision.retry_step)
                for s in order[i:]:
                    s.status = StepStatus.pending
            else:
                step.status = StepStatus.failed
                run.status, run.error = RunStatus.failed, result.summary
                return
            if persist:
                self.store.save(run)

    def _stop(self, run: PlanRun, reason: str) -> None:
        run.status, run.error = RunStatus.stopped, f"Arrêt : {reason}."
        self._event(run, "stop", None, "stopped", run.error)

    @staticmethod
    def _event(run: PlanRun, kind, step_id, status: str, text: str) -> None:
        run.events.append(RunEvent(kind=kind, step_id=step_id, status=status, text=text, at=_now()))


def trace(run: PlanRun) -> list[str]:
    """The run's events as short lines for a card."""
    icons = {"done": "✓", "finished": "✓", "blocked": "⚠", "failed": "✗", "stopped": "■"}
    lines = []
    for e in run.events:
        if e.kind == "step":
            lines.append(f"{icons.get(e.status, '•')} {e.text}")
        elif e.kind == "replan":
            lines.append(f"↻ {e.text}")
        elif e.kind == "stop":
            lines.append(f"■ {e.text}")
        elif e.kind == "fallback":
            lines.append(f"↯ {e.text}")
        elif e.kind == "agent":
            prefix = {"delegate": "→", "report": "✓", "tool": "   ·", "thought": "   💭", "rejected": "✗",
                      "failed": "✗"}.get(e.status, "•")
            lines.append(f"{prefix} {e.text}")
    return lines

