from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, not_found
from app.core.security import utcnow
from app.dependencies.scope import Scope
from app.models import JobPosting, JobPostingVersion, RecruitmentRequest, SearchStrategy, User
from app.modules.gestion_manager.service import check_version, get_request
from app.modules.gestion_recruteur import repository as repo
from app.modules.gestion_recruteur.schemas import PostingUpdate, StrategyUpdate
from app.services import audit
from app.services.email import notify_missing
from app.services.missing import IncompleteSubmissionError
from app.services.workflow import engine
from app.services.workflow.postings import posting_snapshot

EDITABLE = ("draft", "returned")


def _not_editable(obj) -> AppError:
    return AppError(
        409,
        "invalid_status",
        "Only a draft or returned item can be edited",
        [{"status": obj.status}],
    )


# ---------------- posting (stage 3) ----------------


def get_posting(db: Session, scope: Scope, request_public_id: str, lock: bool = False):
    req = get_request(db, scope, request_public_id, lock=lock)
    posting = repo.posting_for(db, req.id, lock=lock)
    if posting is None:
        raise not_found("No job posting yet for this request")
    return req, posting


def create_posting(db: Session, scope: Scope, actor: User, request_public_id: str):
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 3)
    if repo.posting_for(db, req.id) is not None:
        raise conflict("already_exists", "This request already has a job posting")
    # Pre-filled from the approved request.
    locations = sorted({p.location for p in req.positions if p.location})
    must = [s.name for s in req.skills if s.category == "must"]
    posting = JobPosting(
        request_id=req.id,
        status="draft",
        title=req.title,
        responsibilities=req.responsibilities,
        work_location=", ".join(locations) or None,
        qualifications=("Compétences requises : " + ", ".join(must)) if must else None,
        employment_terms=None,
        required_documents=["cv"],
    )
    db.add(posting)
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="posting_created",
        entity_type="posting",
        entity_id=posting.public_id,
        after=posting_snapshot(posting),
    )
    db.refresh(posting)
    return req, posting


def update_posting(
    db: Session, scope: Scope, actor: User, request_public_id: str, data: PostingUpdate
):
    req, posting = get_posting(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 3)
    check_version(posting, data.version)
    if posting.status not in EDITABLE:
        raise _not_editable(posting)
    before = posting_snapshot(posting)
    for name in data.model_fields_set - {"version"}:
        value = getattr(data, name)
        setattr(posting, name, value if name != "required_documents" else (value or []))
    posting.version += 1
    db.flush()
    db.refresh(posting)
    audit.record(
        db,
        actor_id=actor.id,
        action="posting_updated",
        entity_type="posting",
        entity_id=posting.public_id,
        before=before,
        after=posting_snapshot(posting),
    )
    return req, posting


def submit_posting(db: Session, scope: Scope, actor: User, request_public_id: str, version: int):
    req, posting = get_posting(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 3)
    check_version(posting, version)
    try:
        engine.apply(db, "posting", posting, "submit", actor)
    except IncompleteSubmissionError as exc:
        notify_missing(actor, "offre d'emploi", posting.public_id, exc.missing)
        raise
    posting.submissions += 1
    db.add(
        JobPostingVersion(
            posting_id=posting.id,
            version_no=posting.submissions,
            snapshot=posting_snapshot(posting),
            author_id=actor.id,
        )
    )
    db.flush()
    return req, posting


def review_posting(
    db: Session,
    scope: Scope,
    actor: User,
    request_public_id: str,
    version: int,
    action: str,
    comment: str | None = None,
):
    req, posting = get_posting(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 3)
    check_version(posting, version)
    engine.apply(db, "posting", posting, action, actor, reason=comment)
    posting.review_comment = comment
    if action == "approve":
        engine.advance_stage(db, req, "posting_approved", actor)
    return req, posting


# ---------------- search strategy (stage 4) ----------------


def get_strategy(db: Session, scope: Scope, request_public_id: str, lock: bool = False):
    req = get_request(db, scope, request_public_id, lock=lock)
    strategy = repo.strategy_for(db, req.id, lock=lock)
    if strategy is None:
        raise not_found("No search strategy yet for this request")
    return req, strategy


def create_strategy(db: Session, scope: Scope, actor: User, request_public_id: str):
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 4)
    if repo.strategy_for(db, req.id) is not None:
        raise conflict("already_exists", "This request already has a search strategy")
    strategy = SearchStrategy(request_id=req.id, status="draft", channels=[])
    db.add(strategy)
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="strategy_created",
        entity_type="strategy",
        entity_id=strategy.public_id,
    )
    db.refresh(strategy)
    return req, strategy


def update_strategy(
    db: Session, scope: Scope, actor: User, request_public_id: str, data: StrategyUpdate
):
    req, strategy = get_strategy(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 4)
    check_version(strategy, data.version)
    if strategy.status not in EDITABLE:
        raise _not_editable(strategy)
    before = {"channels": strategy.channels}
    strategy.channels = [
        {"name": c.name, "justification": c.justification, "done_at": None} for c in data.channels
    ]
    strategy.version += 1
    db.flush()
    db.refresh(strategy)
    audit.record(
        db,
        actor_id=actor.id,
        action="strategy_updated",
        entity_type="strategy",
        entity_id=strategy.public_id,
        before=before,
        after={"channels": strategy.channels},
    )
    return req, strategy


def submit_strategy(db: Session, scope: Scope, actor: User, request_public_id: str, version: int):
    req, strategy = get_strategy(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 4)
    check_version(strategy, version)
    try:
        engine.apply(db, "strategy", strategy, "submit", actor)
    except IncompleteSubmissionError as exc:
        notify_missing(actor, "stratégie de recherche", strategy.public_id, exc.missing)
        raise
    return req, strategy


def review_strategy(
    db: Session,
    scope: Scope,
    actor: User,
    request_public_id: str,
    version: int,
    action: str,
    comment: str | None = None,
):
    req, strategy = get_strategy(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 4)
    check_version(strategy, version)
    engine.apply(db, "strategy", strategy, action, actor, reason=comment)
    strategy.review_comment = comment
    if action == "approve":
        engine.advance_stage(db, req, "strategy_approved", actor)
    return req, strategy


def mark_channel_done(
    db: Session, scope: Scope, actor: User, request_public_id: str, index: int, version: int
):
    """Records that the action was carried out. Nothing is actually published."""
    req, strategy = get_strategy(db, scope, request_public_id, lock=True)
    check_version(strategy, version)
    if strategy.status != "approved":
        raise AppError(
            409,
            "invalid_status",
            "Only an approved strategy can be carried out",
            [{"status": strategy.status}],
        )
    if req.status != "approved" or req.stage < 5:
        raise AppError(409, "wrong_stage", "This action is not allowed at the current stage")
    channels = [dict(c) for c in strategy.channels]
    if not 0 <= index < len(channels):
        raise not_found("Channel not found")
    if channels[index].get("done_at"):
        raise conflict("already_done", "This channel is already marked done")
    done_at: datetime = utcnow()
    channels[index]["done_at"] = done_at.isoformat()
    strategy.channels = channels
    strategy.version += 1
    db.flush()
    db.refresh(strategy)
    audit.record(
        db,
        actor_id=actor.id,
        action="strategy_channel_done",
        entity_type="strategy",
        entity_id=strategy.public_id,
        after={"channel": channels[index]["name"]},
    )
    return req, strategy


def request_ref(req: RecruitmentRequest) -> str:
    return req.public_id
