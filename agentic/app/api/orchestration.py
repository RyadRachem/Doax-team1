import json
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.assistant import chat_user
from app.runtime.tracing import trace_request, take_step
from app.guardrails import check_fields, Blocked
from app.core.exceptions import NotFoundError
from app.core.permissions import Role, UserContext, get_user_context, require_role
from app.orchestration.engine import Engine, PlanStep, RunEvent, RunStatus
from app.orchestration.kit_store import AssessorKit, KitStore
from app.orchestration.kits import InterviewKit
from app.runtime.action_service import ActionService
from app.schemas.actions import PendingActionCard

router = APIRouter(tags=["Orchestration (multi-step plans)"])

# When the run waits for a click but the card was closed, the card's status is the real one.
_CLOSED_CARD = {"cancelled", "expired", "superseded", "stale"}


class PlanRunOut(BaseModel):
    run_id: str
    workflow: str
    status: str
    params: dict
    steps: list[PlanStep]
    events: list[RunEvent]
    replans: int
    error: str | None = None
    action_id: str | None = None
    kits_ready: bool = False


class OrchestrationIn(BaseModel):
    recruitment: str = Field(..., min_length=1, max_length=200, description="Intitulé du poste ou référence")
    week_start: str | None = Field(None, description="Un jour de la semaine visée, AAAA-MM-JJ (défaut : semaine "
                                                     "prochaine)")
    duration_minutes: int | None = Field(None, ge=30, le=180)
    with_kits: bool = True
    instruction: str | None = Field(None, max_length=1000, description="Précision libre, ex. « évite Mehdi »")


class OrchestrationOut(BaseModel):
    status: str                      # ready | nothing_to_do | not_found | ambiguous | invalid | blocked | forbidden
    message: str
    options: list[str] = Field(default_factory=list)
    card: PendingActionCard | None = None
    run_id: str | None = None


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


def get_actions(request: Request) -> ActionService:
    return request.app.state.actions


def get_kit_store(request: Request) -> KitStore:
    return request.app.state.kit_store


def orchestrator_user(user: UserContext = Depends(get_user_context)) -> UserContext:
    require_role(user, Role.internal_evaluator, Role.recruiter)
    return user


@router.post("/orchestrations", response_model=OrchestrationOut, dependencies=[Depends(trace_request)])
def start_orchestration(body: OrchestrationIn, user: UserContext = Depends(orchestrator_user),
                        actions: ActionService = Depends(get_actions)):
    """The orchestrator's own entry point ("Organiser les entretiens"). Plans with the team of agents and returns
    the approval card. Nothing is created before the click on Confirm (POST /actions/{id}/confirm)."""
    # Each request is its own proposal: no information is carried over from an earlier one.
    take_step(tool=True)
    outcome = actions.prepare(user, f"orch-{uuid.uuid4().hex[:12]}", "schedule_shortlist",
                              body.model_dump(exclude_none=True))
    check_fields([outcome.message, outcome.options, outcome.card.model_dump(mode="json") if outcome.card else None])
    run_id = outcome.card.details_url.rsplit("/", 1)[1] if outcome.card and outcome.card.details_url else None
    return OrchestrationOut(status=outcome.status, message=outcome.message, options=outcome.options,
                            card=outcome.card, run_id=run_id)


@router.post("/orchestrations/stream", dependencies=[Depends(trace_request)])
def start_orchestration_stream(body: OrchestrationIn, user: UserContext = Depends(orchestrator_user),
                               actions: ActionService = Depends(get_actions)):
    def generate():
        yield f"event: status\ndata: {json.dumps({'event_schema_version': '1.0', 'stage': 'planning'})}\n\n"
        try:
            out = start_orchestration(body, user, actions)
        except Blocked as exc:
            yield f"event: error\ndata: {json.dumps({'event_schema_version':'1.0','error':exc.code})}\n\n"
            return
        if out.card is not None:
            yield f"event: card\ndata: {json.dumps({'event_schema_version': '1.0', 'card': out.card.model_dump(mode='json')}, ensure_ascii=False)}\n\n"
        yield f"event: done\ndata: {json.dumps({'event_schema_version': '1.0', 'result': out.model_dump(mode='json')}, ensure_ascii=False)}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@router.get("/orchestrations/{run_id}", response_model=PlanRunOut)
def get_run(run_id: str, user: UserContext = Depends(chat_user), engine: Engine = Depends(get_engine),
            actions: ActionService = Depends(get_actions)):
    """Where a plan stands: its steps, replans and status (owner only)."""
    run = engine.store.get(run_id, user.user_id)
    status = run.status.value
    if run.status == RunStatus.awaiting_approval and run.action_id:
        try:
            card_status = actions.store.get(run.action_id, user.user_id).status.value
        except NotFoundError:
            card_status = None
        if card_status in _CLOSED_CARD:
            status = card_status
    return PlanRunOut(run_id=run.id, workflow=run.workflow, status=status, params=run.params, steps=run.steps,
                      events=run.events, replans=run.replans, error=run.error, action_id=run.action_id,
                      kits_ready="kits" in run.state)


@router.get("/orchestrations/{run_id}/kits", response_model=list[InterviewKit])
def get_kits(run_id: str, user: UserContext = Depends(chat_user), engine: Engine = Depends(get_engine)):
    """Interview kits, once the plan was approved and executed (owner only for now)."""
    run = engine.store.get(run_id, user.user_id)
    return [InterviewKit.model_validate(k) for k in run.state.get("kits", [])]


@router.get("/assessor/interview-kits", response_model=list[AssessorKit], tags=["Assessor"])
def my_interview_kits(request: Request, user: UserContext = Depends(get_user_context),
                      kits: KitStore = Depends(get_kit_store)):
    """Operational assessor: the questions prepared for my interviews, only for the criteria I evaluate."""
    require_role(user, Role.assessor)
    return kits.for_assessor(user, request.app.state.backend)
