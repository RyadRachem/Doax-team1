"""Public magic-link endpoints for candidates (no Doxa login/screen required)."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.actions.candidate_magic_link import verify_magic_token
from app.core.permissions import Role, UserContext
from urllib.parse import parse_qs

router = APIRouter(prefix="/public/interviews", tags=["Candidate Magic-Link (email buttons)"])


class RescheduleRequestIn(BaseModel):
    message: str = Field(..., min_length=3, max_length=500)


from fastapi.responses import HTMLResponse
from app.tools.backend_client import MockBackendClient
from app.database.connection import connect
from app.schemas.scheduling import Interview


def target(request, token, purpose):
    data = verify_magic_token(token)
    if not data or data["purpose"] != purpose:
        raise HTTPException(401,"Invalid or expired link")
    backend = request.app.state.backend
    if not isinstance(backend,MockBackendClient):
        raise HTTPException(503,"Backend candidate link contract unavailable")
    with connect(backend.db_path) as db:
        row = db.execute("SELECT payload FROM mock_interviews WHERE interview_id=?", (data["iid"],)).fetchone()
    if not row:
        raise HTTPException(404)
    iv = Interview.model_validate_json(row["payload"])
    if iv.application_id != data["aid"] or iv.status in {"cancelled","completed"}:
        raise HTTPException(404)
    if data.get("version") is not None and data["version"] != iv.version:
        raise HTTPException(409,"Expired slot")
    return iv


@router.get("/{token}")
@router.get("/{token}/confirm")
@router.get("/{token}/reschedule-request")
def view_magic_link(token: str, request: Request):
    confirm = request.url.path.endswith("/confirm")
    iv = target(request,token,"confirm" if confirm else "request")
    if "text/html" not in request.headers.get("accept",""):
        return {"interview_id":iv.interview_id,"start":iv.start.isoformat(),"end":iv.end.isoformat()}
    en = iv.candidate_language=="en"
    label = (("Confirm my slot" if en else "Confirmer mon créneau") if confirm else
             ("Request another time" if en else "Demander un autre créneau"))
    field = "" if confirm else '<textarea required name="message" minlength="3" maxlength="500"></textarea>'
    route = "confirm" if confirm else "reschedule-request"
    return HTMLResponse(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
    <title>Doxa</title><main><h1>{label}</h1><p>{iv.start:%Y-%m-%d %H:%M} · Africa/Algiers</p>
    <form method="post" action="/public/interviews/{token}/{route}">{field}<button>{label}</button></form></main>""",
        headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer",
                 "Content-Security-Policy":"default-src 'none'; form-action 'self'; frame-ancestors 'none'"})


@router.post("/{token}/confirm")
def confirm_attendance(token: str, request: Request):
    iv = target(request,token,"confirm")
    if iv.status not in {"scheduled","proposed","confirmed"}:
        raise HTTPException(409)
    with connect(request.app.state.backend.db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM mock_interviews WHERE interview_id=?", (iv.interview_id,)).fetchone()
        current = Interview.model_validate_json(row["payload"])
        if current != iv:
            raise HTTPException(409)
        if not iv.candidate_confirmed:
            iv.candidate_confirmed = True
            iv.version += 1
            db.execute("UPDATE mock_interviews SET payload=? WHERE interview_id=?",
                       (iv.model_dump_json(),iv.interview_id))
    return {"status":"confirmed"}


@router.post("/{token}/reschedule-request")
async def request_reschedule(token: str, request: Request):
    iv = target(request,token,"request")
    try:
        mime = request.headers.get("content-type","").split(";")[0]
        if mime == "application/json":
            raw = await request.json()
        elif mime == "application/x-www-form-urlencoded":
            values = parse_qs((await request.body()).decode("utf-8"),max_num_fields=1)
            raw = {"message":values.get("message",[None])[0]}
        else:
            raise HTTPException(415)
        body = RescheduleRequestIn.model_validate(raw)
    except ValueError:
        raise HTTPException(422,"Invalid request") from None
    # Only the explicit demo fixture owns rec-1. Never impersonate an evaluator in HTTP mode.
    owner = UserContext(user_id="rec-1",role=Role.recruiter)
    # CandidateRescheduleRequest.clean reduces free text before any draft is stored.
    outcome = request.app.state.actions.prepare(owner, f"cand-{iv.interview_id}",
        "candidate_reschedule_request", {"interview_id":iv.interview_id,"requested_message":body.message})
    if "text/html" in request.headers.get("accept",""):
        if outcome.status!="ready":
            raise HTTPException(409,"Request unavailable")
        return HTMLResponse("Request received. Your appointment has not changed." if iv.candidate_language=="en"
                            else "Demande reçue. Votre rendez-vous reste inchangé.",headers={"Cache-Control":"no-store"})
    return {"status":outcome.status,"pending_action_id":outcome.card.action_id if outcome.card else None}
