"""HR review of a recruitment request (stage 2)."""

from sqlalchemy.orm import Session

from app.dependencies.scope import Scope
from app.models import RecruitmentRequest, RequestComment, User
from app.modules.gestion_manager.service import check_version, get_request
from app.modules.gestion_rh.schemas import ApproveIn, RejectIn, ReturnIn
from app.services.workflow import engine


def approve(db: Session, scope: Scope, actor: User, public_id: str, data: ApproveIn):
    req = get_request(db, scope, public_id, lock=True)
    check_version(req, data.version)
    engine.apply(db, "request", req, "approve", actor)
    return req


def return_for_clarification(
    db: Session, scope: Scope, actor: User, public_id: str, data: ReturnIn
):
    req = get_request(db, scope, public_id, lock=True)
    check_version(req, data.version)
    engine.apply(db, "request", req, "return", actor, reason=data.comment)
    db.add(RequestComment(request_id=req.id, author_id=actor.id, kind="return", body=data.comment,
                          submission_no=req.submissions))
    return req


def reject(
    db: Session, scope: Scope, actor: User, public_id: str, data: RejectIn
) -> RecruitmentRequest:
    req = get_request(db, scope, public_id, lock=True)
    check_version(req, data.version)
    # R2/R3: "rejected" is final and needs a coded reason plus text; "returned" is not.
    req.rejection_code = data.reason_code
    req.rejection_text = data.reason_text
    engine.apply(
        db, "request", req, "reject", actor, reason=f"{data.reason_code}: {data.reason_text}"
    )
    db.add(
        RequestComment(request_id=req.id, author_id=actor.id, kind="reject", body=data.reason_text,
                       submission_no=req.submissions)
    )
    return req
