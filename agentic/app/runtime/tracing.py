"""Attach native model calls to authenticated requests and trace actual pending actions."""
from time import time
from fastapi import Depends, Request, Response
from app.audit import Audit, Run, identity
from app.core.permissions import get_user_context
from contextvars import ContextVar
from app.guardrails import Budget, input_check

REQUEST_BUDGET = ContextVar("request_budget", default=None)


def take_step(*, tool=False):
    budget = REQUEST_BUDGET.get()
    if budget is not None:
        budget.take(tool=tool)


async def trace_request(request: Request, response: Response, user=Depends(get_user_context)):
    if request.method != "POST":
        yield
        return
    request.app.state.limiter.check(user.user_id)
    payload = await request.json()
    if not isinstance(payload,dict):
        from app.guardrails import Blocked
        raise Blocked("invalid_input")
    for field in ("message","instruction","recruitment"):
        if payload.get(field) is not None:
            input_check(payload[field])
    scenario = "orchestration" if request.url.path.startswith("/orchestrations") else "assistant"
    run = request.app.state.audit.start(user,payload.get("message") or payload.get("instruction") or scenario)
    response.headers["X-Agent-Run-Id"] = run.id
    token = REQUEST_BUDGET.set(Budget())
    try:
        with run.execute(scenario,{}) as result:
            yield
            result["summary"] = "Request processed"
    finally:
        REQUEST_BUDGET.reset(token)


def log_action(audit: Audit, user, action, phase: str):
    """Record metadata only. ActionService remains the only owner of the state transition."""
    uid,role = identity(user)
    if (uid,role)!=(action.owner_id,action.owner_role) or phase not in {"prepare","confirm","cancel"}:
        raise PermissionError()
    with audit.connect() as db:
        prior = db.execute("SELECT run_id FROM agent_runs WHERE pending_action_id=? AND user_id=? AND role=?",
                           (action.id,uid,role)).fetchone()
        if prior:
            run = Run(audit,prior["run_id"],action.id)
        else:
            from uuid import uuid4
            run = Run(audit,uuid4().hex,action.id)
            db.execute("""INSERT INTO agent_runs(run_id,user_id,role,request,status,pending_action_id,
                started_at) VALUES(?,?,?,?,?,?,?)""",(run.id,uid,role,action.action_type,"pending",action.id,time()))
        confirmed = phase=="confirm"
        status = action.status.value
        db.execute("""UPDATE agent_runs SET status=?,results_summary=?,confirmation_status=?,
            confirmed_by=?,confirmed_at=?,finished_at=? WHERE run_id=?""",
            ("pending" if phase=="prepare" else status,status,
             "confirmed" if confirmed else "cancelled" if phase=="cancel" else "pending",
             uid if confirmed else None,time() if confirmed else None,None if phase=="prepare" else time(),run.id))
    run.action(phase,{"action_type":action.action_type,"pending_action_id":action.id},status)
    return run.id
