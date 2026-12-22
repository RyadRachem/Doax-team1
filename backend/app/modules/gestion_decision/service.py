"""Stage 7 -> 8 (evaluations complete), stage 8 (synthesis), stage 9 (final decision with dual
validation, complementary evaluations, closing) and request cancellation."""

from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.security import utcnow
from app.dependencies.scope import Scope
from app.models import (
    Application,
    Candidate,
    ComplementaryEvaluation,
    Evaluation,
    EvaluationGrid,
    EvaluationScore,
    EvaluationSynthesis,
    FinalDecision,
    Interview,
    JobPosting,
    ManagerOpinion,
    RecruitmentRequest,
    Role,
    Skill,
    User,
)
from app.modules.gestion_decision.schemas import (
    AssessorScore,
    CandidateEvaluations,
    ComparisonOut,
    ComparisonRow,
    ComplementaryCreate,
    ComplementaryOut,
    CriterionOut,
    DecisionCreate,
    DecisionOut,
    Divergence,
    EvaluationOut,
    GridCriterionOut,
    InterviewSummary,
    RecommendationOut,
    RequestStateOut,
    ScoreOut,
    SynthesisOut,
    SynthesisUpdate,
)
from app.modules.gestion_manager.service import check_version, get_request
from app.services import audit
from app.services.notify import active_role_ids, assigned_ids, notify
from app.services.workflow import engine

PENDING_INTERVIEWS = ("proposed", "invited", "confirmed", "held", "to_reschedule")


def state_out(req: RecruitmentRequest) -> RequestStateOut:
    return RequestStateOut(
        request_id=req.public_id,
        status=req.status,
        stage=req.stage,
        closure_kind=req.closure_kind,
        closed_reason=req.closed_reason,
        version=req.version,
    )


def _title(req: RecruitmentRequest) -> str:
    return req.title or req.public_id


def _applications(db: Session, req: RecruitmentRequest) -> list[tuple[Application, Candidate]]:
    return list(
        db.execute(
            select(Application, Candidate)
            .join(Candidate, Candidate.id == Application.candidate_id)
            .join(JobPosting, JobPosting.id == Application.posting_id)
            .where(JobPosting.request_id == req.id)
            .order_by(Application.created_at, Application.id)
        ).all()
    )


def _app_in_request(db: Session, req: RecruitmentRequest, public_id: str, lock: bool = False):
    stmt = (
        select(Application)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .where(JobPosting.request_id == req.id, Application.public_id == public_id)
    )
    app = db.scalar(stmt.with_for_update(of=Application) if lock else stmt)
    if app is None:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "application_id", "code": "not_in_request", "value": public_id}],
        )
    return app


def _require_evaluation_access(req: RecruitmentRequest) -> None:
    """Submitted evaluations are read from stage 7 on (and after closing)."""
    if req.status == "closed" or (req.status == "approved" and req.stage >= 7):
        return
    raise AppError(409, "wrong_stage", "Evaluations are available from stage 7")


# ---------------- stage 7 -> 8 ----------------


def complete_evaluation(
    db: Session, scope: Scope, actor: User, request_public_id: str, version: int
) -> RequestStateOut:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 7)
    check_version(req, version)
    apps = _applications(db, req)
    ids = [a.id for a, _c in apps]
    pending = db.scalar(
        select(func.count())
        .select_from(Interview)
        .where(Interview.application_id.in_(ids), Interview.status.in_(PENDING_INTERVIEWS))
    )
    if pending:
        raise AppError(
            409,
            "interviews_pending",
            "Every interview must be evaluated or cancelled first",
            [{"pending": pending}],
        )
    if not any(a.status == "evaluated" for a, _c in apps):
        raise AppError(409, "nothing_evaluated", "No candidate has been evaluated yet")
    engine.advance_stage(db, req, "evaluation_completed", actor)
    notify(
        db,
        assigned_ids(db, req.id, "recruiter") - {actor.id},
        "evaluations_complete",
        "request",
        req.public_id,
        f"Les évaluations de « {_title(req)} » sont terminées : la synthèse peut être rédigée.",
    )
    db.flush()
    db.refresh(req)
    return state_out(req)


# ---------------- submitted evaluations and comparison (stage 8) ----------------


def _submitted(db: Session, app_ids: list[int]):
    """(evaluation, interview, assessor) for submitted evaluations only; drafts never leave."""
    if not app_ids:
        return []
    return db.execute(
        select(Evaluation, Interview, User)
        .join(Interview, Interview.id == Evaluation.interview_id)
        .join(User, User.id == Evaluation.assessor_id)
        .where(Interview.application_id.in_(app_ids), Evaluation.status == "submitted")
        .order_by(Interview.starts_at, Evaluation.submitted_at, Evaluation.id)
    ).all()


def _scores(db: Session, eval_ids: list[int]) -> dict[int, list[tuple[EvaluationScore, Skill]]]:
    out: dict[int, list] = defaultdict(list)
    if not eval_ids:
        return out
    rows = db.execute(
        select(EvaluationScore, Skill)
        .join(Skill, Skill.id == EvaluationScore.skill_id)
        .where(EvaluationScore.evaluation_id.in_(eval_ids))
        .order_by(EvaluationScore.id)
    ).all()
    for sc, sk in rows:
        out[sc.evaluation_id].append((sc, sk))
    return out


def evaluations(
    db: Session, scope: Scope, request_public_id: str, application_public_id: str | None = None
) -> list[CandidateEvaluations]:
    req = get_request(db, scope, request_public_id)
    _require_evaluation_access(req)
    apps = _applications(db, req)
    if application_public_id:
        apps = [(a, c) for a, c in apps if a.public_id == application_public_id]
        if not apps:
            raise not_found("Application not found")
    by_app = {a.id: (a, c) for a, c in apps}
    rows = _submitted(db, list(by_app))
    scores = _scores(db, [e.id for e, _i, _u in rows])
    interviews: dict[int, list[Interview]] = defaultdict(list)
    for iv in db.scalars(
        select(Interview)
        .where(Interview.application_id.in_(list(by_app) or [0]))
        .order_by(Interview.starts_at)
    ):
        interviews[iv.application_id].append(iv)
    evals: dict[int, list[EvaluationOut]] = defaultdict(list)
    for ev, iv, user in rows:
        evals[iv.application_id].append(
            EvaluationOut(
                id=ev.public_id,
                interview_id=iv.public_id,
                interview_type=iv.type,
                interview_starts_at=iv.starts_at,
                assessor_id=user.public_id,
                assessor_name=user.full_name,
                general_assessment=ev.general_assessment,
                recommendation=ev.recommendation,
                mean_score=ev.score,
                submitted_at=ev.submitted_at,
                scores=[
                    ScoreOut(
                        skill_id=sk.public_id,
                        skill=sk.label,
                        score=sc.score,
                        observation=sc.observation,
                    )
                    for sc, sk in scores[ev.id]
                ],
            )
        )
    return [
        CandidateEvaluations(
            application_id=a.public_id,
            candidate_name=c.full_name,
            application_status=a.status,
            interviews=[
                InterviewSummary(
                    id=i.public_id, type=i.type, status=i.status, starts_at=i.starts_at
                )
                for i in interviews[a.id]
            ],
            evaluations=evals[a.id],
        )
        for a, c in apps
        if interviews[a.id] or evals[a.id]
    ]


def comparison(db: Session, scope: Scope, request_public_id: str) -> ComparisonOut:
    """Side by side, criterion by criterion. Each assessor's score is shown as given: no weighted
    total and no ranking is computed (D19)."""
    req = get_request(db, scope, request_public_id)
    _require_evaluation_access(req)
    apps = [(a, c) for a, c in _applications(db, req)]
    by_app = {a.id: (a, c) for a, c in apps}
    rows = _submitted(db, list(by_app))
    scores = _scores(db, [e.id for e, _i, _u in rows])
    criteria: dict[str, str] = {}
    table: dict[int, dict[str, list[AssessorScore]]] = defaultdict(lambda: defaultdict(list))
    recs: dict[int, Counter] = defaultdict(Counter)
    counts: Counter = Counter()
    for ev, iv, user in rows:
        counts[iv.application_id] += 1
        if ev.recommendation:
            recs[iv.application_id][ev.recommendation] += 1
        for sc, sk in scores[ev.id]:
            criteria.setdefault(sk.public_id, sk.label)
            table[iv.application_id][sk.public_id].append(
                AssessorScore(assessor_name=user.full_name, score=sc.score)
            )
    grid = db.scalar(
        select(EvaluationGrid)
        .where(EvaluationGrid.request_id == req.id)
        .order_by(EvaluationGrid.version_no.desc())
        .limit(1)
    )
    opinions = _latest_opinions(db, list(by_app))
    grid_labels = [c.label for c in (grid.criteria if grid else [])]
    return ComparisonOut(
        request_id=req.public_id,
        criteria=[CriterionOut(skill_id=k, label=v) for k, v in criteria.items()],
        grid=[
            GridCriterionOut(label=c.label, weight=c.weight, scale_max=c.scale_max)
            for c in (grid.criteria if grid else [])
        ],
        grid_version=grid.version_no if grid else None,
        candidates=[
            ComparisonRow(
                application_id=a.public_id,
                candidate_name=c.full_name,
                application_status=a.status,
                evaluations=counts[a.id],
                recommendations=dict(recs[a.id]),
                scores={k: v for k, v in table[a.id].items()},
                manager_opinion=opinions.get(a.id),
                divergences=divergences(
                    recs[a.id], table[a.id], criteria, opinions.get(a.id), grid_labels
                ),
            )
            for a, c in apps
            if counts[a.id]
        ],
    )


SPREAD_ALERT = 2  # points between the lowest and highest score on one criterion


def _latest_opinions(db: Session, app_ids: list[int]) -> dict[int, str]:
    """The manager's most recent given opinion per application."""
    out: dict[int, str] = {}
    if not app_ids:
        return out
    for op in db.scalars(
        select(ManagerOpinion)
        .where(ManagerOpinion.application_id.in_(app_ids), ManagerOpinion.status == "given")
        .order_by(ManagerOpinion.given_at, ManagerOpinion.id)
    ):
        out[op.application_id] = op.opinion
    return out


def divergences(
    recs: Counter,
    scores: dict[str, list[AssessorScore]],
    labels: dict[str, str],
    manager_opinion: str | None,
    grid_labels: list[str],
) -> list[Divergence]:
    """Points to check (innovation piste 4: compare divergent opinions). Flags only, no total
    and no verdict (D19, D43)."""
    out: list[Divergence] = []
    fav, unfav = recs.get("favorable", 0), recs.get("unfavorable", 0)
    if fav and unfav:
        out.append(
            Divergence(
                kind="assessors_disagree",
                detail=f"{fav} favorable and {unfav} unfavorable assessor recommendation(s).",
            )
        )
    if manager_opinion in ("favorable", "unfavorable") and fav != unfav:
        majority = "favorable" if fav > unfav else "unfavorable"
        if majority != manager_opinion:
            out.append(
                Divergence(
                    kind="manager_vs_assessors",
                    detail=(
                        f"Manager opinion is {manager_opinion}; most assessors "
                        f"recommend {majority} ({fav} favorable, {unfav} unfavorable)."
                    ),
                )
            )
    for skill_id, given in scores.items():
        values = [g.score for g in given]
        if len(values) > 1 and max(values) - min(values) >= SPREAD_ALERT:
            out.append(
                Divergence(
                    kind="score_spread",
                    skill_id=skill_id,
                    detail=(
                        f"Scores on {labels.get(skill_id, skill_id)} range from "
                        f"{min(values)} to {max(values)}."
                    ),
                )
            )
    if scores:
        scored = {labels.get(k, "").casefold() for k in scores}
        for label in grid_labels:
            if label.casefold() not in scored:
                out.append(
                    Divergence(
                        kind="criterion_not_scored",
                        detail=f"No assessor scored the grid criterion {label}.",
                    )
                )
    return out


# ---------------- synthesis (stage 8) ----------------


def _synthesis_out(db: Session, req: RecruitmentRequest, s: EvaluationSynthesis) -> SynthesisOut:
    names = {a.public_id: c.full_name for a, c in _applications(db, req)}
    return SynthesisOut(
        id=s.public_id,
        request_id=req.public_id,
        round=s.round,
        status=s.status,
        summary=s.summary,
        recommendations=[
            RecommendationOut(
                application_id=r["application_id"],
                candidate_name=names.get(r["application_id"]),
                note=r.get("note"),
            )
            for r in s.recommendations or []
        ],
        forwarded_at=s.forwarded_at,
        version=s.version,
        updated_at=s.updated_at,
    )


def _latest_synthesis(db: Session, req: RecruitmentRequest, lock: bool = False):
    stmt = (
        select(EvaluationSynthesis)
        .where(EvaluationSynthesis.request_id == req.id)
        .order_by(EvaluationSynthesis.round.desc())
        .limit(1)
    )
    return db.scalar(stmt.with_for_update() if lock else stmt)


def get_synthesis(db: Session, scope: Scope, request_public_id: str) -> SynthesisOut:
    req = get_request(db, scope, request_public_id)
    s = _latest_synthesis(db, req)
    # HR and the manager see it once forwarded; the recruiter also sees the draft.
    if s is not None and s.status == "draft" and scope.role != Role.RECRUITER:
        s = db.scalar(
            select(EvaluationSynthesis)
            .where(
                EvaluationSynthesis.request_id == req.id,
                EvaluationSynthesis.status == "forwarded",
            )
            .order_by(EvaluationSynthesis.round.desc())
            .limit(1)
        )
    if s is None:
        raise not_found("No synthesis yet for this request")
    return _synthesis_out(db, req, s)


def list_syntheses(db: Session, scope: Scope, request_public_id: str) -> list[SynthesisOut]:
    req = get_request(db, scope, request_public_id)
    stmt = select(EvaluationSynthesis).where(EvaluationSynthesis.request_id == req.id)
    if scope.role != Role.RECRUITER:
        stmt = stmt.where(EvaluationSynthesis.status == "forwarded")
    return [
        _synthesis_out(db, req, s) for s in db.scalars(stmt.order_by(EvaluationSynthesis.round))
    ]


def create_synthesis(
    db: Session, scope: Scope, actor: User, request_public_id: str
) -> SynthesisOut:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 8)
    last = _latest_synthesis(db, req, lock=True)
    if last is not None and last.status == "draft":
        raise conflict("already_exists", "A draft synthesis already exists for this round")
    s = EvaluationSynthesis(
        request_id=req.id,
        round=(last.round + 1) if last else 1,
        status="draft",
        recommendations=[],
        author_id=actor.id,
        # pre-filled with the previous round's text, to be updated
        summary=last.summary if last else None,
    )
    db.add(s)
    db.flush()
    db.refresh(s)
    audit.record(
        db,
        actor_id=actor.id,
        action="synthesis_created",
        entity_type="synthesis",
        entity_id=s.public_id,
        after={"round": s.round},
    )
    return _synthesis_out(db, req, s)


def update_synthesis(
    db: Session, scope: Scope, actor: User, request_public_id: str, data: SynthesisUpdate
) -> SynthesisOut:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 8)
    s = _latest_synthesis(db, req, lock=True)
    if s is None or s.status != "draft":
        raise not_found("No draft synthesis for this round")
    check_version(s, data.version)
    before = {"summary": s.summary, "recommendations": s.recommendations}
    if "summary" in data.model_fields_set:
        s.summary = data.summary
    if "recommendations" in data.model_fields_set:
        recs = data.recommendations or []
        seen = set()
        for r in recs:
            if r.application_id in seen:
                raise AppError(
                    422,
                    "validation_error",
                    "Invalid request",
                    [{"path": "recommendations", "code": "duplicate_application"}],
                )
            seen.add(r.application_id)
            app = _app_in_request(db, req, r.application_id)
            if app.status != "evaluated":
                raise AppError(
                    422,
                    "validation_error",
                    "Invalid request",
                    [
                        {
                            "path": "recommendations",
                            "code": "not_evaluated",
                            "value": r.application_id,
                        }
                    ],
                )
        s.recommendations = [{"application_id": r.application_id, "note": r.note} for r in recs]
    s.version += 1
    db.flush()
    db.refresh(s)
    audit.record(
        db,
        actor_id=actor.id,
        action="synthesis_updated",
        entity_type="synthesis",
        entity_id=s.public_id,
        before=before,
        after={"summary": s.summary, "recommendations": s.recommendations},
    )
    return _synthesis_out(db, req, s)


def forward_synthesis(
    db: Session, scope: Scope, actor: User, request_public_id: str, version: int
) -> SynthesisOut:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 8)
    s = _latest_synthesis(db, req, lock=True)
    if s is None or s.status != "draft":
        raise not_found("No draft synthesis for this round")
    check_version(s, version)
    if not s.summary:
        raise AppError(
            422,
            "incomplete_submission",
            "The synthesis needs a summary before it is forwarded",
            [{"path": "summary", "code": "missing"}],
        )
    now = utcnow()
    engine.forward_synthesis(s, actor.id, now)
    engine.advance_stage(db, req, "synthesis_forwarded", actor)
    for ce in db.scalars(
        select(ComplementaryEvaluation).where(
            ComplementaryEvaluation.request_id == req.id, ComplementaryEvaluation.status == "open"
        )
    ):
        engine.return_complementary(ce, s.id, now)
    db.flush()
    db.refresh(s)
    audit.record(
        db,
        actor_id=actor.id,
        action="synthesis_forwarded",
        entity_type="synthesis",
        entity_id=s.public_id,
        after={"round": s.round},
    )
    notify(
        db,
        active_role_ids(db, Role.HR) | {req.manager_id},
        "synthesis_forwarded",
        "request",
        req.public_id,
        f"La synthèse des évaluations de « {_title(req)} » est disponible : "
        "la décision finale peut être prise.",
    )
    return _synthesis_out(db, req, s)


# ---------------- final decision (stage 9) ----------------


def _decision_out(db: Session, req: RecruitmentRequest, d: FinalDecision) -> DecisionOut:
    proposer = db.get(User, d.proposed_by)

    def pid(user_id: int | None) -> str | None:
        user = db.get(User, user_id) if user_id else None
        return user.public_id if user else None

    waiting = None
    if d.status == "pending":
        waiting = "manager" if d.hr_validated_at else "hr"
    return DecisionOut(
        id=d.public_id,
        request_id=req.public_id,
        kind=d.kind,
        application_ids=list(d.application_ids or []),
        justification=d.justification,
        status=d.status,
        proposed_by=proposer.public_id if proposer else "",
        hr_validated_by=pid(d.hr_validated_by),
        hr_validated_at=d.hr_validated_at,
        manager_validated_by=pid(d.manager_validated_by),
        manager_validated_at=d.manager_validated_at,
        refused_by=pid(d.refused_by),
        waiting_on=waiting,
        refusal_reason=d.refusal_reason,
        version=d.version,
        created_at=d.created_at,
    )


def _open_decision(db: Session, req: RecruitmentRequest, lock: bool = False):
    stmt = select(FinalDecision).where(
        FinalDecision.request_id == req.id, FinalDecision.status.in_(("pending", "validated"))
    )
    return db.scalar(stmt.with_for_update() if lock else stmt)


def _other_side(db: Session, req: RecruitmentRequest, actor: User) -> set[int]:
    return {req.manager_id} if actor.role == Role.HR else active_role_ids(db, Role.HR)


def propose_decision(
    db: Session, scope: Scope, actor: User, request_public_id: str, data: DecisionCreate
) -> DecisionOut:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 9)
    if _open_decision(db, req, lock=True) is not None:
        raise conflict("decision_exists", "A decision is already pending or validated")
    ids = list(dict.fromkeys(data.application_ids))
    if data.kind == "hire" and not ids:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "application_ids", "code": "required_for_hire"}],
        )
    if data.kind == "hire_nobody" and ids:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "application_ids", "code": "must_be_empty"}],
        )
    for pid in ids:
        if _app_in_request(db, req, pid).status != "evaluated":
            raise AppError(
                422,
                "validation_error",
                "Invalid request",
                [{"path": "application_ids", "code": "not_evaluated", "value": pid}],
            )
    synthesis = db.scalar(
        select(EvaluationSynthesis)
        .where(EvaluationSynthesis.request_id == req.id, EvaluationSynthesis.status == "forwarded")
        .order_by(EvaluationSynthesis.round.desc())
        .limit(1)
    )
    now = utcnow()
    d = FinalDecision(
        request_id=req.id,
        synthesis_id=synthesis.id if synthesis else None,
        kind=data.kind,
        application_ids=ids,
        justification=data.justification,
        status="pending",
        proposed_by=actor.id,
    )
    if actor.role == Role.HR:
        d.hr_validated_by, d.hr_validated_at = actor.id, now
    else:
        d.manager_validated_by, d.manager_validated_at = actor.id, now
    db.add(d)
    db.flush()
    db.refresh(d)
    audit.record(
        db,
        actor_id=actor.id,
        action="decision_proposed",
        entity_type="decision",
        entity_id=d.public_id,
        after={"kind": d.kind, "applications": ids},
    )
    notify(
        db,
        _other_side(db, req, actor) - {actor.id},
        "decision_to_validate",
        "decision",
        d.public_id,
        f"Une décision finale pour « {_title(req)} » attend votre validation.",
    )
    return _decision_out(db, req, d)


def _pending_for(db: Session, scope: Scope, request_public_id: str, version: int):
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 9)
    d = _open_decision(db, req, lock=True)
    if d is None or d.status != "pending":
        raise not_found("No decision waiting for validation")
    check_version(d, version)
    return req, d


def _already_validated_by_role(d: FinalDecision, actor: User) -> bool:
    return (actor.role == Role.HR and d.hr_validated_at is not None) or (
        actor.role == Role.MANAGER and d.manager_validated_at is not None
    )


def validate_decision(
    db: Session, scope: Scope, actor: User, request_public_id: str, version: int
) -> DecisionOut:
    req, d = _pending_for(db, scope, request_public_id, version)
    if _already_validated_by_role(d, actor):
        raise conflict("already_validated", "Your side already validated this decision")
    now = utcnow()
    if actor.role == Role.HR:
        d.hr_validated_by, d.hr_validated_at = actor.id, now
    else:
        d.manager_validated_by, d.manager_validated_at = actor.id, now
    # Both sides approved this exact version. Candidates keep their status until HR officially records the
    # decision (close_request): validation alone never hires or rejects anyone.
    engine.move_decision(d, "validated")
    selected = set(d.application_ids or [])
    db.flush()
    db.refresh(d)
    audit.record(
        db,
        actor_id=actor.id,
        action="decision_validated",
        entity_type="decision",
        entity_id=d.public_id,
        after={"kind": d.kind, "applications": list(selected)},
    )
    notify(
        db,
        (active_role_ids(db, Role.HR) | {req.manager_id} | assigned_ids(db, req.id, "recruiter"))
        - {actor.id},
        "decision_validated",
        "decision",
        d.public_id,
        f"La décision finale pour « {_title(req)} » est approuvée par les RH et le manager : "
        "elle attend son enregistrement officiel par la DRH.",
    )
    return _decision_out(db, req, d)


def refuse_decision(
    db: Session, scope: Scope, actor: User, request_public_id: str, version: int, reason: str
) -> DecisionOut:
    req, d = _pending_for(db, scope, request_public_id, version)
    if _already_validated_by_role(d, actor):
        raise forbidden("own_proposal", "Your side proposed this decision; the other side decides")
    engine.move_decision(d, "refused")
    d.refused_by = actor.id
    d.refusal_reason = reason
    db.flush()
    db.refresh(d)
    audit.record(
        db,
        actor_id=actor.id,
        action="decision_refused",
        entity_type="decision",
        entity_id=d.public_id,
        after={"reason": reason},
    )
    notify(
        db,
        {d.proposed_by},
        "decision_refused",
        "decision",
        d.public_id,
        f"La décision proposée pour « {_title(req)} » a été refusée. Motif : {reason}"[:500],
    )
    return _decision_out(db, req, d)


def current_decision(db: Session, scope: Scope, request_public_id: str) -> DecisionOut:
    req = get_request(db, scope, request_public_id)
    d = db.scalar(
        select(FinalDecision)
        .where(FinalDecision.request_id == req.id)
        .order_by(FinalDecision.created_at.desc(), FinalDecision.id.desc())
        .limit(1)
    )
    if d is None:
        raise not_found("No decision yet for this request")
    return _decision_out(db, req, d)


def list_decisions(db: Session, scope: Scope, request_public_id: str) -> list[DecisionOut]:
    req = get_request(db, scope, request_public_id)
    rows = db.scalars(
        select(FinalDecision)
        .where(FinalDecision.request_id == req.id)
        .order_by(FinalDecision.created_at, FinalDecision.id)
    )
    return [_decision_out(db, req, d) for d in rows]


# ---------------- complementary evaluation (stage 9 -> 7) ----------------


def _ce_out(req: RecruitmentRequest, ce: ComplementaryEvaluation, app_pid: str):
    return ComplementaryOut(
        id=ce.public_id,
        request_id=req.public_id,
        application_id=app_pid,
        reason=ce.reason,
        status=ce.status,
        created_at=ce.created_at,
        returned_at=ce.returned_at,
    )


def request_complementary(
    db: Session, scope: Scope, actor: User, request_public_id: str, data: ComplementaryCreate
) -> list[ComplementaryOut]:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 9)
    d = _open_decision(db, req, lock=True)
    if d is not None and d.status == "validated":
        raise conflict("decision_validated", "The final decision is already validated")
    apps = [_app_in_request(db, req, pid, lock=True) for pid in dict.fromkeys(data.application_ids)]
    for app in apps:
        if app.status != "evaluated":
            raise AppError(
                422,
                "validation_error",
                "Invalid request",
                [{"path": "application_ids", "code": "not_evaluated", "value": app.public_id}],
            )
    if d is not None:  # a pending decision is overtaken by the new evaluation
        engine.move_decision(d, "superseded")
    out = []
    for app in apps:
        engine.move_application(db, app, "shortlisted", actor.id, "complementary_evaluation")
        ce = ComplementaryEvaluation(
            request_id=req.id, application_id=app.id, requested_by=actor.id, reason=data.reason
        )
        db.add(ce)
        db.flush()
        db.refresh(ce)
        audit.record(
            db,
            actor_id=actor.id,
            action="complementary_evaluation_requested",
            entity_type="complementary_evaluation",
            entity_id=ce.public_id,
            after={"application": app.public_id, "reason": data.reason},
        )
        out.append(_ce_out(req, ce, app.public_id))
    engine.advance_stage(db, req, "complementary_evaluation", actor)
    notify(
        db,
        assigned_ids(db, req.id, "internal_evaluator", "recruiter") - {actor.id},
        "complementary_evaluation",
        "request",
        req.public_id,
        f"Une évaluation complémentaire est demandée pour « {_title(req)} » "
        f"({len(apps)} candidat(s)). Motif : {data.reason}"[:500],
    )
    return out


def list_complementary(db: Session, scope: Scope, request_public_id: str) -> list[ComplementaryOut]:
    req = get_request(db, scope, request_public_id)
    rows = db.execute(
        select(ComplementaryEvaluation, Application.public_id)
        .join(Application, Application.id == ComplementaryEvaluation.application_id)
        .where(ComplementaryEvaluation.request_id == req.id)
        .order_by(ComplementaryEvaluation.created_at, ComplementaryEvaluation.id)
    ).all()
    return [_ce_out(req, ce, pid) for ce, pid in rows]


# ---------------- closing and cancelling ----------------


def close_request(
    db: Session,
    scope: Scope,
    actor: User,
    request_public_id: str,
    version: int,
    justification: str | None = None,
) -> RequestStateOut:
    """HR's official record of the decision both sides approved: candidates are hired or not selected
    here, exactly once (the request version check and the closed state refuse a second call)."""
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 9)
    check_version(req, version)
    d = _open_decision(db, req, lock=True)
    if d is None or d.status != "validated":
        raise AppError(
            409, "decision_not_validated", "The final decision must be validated by HR and manager"
        )
    now = utcnow()
    selected = set(d.application_ids or [])
    for app, _c in _applications(db, req):
        if app.public_id in selected:
            engine.move_application(db, app, "hired", actor.id, "final_decision")
        elif app.status in ("evaluated", "shortlisted"):
            engine.move_application(db, app, "rejected", actor.id, "not_selected")
            app.decision_reason = "Non retenu(e) à l'issue de la décision finale"
            app.decided_by, app.decided_at = actor.id, now
    req.closure_kind = "completed"
    req.closed_at = now
    engine.apply(db, "request", req, "close", actor, reason="final_decision")
    db.flush()
    db.refresh(req)
    audit.record(
        db,
        actor_id=actor.id,
        action="decision_recorded",
        entity_type="decision",
        entity_id=d.public_id,
        after={"kind": d.kind, "applications": sorted(selected),
               "justification": (justification or d.justification or "")[:2000]},
    )
    outcome = ("aucun candidat retenu" if d.kind == "hire_nobody"
               else f"{len(selected)} candidat(s) retenu(s)")
    notify(
        db,
        ({req.manager_id} | active_role_ids(db, Role.HR) | assigned_ids(db, req.id, "recruiter"))
        - {actor.id},
        "decision_recorded",
        "request",
        req.public_id,
        f"La DRH a enregistré la décision finale pour « {_title(req)} » : {outcome}.",
    )
    return state_out(req)


def cancel_request(
    db: Session, scope: Scope, actor: User, request_public_id: str, version: int, reason: str
) -> RequestStateOut:
    req = get_request(db, scope, request_public_id, lock=True)
    check_version(req, version)
    if req.status == "approved":
        d = _open_decision(db, req, lock=True)
        if d is not None and d.status == "validated":
            raise conflict("decision_validated", "A validated decision is closed, not cancelled")
        if d is not None:
            engine.move_decision(d, "superseded")
        app_ids = [a.id for a, _c in _applications(db, req)]
        live = db.scalar(
            select(func.count())
            .select_from(Interview)
            .where(
                Interview.application_id.in_(app_ids or [0]),
                Interview.status.in_(("proposed", "invited", "confirmed", "to_reschedule")),
            )
        )
        if live:
            raise AppError(
                409,
                "interviews_pending",
                "Cancel the planned interviews first",
                [{"pending": live}],
            )
    req.closure_kind = "cancelled"
    req.closed_reason = reason
    req.closed_at = utcnow()
    engine.apply(db, "request", req, "cancel", actor, reason=reason)
    db.flush()
    db.refresh(req)
    return state_out(req)
