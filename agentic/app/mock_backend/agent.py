"""Authenticated host adapter for the local V4 mock. No development identity headers."""
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.audit import Audit, identity, install_runs
from app.guardrails import RateLimit, input_check, install_errors
from .tools import ReviewTools


class Request(BaseModel):
    request: str = Field(min_length=1, max_length=4000)


class Revision(Request):
    content: str = Field(min_length=1, max_length=4000)
    expected_version: int = Field(ge=1)


def create_app(backend, authenticate):
    app = FastAPI()
    install_errors(app)
    limiter = RateLimit()
    audit = Audit(backend.path)

    def recruiter(actor=Depends(authenticate)):
        if identity(actor)[1] != "recruiter":
            raise HTTPException(403)
        limiter.check(identity(actor)[0])
        return actor

    install_runs(app, audit, recruiter)

    def tools(actor):
        return ReviewTools(backend, authorized_recruitments=actor.authorized_recruitments)

    @app.post("/agent/recruitments/{recruitment_id}/consistency")
    def consistency(recruitment_id: str, body: Request, actor=Depends(recruiter)):
        input_check(body.request)
        run = audit.start(actor, body.request)
        try:
            with run.execute("check_consistency", {"recruitment_id":recruitment_id}) as result:
                report = tools(actor).check_consistency(recruitment_id)
                result["summary"] = f"{len(report['warnings'])} warnings"
                return dict(run_id=run.id, report=report)
        except LookupError:
            raise HTTPException(404) from None

    @app.post("/agent/history/{entity}/{id}")
    def history(entity: str, id: str, body: Request, actor=Depends(recruiter)):
        input_check(body.request)
        run = audit.start(actor, body.request)
        try:
            with run.execute("get_version_history", {"entity":entity,"id":id}) as result:
                rows = tools(actor).get_version_history(entity,id)
                result["summary"] = f"{len(rows)} versions"
                return dict(run_id=run.id, history=rows)
        except LookupError:
            raise HTTPException(404) from None

    @app.post("/agent/recruitments/{recruitment_id}/posting-actions")
    def propose(recruitment_id: str, body: Revision, actor=Depends(recruiter)):
        input_check(body.request)
        input_check(body.content,4000)
        try:
            current = tools(actor).get_version_history("posting", recruitment_id)[-1]
        except LookupError:
            raise HTTPException(404) from None
        if current["version"] != body.expected_version or not body.content.strip():
            raise HTTPException(409)
        params = dict(recruitment_id=recruitment_id, expected_version=body.expected_version)
        run = audit.start(actor, body.request, pending=("revise_posting", [params,body.content]))
        run.action("propose_posting", params, "Awaiting confirmation")
        return dict(status="pending", run_id=run.id, pending_action_id=run.key, preview=body.content, **params)

    @app.post("/agent/posting-actions/{key}/confirm")
    def confirm(key: str, actor=Depends(recruiter)):
        try:
            run, (params, content) = audit.claim(actor, key, "revise_posting")
            with run.execute("revise_posting", params) as result:
                recruitment = params["recruitment_id"]
                tools(actor).get_version_history("posting", recruitment)
                version = backend.publish("posting", recruitment, content, identity(actor)[0],
                                          expected=params["expected_version"])
                result["summary"] = f"Posting v{version} saved. HR approval required."
                return dict(run_id=run.id, version=version)
        except (PermissionError, LookupError):
            raise HTTPException(404) from None
        except ValueError:
            raise HTTPException(409) from None

    return app
