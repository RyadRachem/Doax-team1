"""The generic engine, with small toy workflows: every branch of the executor and replanner."""

from datetime import date

import pytest

from app.core.exceptions import InvalidStateError, NotFoundError, StaleDataError
from app.core.permissions import Role, UserContext
from app.database.connection import init_db
from app.orchestration.engine import (
    Engine,
    EngineLimits,
    Replan,
    RunStatus,
    RunStore,
    StepDef,
    StepResult,
    StepStatus,
    Workflow,
    trace,
)

USER = UserContext(user_id="eval-1", role=Role.internal_evaluator)
OTHER = UserContext(user_id="rec-1", role=Role.recruiter)


class Toy(Workflow):
    """search -> pick (blocked until `needed` replans) || write -> extra"""

    name = "toy"

    def __init__(self, needed_replans=0, give_up=False, fail_at=None, crash_at=None, stale_at=None,
                 finish_early=False):
        self.needed, self.give_up = needed_replans, give_up
        self.fail_at, self.crash_at, self.stale_at, self.finish_early = fail_at, crash_at, stale_at, finish_early
        self.writes = 0

    def plan(self, params):
        return [StepDef("search", "Recherche", "plan", self._search),
                StepDef("pick", "Choix", "plan", self._pick),
                StepDef("write", "Écriture", "after_approval", self._write),
                StepDef("extra", "Suite", "after_approval", self._extra)]

    def _check(self, step):
        if self.crash_at == step:
            raise RuntimeError("boom")
        if self.stale_at == step:
            raise StaleDataError("changé")
        if self.fail_at == step:
            return StepResult("failed", "impossible")
        return None

    def _search(self, ctx):
        if self.finish_early:
            return StepResult("finished", "rien à faire")
        ctx.state.setdefault("tries", 0)
        return self._check("search") or StepResult("done", "trouvé")

    def _pick(self, ctx):
        ctx.state["tries"] += 1
        if ctx.state["tries"] <= self.needed:
            return StepResult("blocked", f"essai {ctx.state['tries']} sans solution")
        return self._check("pick") or StepResult("done", "choisi")

    def _write(self, ctx):
        self.writes += 1
        return self._check("write") or StepResult("done", "écrit")

    def _extra(self, ctx):
        return self._check("extra") or StepResult("done", "fini")

    def replan(self, step_id, result, ctx):
        return None if self.give_up else Replan("on élargit", "pick")

    def signature(self, state):
        return [state.get("tries")]


@pytest.fixture
def make(tmp_path):
    def _make(workflow, **limits):
        db = str(tmp_path / "e.db")
        init_db(db)
        return Engine(RunStore(db), backend=None, workflows={"toy": workflow}, limits=EngineLimits(**limits),
                      today=lambda: date(2026, 12, 21))
    return _make


def test_happy_path_pauses_then_completes(make):
    wf = Toy()
    engine = make(wf)
    run = engine.start("toy", USER, {})
    assert run.status == RunStatus.awaiting_approval
    assert wf.writes == 0  # nothing written before approval
    assert [s.status for s in run.steps] == [StepStatus.done, StepStatus.done, StepStatus.pending, StepStatus.pending]
    done = engine.resume(run.id, USER)
    assert done.status == RunStatus.completed and wf.writes == 1
    assert engine.store.get(run.id, USER.user_id).status == RunStatus.completed  # saved


def test_replanner_retries_and_the_trace_shows_it(make):
    run = make(Toy(needed_replans=2)).start("toy", USER, {})
    assert run.status == RunStatus.awaiting_approval and run.replans == 2
    lines = trace(run)
    assert sum(line.startswith("↻") for line in lines) == 2 and sum(line.startswith("⚠") for line in lines) == 2


def test_replan_limit_stops_the_run(make):
    run = make(Toy(needed_replans=10), max_replans=3).start("toy", USER, {})
    assert run.status == RunStatus.stopped and "replanifications" in run.error


def test_step_limit_stops_the_run(make):
    run = make(Toy(needed_replans=10), max_step_executions=4, max_replans=50).start("toy", USER, {})
    assert run.status == RunStatus.stopped and run.step_executions == 4


def test_time_limit_stops_the_run(make):
    run = make(Toy(), plan_seconds=0).start("toy", USER, {})
    assert run.status == RunStatus.stopped


def test_no_alternative_means_failed_with_the_reason(make):
    run = make(Toy(needed_replans=1, give_up=True)).start("toy", USER, {})
    assert run.status == RunStatus.failed and "sans solution" in run.error


def test_failed_and_crashing_steps_end_the_run_cleanly(make):
    assert make(Toy(fail_at="search")).start("toy", USER, {}).status == RunStatus.failed
    crashed = make(Toy(crash_at="pick")).start("toy", USER, {})
    assert crashed.status == RunStatus.failed and "RuntimeError" in crashed.error


def test_finished_early_skips_the_rest(make):
    run = make(Toy(finish_early=True)).start("toy", USER, {})
    assert run.status == RunStatus.nothing_to_do
    assert [s.status for s in run.steps[1:]] == [StepStatus.skipped] * 3


def test_resume_only_once_and_only_by_the_owner(make):
    engine = make(Toy())
    run = engine.start("toy", USER, {})
    with pytest.raises(NotFoundError):
        engine.resume(run.id, OTHER)
    engine.resume(run.id, USER)
    with pytest.raises(InvalidStateError):
        engine.resume(run.id, USER)  # double click / replay


def test_stale_while_writing_is_reported(make):
    engine = make(Toy(stale_at="write"))
    run = engine.start("toy", USER, {})
    with pytest.raises(StaleDataError):
        engine.resume(run.id, USER)
    assert engine.store.get(run.id, USER.user_id).status == RunStatus.stale


def test_dry_plan_is_not_saved(make):
    engine = make(Toy())
    run = engine.dry_plan("toy", USER, {})
    with pytest.raises(NotFoundError):
        engine.store.get(run.id, USER.user_id)


def test_mark_stale_blocks_resume(make):
    engine = make(Toy())
    run = engine.start("toy", USER, {})
    engine.mark_stale(run.id, USER, "changé")
    with pytest.raises(InvalidStateError):
        engine.resume(run.id, USER)
