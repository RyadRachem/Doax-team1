"""Read-only evidence API. Never trust a client-supplied role, stage, or application scope."""
from contextlib import closing
from dataclasses import replace
import re
import sqlite3
from typing import Annotated

from fastapi import Depends, FastAPI, Path
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.audit import Audit, install_runs
from app.limits import LIMITS, exclusive
from .answers import answer
from app.guardrails import Blocked, Budget, RateLimit, input_check, install_errors, output_check
from app.roles.access import AccessControl, Call
from app.roles.backend import BackendError
from app.extraction.profile import INTERN
from .criteria import ClarificationNeeded, parse_criteria
from .hybrid import search_by_criteria

CERTIFICATION = re.compile(r"\bcertifi(?:cat(?:e|ion)s?|é(?:e|s|es)?|ed)\b", re.I)
KINDS = {"professional_project": "professional", "academic_project": "academic",
         "training_only": "training", "mentioned_only": "mention"}


def evidence_kind(proof):
    """What the cited line documents. Internship and certification are read on the quoted line only."""
    if proof.evidence_type == "professional_project" and INTERN.search(proof.quotation):
        return "internship"
    if proof.evidence_type == "training_only" and CERTIFICATION.search(proof.quotation):
        return "certification"
    return KINDS[proof.evidence_type]


def citation(db, store, application, check):
    proof = check.evidence
    rows = db.execute("""SELECT id,first_line,last_line,excerpt FROM passages
        WHERE application=? AND document=? AND page=?""",
        (application,check.document_id,proof.page))
    for key, first, last, text in rows:
        for i, line in enumerate(text.splitlines()):
            if first+i > last or proof.chunk_id != f"p{proof.page}-l{first+i}":
                continue
            # Inline headings may be stripped by the chunker. Only highlight the indexed substring.
            if not line.strip() or not (line == proof.quotation or
                    (":" in proof.quotation and proof.quotation.partition(":")[2].strip() == line)):
                continue
            metadata = store.collection.get(ids=[key],include=["metadatas"])["metadatas"]
            if len(metadata) != 1:
                break
            meta = metadata[0]
            if (meta["application_id"],meta["document_id"],meta["page"],meta["line_start"],meta["line_end"]) != (
                    application,check.document_id,proof.page,first,last):
                break
            output_check(line)
            offset = sum(len(s) for s in text.splitlines(keepends=True)[:i])
            return dict(chunk_id=key, document_id=check.document_id, page=proof.page,
                        quotation=line,start=offset,end=offset+len(line))
    raise Blocked("invalid_citation")


def evidence(call, ids, allowed, *, store, encoder, path):
    try:
        criteria = parse_criteria(call.question)
    except ClarificationNeeded:
        raise Blocked("clarify_skills") from None
    if not criteria.skills or criteria.overall_minimum_months:
        raise Blocked("clarify_skills")
    if any(skill.name.casefold() not in allowed for skill in criteria.skills):
        raise Blocked("outside_rubric")
    # Only recognized, rubric-approved terms influence retrieval, never arbitrary message text.
    query = " ".join(s.name for s in criteria.skills if s.category != "excluded")
    if not query:
        raise Blocked("clarify_skills")
    results = []
    if not ids:
        return results
    hits = search_by_criteria(replace(criteria,query=query), authorized_ids=ids,
                              store=store, encoder=encoder, path=path)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        for hit in hits:
            if hit.application_id not in ids:
                raise Blocked("scope_violation")
            checks = []
            for check in hit.checks:
                if check.category == "excluded":
                    continue
                if check.skill.casefold() not in allowed:
                    raise Blocked("outside_rubric")
                item = dict(skill=check.skill,status=check.status)
                if check.evidence:
                    item["citation"] = citation(db,store,hit.application_id,check)
                    item["evidence_kind"] = evidence_kind(check.evidence)
                checks.append(item)
            if checks and (call.tool == "why_not" or any("citation" in c for c in checks)):
                results.append(dict(application_id=hit.application_id, checks=checks))
    return results


def create_app(backend, *, store, encoder, path, audit_path, per_minute=LIMITS.per_minute, llm=None):
    app = FastAPI(title="Authorized CV evidence")
    install_errors(app)
    control = AccessControl(backend)
    limiter = RateLimit(per_minute)
    audit = Audit(audit_path)
    bearer = HTTPBearer(auto_error=False)

    @app.exception_handler(BackendError)
    async def unavailable(_, exc):
        status = {"unauthenticated":401,"forbidden":403,"rate_limited":429}.get(exc.code,503)
        return JSONResponse(status_code=status,content={"error":"access_unavailable"})

    def authenticated(auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if not auth:
            raise BackendError("unauthenticated")
        me = control.identity(auth.credentials)
        limiter.check(me.id)
        return me

    install_runs(app,audit,authenticated)

    @app.get("/agent/tools/{request_id}")
    def available(request_id: Annotated[str,Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")],
                  me=Depends(authenticated), auth=Depends(bearer)):
        scope = control.scope(auth.credentials,me,request_id)
        return {"tools":control.available(scope)}

    @app.post("/agent/evidence")
    def execute(body: Call, me=Depends(authenticated), auth=Depends(bearer)):
        budget = Budget()
        budget.take()
        input_check(body.question,LIMITS.max_search)
        run = audit.start(me,body.question)
        params = body.model_dump(exclude={"question","tool"},exclude_none=True)
        with run.execute(body.tool,params) as result, exclusive(body.request_id):
            budget.take(tool=True)
            scope = control.authorize(auth.credentials,me,body)
            rows = evidence(body,*scope,store=store,encoder=encoder,path=path)
            budget.take()
            rendered = answer(body,rows,llm)
            budget.take()
            if control.authorize(auth.credentials,me,body) != scope:
                raise BackendError("forbidden")
            supported = any("citation" in c for row in rows for c in row["checks"])
            result["summary"] = f"{len(rows)} records" if supported else "No evidence found"
            return {"run_id":run.id,"results":rows,"no_evidence":not supported,**rendered}

    return app
