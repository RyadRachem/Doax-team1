"""Integration surface for Ryad's RequestAssistant and Fadoua's role comparison.

Load this module in the combined agent service. Keep the assistant's mock submission
and its development identity headers outside the authenticated preview API.
"""
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.exceptions import register_exception_handlers
from app.core.permissions import Role, UserContext
from app.audit import Audit, CURRENT, install_runs
from app.guardrails import RateLimit, check_fields, input_check, install_errors
from app.manager.interview import RequestAssistant
from app.manager.validation import build_review
from app.schemas.conversation import ConversationStatus, SendMessageIn, StartConversationIn
from app.schemas.recruitment import RecruitmentDraft

from .backend import BackendError, RoleBackend
from .comparison import Comparison, compare_roles
from .preview import RequestPreview, preview_request

BASE = "/manager/request-assistant/conversations"


class ManagerReview(BaseModel):
    request: RequestPreview
    warnings: list[str]
    comparison: Comparison | None
    comparison_error: str | None = None


class ManagerReply(BaseModel):
    run_id: str | None = None
    conversation_id: str
    status: ConversationStatus
    draft: RecruitmentDraft
    assistant_message: str
    review: ManagerReview | None = None
    mode: Literal["preview"] = "preview"


_ISSUES = {
    "title": ("job title", "intitulé du poste"),
    "reason": ("hiring reason", "motif du recrutement"),
    "start_date": ("start date (YYYY-MM-DD)", "date de début (AAAA-MM-JJ)"),
    "responsibilities": ("responsibilities", "missions"),
    "location": ("work location", "lieu de travail"),
    "headcount": ("headcount", "nombre de postes"),
    "position_allocation": ("one location per draft", "un lieu par brouillon"),
    "skill_name": ("skill name", "nom de compétence"),
    "duplicate_skill": ("duplicate skill", "compétence en double"),
    "skill_category": ("skill priority", "priorité des compétences"),
    "too_many_skills": ("up to 100 skills", "100 compétences au maximum"),
    "must_have_skill": ("at least one required skill", "au moins une compétence indispensable"),
}


def describe(review: ManagerReview, draft: RecruitmentDraft, language: str) -> str:
    fr = language == "fr"
    heading = "Brouillon" if fr else "Draft"
    lines = [" · ".join(filter(None, [heading, draft.job_title, draft.location,
                                     f"× {draft.headcount}" if draft.headcount else None]))]
    report = review.comparison
    if report is None:
        lines.append("Comparaison indisponible. Réessayez depuis le brouillon enregistré." if fr else
                     "Comparison unavailable. Retry from the saved draft.")
    elif not report.matches:
        lines.append("Aucune demande similaire trouvée dans votre historique accessible." if fr else
                     "No similar request found in your accessible history.")
    else:
        match = report.matches[0]
        title = match.posting_title if match.basis == "posting" else match.job_title
        statuses = {"closed": "clôturée", "approved": "approuvée", "submitted": "soumise",
                    "returned": "retournée", "draft": "brouillon", "rejected": "refusée"}
        status = statuses.get(match.status, match.status) if fr else match.status
        lines.append(("Demande similaire — " if fr else "Similar request — ") +
                     f"{title or match.request_id} ({status})")
        if match.shared_skills:
            lines.append(("Compétences communes — " if fr else "Shared skills — ") + ", ".join(match.shared_skills))
        if match.missing_skills:
            lines.append(("Ajouts du brouillon — " if fr else "New in this draft — ") + ", ".join(match.missing_skills))
        if match.location_overlap is False:
            lines.append("Le lieu a changé." if fr else "The location has changed.")
        if match.same_headcount is False:
            lines.append("L’effectif a changé." if fr else "The headcount has changed.")
    if review.request.issues:
        gaps = [_ISSUES[key][int(fr)] for key in review.request.issues]
        lines.append(("À préciser — " if fr else "Please clarify — ") + ", ".join(gaps))
    lines.append("Brouillon enregistré. Aucun envoi aux RH." if fr else "Draft saved. Nothing was sent to HR.")
    return "\n".join(lines)


def create_review_app(assistant: RequestAssistant, backend: RoleBackend) -> FastAPI:
    """Run the combined conversation preview without publishing submission endpoints."""
    app = FastAPI(title="Doxa manager draft review")
    register_exception_handlers(app)
    install_errors(app)
    limiter = RateLimit()
    bearer = HTTPBearer(auto_error=False)

    @app.exception_handler(BackendError)
    async def backend_error(_, error):
        status = {"unauthenticated": 401, "forbidden": 403, "rate_limited": 429}.get(error.code, 502)
        return JSONResponse(status_code=status, content={"error": {"code": error.code}})

    def manager(auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if not auth:
            raise BackendError("unauthenticated")
        me = backend.manager(auth.credentials)
        limiter.check(me.id)
        return UserContext(user_id=me.id, role=Role.manager, token=auth.credentials)

    audit = Audit(assistant.store.db_path)
    install_runs(app, audit, manager)

    def review_saved(conversation_id, user):
        state = assistant.store.get(conversation_id, user.user_id)
        if state.status != ConversationStatus.ready_for_review or state.archived:
            raise HTTPException(409, "Draft is not available for review")
        preview = preview_request(state.draft)
        run = CURRENT.get()
        params = {"conversation_id":conversation_id}
        run.action("preview_request", params, f"{len(preview.issues)} issues")
        warnings = build_review(state.draft).warnings
        try:
            comparison = compare_roles(state.draft, user, backend, current_id=state.submitted_request_id)
            run.action("compare_roles", params, f"{comparison.requests_checked} requests checked")
            review = ManagerReview(request=preview, warnings=warnings, comparison=comparison)
        except BackendError as error:
            run.action("compare_roles", params, error.code)
            if error.code in ("unauthenticated", "forbidden"):
                raise
            # The conversation turn has committed. Do not ask the client to replay it.
            review = ManagerReview(request=preview, warnings=warnings, comparison=None, comparison_error=error.code)
        return ManagerReply(conversation_id=state.id, status=state.status, draft=state.draft,
                            assistant_message=describe(review, state.draft, state.language), review=review)

    def reply(turn, user):
        if turn.status == ConversationStatus.ready_for_review:
            return review_saved(turn.conversation_id, user)
        return ManagerReply(conversation_id=turn.conversation_id, status=turn.status, draft=turn.draft,
                            assistant_message=turn.assistant_message)

    @app.post(BASE, response_model=ManagerReply)
    def start(body: StartConversationIn, user: UserContext = Depends(manager)):
        if body.message is not None:
            input_check(body.message)
        run = audit.start(user, body.message or "Start draft")
        with run.execute("start_draft", {}) as result:
            answer = reply(assistant.start(user, body.message), user)
            check_fields(answer.model_dump(mode="json"))
            answer.run_id = run.id
            result["summary"] = answer.status.value
            return answer

    @app.post(BASE + "/{conversation_id}/messages", response_model=ManagerReply)
    def correct(conversation_id: str, body: SendMessageIn, user: UserContext = Depends(manager)):
        input_check(body.message)
        if assistant.store.get(conversation_id, user.user_id).archived:
            raise HTTPException(409, "Conversation archived")
        run = audit.start(user, body.message)
        with run.execute("correct_draft", {"conversation_id":conversation_id}) as result:
            answer = reply(assistant.handle_message(user, conversation_id, body.message), user)
            check_fields(answer.model_dump(mode="json"))
            answer.run_id = run.id
            result["summary"] = answer.status.value
            return answer

    @app.get(BASE + "/{conversation_id}/review", response_model=ManagerReply)
    def refresh(conversation_id: str, user: UserContext = Depends(manager)):
        run = audit.start(user, "Refresh draft review")
        with run.execute("refresh_review", {"conversation_id":conversation_id}):
            answer = review_saved(conversation_id, user)
            check_fields(answer.model_dump(mode="json"))
            answer.run_id = run.id
            return answer

    return app
