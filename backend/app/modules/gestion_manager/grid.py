"""Evaluation grid: built by the assigned recruiter after HR approval (the manager may adjust
it), locked at the first interview (R6)."""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError, conflict, not_found
from app.core.security import utcnow
from app.core.text import normalize_name
from app.dependencies.scope import Scope
from app.models import EvaluationGrid, GridCriterion, RecruitmentRequest, RequestSkill, User
from app.modules.gestion_manager.schemas import CriterionOut, GridIn, GridOut
from app.modules.gestion_manager.service import get_request
from app.services import audit


def current_grid(db: Session, request_id: int, lock: bool = False) -> EvaluationGrid | None:
    stmt = (
        select(EvaluationGrid)
        .options(selectinload(EvaluationGrid.criteria))
        .where(EvaluationGrid.request_id == request_id)
        .order_by(EvaluationGrid.version_no.desc())
        .limit(1)
    )
    if lock:
        stmt = stmt.with_for_update(of=EvaluationGrid)
    return db.scalar(stmt)


def all_versions(db: Session, request_id: int) -> list[EvaluationGrid]:
    return list(
        db.scalars(
            select(EvaluationGrid)
            .options(selectinload(EvaluationGrid.criteria))
            .where(EvaluationGrid.request_id == request_id)
            .order_by(EvaluationGrid.version_no)
        )
    )


def grid_out(db: Session, req: RecruitmentRequest, g: EvaluationGrid) -> GridOut:
    skills = {s.id: s.name for s in req.skills}
    return GridOut(
        id=g.public_id,
        request_id=req.public_id,
        version_no=g.version_no,
        locked=g.locked_at is not None,
        locked_at=g.locked_at,
        change_reason=g.change_reason,
        version=g.version,
        criteria=[
            CriterionOut(
                id=c.public_id,
                label=c.label,
                skill=skills.get(c.skill_id),
                weight=c.weight,
                scale_max=c.scale_max,
                score_meanings=dict(c.score_meanings or {}),
            )
            for c in g.criteria
        ],
    )


def _criteria(req: RecruitmentRequest, data: GridIn) -> list[GridCriterion]:
    by_norm: dict[str, RequestSkill] = {s.name_norm: s for s in req.skills}
    out, errors = [], []
    for i, c in enumerate(data.criteria):
        skill_id = None
        if c.skill is not None:
            skill = by_norm.get(normalize_name(c.skill))
            if skill is None:
                errors.append({"path": f"body.criteria.{i}.skill", "code": "unknown_skill"})
                continue
            skill_id = skill.id
        out.append(
            GridCriterion(
                position=i,
                label=c.label,
                skill_id=skill_id,
                weight=c.weight,
                scale_max=c.scale_max,
                score_meanings=dict(c.score_meanings),
            )
        )
    if errors:
        raise AppError(422, "validation_error", "Invalid request", errors)
    return out


def _snapshot(g: EvaluationGrid) -> dict:
    return {
        "version_no": g.version_no,
        "criteria": [
            {"label": c.label, "weight": c.weight, "scale_max": c.scale_max} for c in g.criteria
        ],
    }


def save_grid(db: Session, scope: Scope, actor: User, request_public_id: str, data: GridIn):
    req = get_request(db, scope, request_public_id, lock=True)
    if req.status != "approved":
        raise AppError(
            409,
            "wrong_stage",
            "The grid is built once the request is approved",
            [{"status": req.status}],
        )
    grid = current_grid(db, req.id, lock=True)
    criteria = _criteria(req, data)

    if grid is None:
        if data.version is not None:
            raise conflict("stale_version", "No grid exists yet: omit version to create one")
        grid = EvaluationGrid(
            request_id=req.id, version_no=1, created_by=actor.id, criteria=criteria
        )
        db.add(grid)
        db.flush()
        audit.record(
            db,
            actor_id=actor.id,
            action="grid_created",
            entity_type="grid",
            entity_id=grid.public_id,
            after=_snapshot(grid),
        )
        return req, grid

    if data.version != grid.version:
        raise conflict("stale_version", "The grid was modified by someone else")

    if grid.locked_at is None:
        before = _snapshot(grid)
        grid.criteria = criteria
        grid.version += 1
        db.flush()
        audit.record(
            db,
            actor_id=actor.id,
            action="grid_updated",
            entity_type="grid",
            entity_id=grid.public_id,
            before=before,
            after=_snapshot(grid),
        )
        return req, grid

    # Locked: only a new version, with a reason. The old version stays as it was.
    if not data.change_reason:
        raise AppError(
            422,
            "validation_error",
            "A reason is required to change a locked grid",
            [{"path": "body.change_reason", "code": "reason_required"}],
        )
    new = EvaluationGrid(
        request_id=req.id,
        version_no=grid.version_no + 1,
        created_by=actor.id,
        change_reason=data.change_reason,
        locked_at=utcnow(),
        criteria=criteria,
    )
    db.add(new)
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="grid_new_version",
        entity_type="grid",
        entity_id=new.public_id,
        before=_snapshot(grid),
        after=_snapshot(new),
    )
    on_new_grid_version(db, req, grid, new)
    return req, new


def on_new_grid_version(
    db: Session, req: RecruitmentRequest, old: EvaluationGrid, new: EvaluationGrid
) -> None:
    """R6 side effects: flag evaluations submitted on older versions and notify their assessors.
    Evaluations arrive in phase 7 and notifications in phase 8; both hook in here."""
    from app.services import grid_effects

    grid_effects.after_new_version(db, req, old, new)


def lock_grid(db: Session, req: RecruitmentRequest) -> EvaluationGrid:
    """Called when the first interview of the request is created."""
    grid = current_grid(db, req.id, lock=True)
    if grid is None:
        raise conflict("grid_required", "The recruiter must build the evaluation grid first")
    if grid.locked_at is None:
        grid.locked_at = utcnow()
    return grid


def get_grid(db: Session, scope: Scope, request_public_id: str):
    req = get_request(db, scope, request_public_id)
    grid = current_grid(db, req.id)
    if grid is None:
        raise not_found("No evaluation grid yet")
    return req, grid
