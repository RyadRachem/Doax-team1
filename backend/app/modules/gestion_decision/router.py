from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.scope import CurrentScope
from app.models import User
from app.modules.gestion_decision import service
from app.modules.gestion_decision.schemas import (
    CloseIn,
    CandidateEvaluations,
    ComparisonOut,
    ComplementaryCreate,
    ComplementaryOut,
    DecisionCreate,
    DecisionOut,
    ReasonIn,
    RequestStateOut,
    SynthesisOut,
    SynthesisUpdate,
    VersionOnly,
)
from app.services.permissions import require_permission


def _p(action: str):
    return Annotated[User, Depends(require_permission(action))]


router = APIRouter(tags=["gestion_decision"], dependencies=[Depends(get_current_user)])


# ---- stage 7 -> 8 ----


@router.post("/evaluation/requests/{request_id}/complete", response_model=RequestStateOut)
def complete_evaluation(
    request_id: str,
    body: VersionOnly,
    actor: _p("evaluation.complete_stage"),
    scope: CurrentScope,
    db: DbSession,
):
    """Internal evaluator: every interview is evaluated or cancelled, hand over to the recruiter."""
    return service.complete_evaluation(db, scope, actor, request_id, body.version)


# ---- stage 8: submitted evaluations, comparison, synthesis ----


@router.get("/requests/{request_id}/evaluations", response_model=list[CandidateEvaluations])
def request_evaluations(
    request_id: str,
    _: _p("evaluation.read_submitted"),
    scope: CurrentScope,
    db: DbSession,
    application_id: str | None = None,
):
    return service.evaluations(db, scope, request_id, application_id)


@router.get("/requests/{request_id}/comparison", response_model=ComparisonOut)
def comparison(
    request_id: str, _: _p("evaluation.read_submitted"), scope: CurrentScope, db: DbSession
):
    return service.comparison(db, scope, request_id)


@router.get("/requests/{request_id}/synthesis", response_model=SynthesisOut)
def get_synthesis(request_id: str, _: _p("synthesis.read"), scope: CurrentScope, db: DbSession):
    return service.get_synthesis(db, scope, request_id)


@router.get("/requests/{request_id}/syntheses", response_model=list[SynthesisOut])
def list_syntheses(request_id: str, _: _p("synthesis.read"), scope: CurrentScope, db: DbSession):
    return service.list_syntheses(db, scope, request_id)


@router.post("/requests/{request_id}/synthesis", response_model=SynthesisOut, status_code=201)
def create_synthesis(
    request_id: str, actor: _p("synthesis.write"), scope: CurrentScope, db: DbSession
):
    return service.create_synthesis(db, scope, actor, request_id)


@router.patch("/requests/{request_id}/synthesis", response_model=SynthesisOut)
def update_synthesis(
    request_id: str,
    body: SynthesisUpdate,
    actor: _p("synthesis.write"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.update_synthesis(db, scope, actor, request_id, body)


@router.post("/requests/{request_id}/synthesis/forward", response_model=SynthesisOut)
def forward_synthesis(
    request_id: str,
    body: VersionOnly,
    actor: _p("synthesis.write"),
    scope: CurrentScope,
    db: DbSession,
):
    """Stage 8 -> 9: HR and the manager are notified."""
    return service.forward_synthesis(db, scope, actor, request_id, body.version)


# ---- stage 9: final decision ----


@router.get("/requests/{request_id}/decision", response_model=DecisionOut)
def current_decision(request_id: str, _: _p("decision.read"), scope: CurrentScope, db: DbSession):
    return service.current_decision(db, scope, request_id)


@router.get("/requests/{request_id}/decisions", response_model=list[DecisionOut])
def list_decisions(request_id: str, _: _p("decision.read"), scope: CurrentScope, db: DbSession):
    return service.list_decisions(db, scope, request_id)


@router.post("/requests/{request_id}/decision", response_model=DecisionOut, status_code=201)
def propose_decision(
    request_id: str,
    body: DecisionCreate,
    actor: _p("decision.propose"),
    scope: CurrentScope,
    db: DbSession,
):
    """HR or the manager proposes: hire one or more evaluated candidates, or hire nobody. The
    proposer's side is validated at once; the decision applies when the other side validates."""
    return service.propose_decision(db, scope, actor, request_id, body)


@router.post("/requests/{request_id}/decision/validate", response_model=DecisionOut)
def validate_decision(
    request_id: str,
    body: VersionOnly,
    actor: _p("decision.validate"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.validate_decision(db, scope, actor, request_id, body.version)


@router.post("/requests/{request_id}/decision/refuse", response_model=DecisionOut)
def refuse_decision(
    request_id: str,
    body: ReasonIn,
    actor: _p("decision.validate"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.refuse_decision(db, scope, actor, request_id, body.version, body.reason)


# ---- stage 9 -> 7: complementary evaluation ----


@router.post(
    "/requests/{request_id}/complementary-evaluations",
    response_model=list[ComplementaryOut],
    status_code=201,
)
def request_complementary(
    request_id: str,
    body: ComplementaryCreate,
    actor: _p("complementary.request"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.request_complementary(db, scope, actor, request_id, body)


@router.get(
    "/requests/{request_id}/complementary-evaluations", response_model=list[ComplementaryOut]
)
def list_complementary(
    request_id: str, _: _p("complementary.read"), scope: CurrentScope, db: DbSession
):
    return service.list_complementary(db, scope, request_id)


# ---- closing and cancelling ----


@router.post("/requests/{request_id}/close", response_model=RequestStateOut)
def close_request(
    request_id: str,
    body: CloseIn,
    actor: _p("request.close"),
    scope: CurrentScope,
    db: DbSession,
):
    """HR officially records the decision validated by both sides (hired / not selected) and closes."""
    return service.close_request(db, scope, actor, request_id, body.version, body.justification)


@router.post("/requests/{request_id}/cancel", response_model=RequestStateOut)
def cancel_request(
    request_id: str,
    body: ReasonIn,
    actor: _p("request.cancel"),
    scope: CurrentScope,
    db: DbSession,
):
    """The manager withdraws a request not yet approved; HR stops an approved recruitment before
    its final decision (planned interviews must be cancelled first)."""
    return service.cancel_request(db, scope, actor, request_id, body.version, body.reason)
