"""SQL for stages 5 and 6. Every query on applications starts from `visible_applications`, which
applies the caller's scope in SQL: HR all, manager own requests, recruiter requests he is
assigned to (approved or closed)."""

from dataclasses import dataclass

from sqlalchemy import Select, and_, column, exists, false, func, literal, or_, select
from sqlalchemy.orm import Session

from app.dependencies.pagination import Page
from app.dependencies.scope import Scope
from app.models import (
    Application,
    Candidate,
    CandidateDocument,
    CvExperience,
    CvProfile,
    CvProject,
    CvSkillEvidence,
    JobPosting,
    ManagerOpinion,
    RecruitmentRequest,
    Role,
)
from app.modules.gestion_manager.repository import active_assignment


def scoped(stmt: Select, scope: Scope) -> Select:
    """`stmt` must already join RecruitmentRequest."""
    if scope.role == Role.HR:
        return stmt
    if scope.role == Role.MANAGER:
        return stmt.where(RecruitmentRequest.manager_id == scope.user_id)
    if scope.role in (Role.RECRUITER, Role.INTERNAL_EVALUATOR):
        return stmt.where(
            and_(
                RecruitmentRequest.status.in_(("approved", "closed")),
                active_assignment(scope, RecruitmentRequest.id, scope.role),
            )
        )
    return stmt.where(false())


def visible_applications(scope: Scope) -> Select:
    stmt = (
        select(Application, Candidate, JobPosting, RecruitmentRequest)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.request_id)
    )
    return scoped(stmt, scope)


def get_application(db: Session, scope: Scope, public_id: str, lock: bool = False):
    stmt = visible_applications(scope).where(Application.public_id == public_id)
    if lock:
        stmt = stmt.with_for_update(of=Application)
    return db.execute(stmt).first()


@dataclass(frozen=True)
class CvSearch:
    """Search over the imported CV profiles (never over contact fields)."""

    skill: str | None = None
    technology: str | None = None
    language: str | None = None
    min_experience_months: int | None = None
    q: str | None = None
    sort: str = "received_at"

    @property
    def active(self) -> bool:
        return any(
            v is not None
            for v in (
                self.skill,
                self.technology,
                self.language,
                self.min_experience_months,
                self.q,
            )
        )


def latest_profile_ids():
    """Latest imported profile of each application."""
    return (
        select(func.max(CvProfile.id).label("id"))
        .group_by(CvProfile.application_id)
        .scalar_subquery()
    )


def _in_json_list(col, value: str):
    """Case-insensitive membership in a JSON array of strings."""
    elem = func.json_array_elements_text(col).table_valued("value").alias("elem")
    return exists(
        select(literal(1)).select_from(elem).where(func.lower(column("value")) == value.lower())
    )


def _any_like(col, pat: str):
    """Some element of a JSON array of strings matches the ILIKE pattern (decoded text, so
    accented words match even though JSON stores them escaped)."""
    elem = func.json_array_elements_text(col).table_valued("value").alias("elem")
    return exists(
        select(literal(1)).select_from(elem).where(column("value").ilike(pat, escape="\\"))
    )


def _like(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _apply_cv_search(stmt: Select, cv: CvSearch) -> Select:
    if cv.skill:
        stmt = stmt.where(
            or_(
                _in_json_list(CvProfile.skills, cv.skill),
                exists().where(
                    CvSkillEvidence.profile_id == CvProfile.id,
                    func.lower(CvSkillEvidence.skill) == cv.skill.lower(),
                ),
            )
        )
    if cv.technology:
        stmt = stmt.where(
            or_(
                _in_json_list(CvProfile.technologies, cv.technology),
                exists().where(
                    CvExperience.profile_id == CvProfile.id,
                    _in_json_list(CvExperience.technologies, cv.technology),
                ),
            )
        )
    if cv.language:
        stmt = stmt.where(
            or_(
                _in_json_list(CvProfile.languages, cv.language),
                func.lower(CvProfile.document_language) == cv.language.lower(),
            )
        )
    if cv.min_experience_months is not None:
        stmt = stmt.where(CvProfile.estimated_experience_months >= cv.min_experience_months)
    if cv.q:
        pat = _like(cv.q)
        stmt = stmt.where(
            or_(
                _any_like(CvProfile.skills, pat),
                _any_like(CvProfile.technologies, pat),
                _any_like(CvProfile.certifications, pat),
                exists().where(
                    CvSkillEvidence.profile_id == CvProfile.id,
                    or_(
                        CvSkillEvidence.quotation.ilike(pat, escape="\\"),
                        CvSkillEvidence.skill.ilike(pat, escape="\\"),
                    ),
                ),
                exists().where(
                    CvExperience.profile_id == CvProfile.id,
                    or_(
                        CvExperience.title.ilike(pat, escape="\\"),
                        CvExperience.organization.ilike(pat, escape="\\"),
                        _any_like(CvExperience.responsibilities, pat),
                    ),
                ),
                exists().where(
                    CvProject.profile_id == CvProfile.id,
                    or_(
                        CvProject.name.ilike(pat, escape="\\"),
                        CvProject.description.ilike(pat, escape="\\"),
                    ),
                ),
            )
        )
    return stmt


def list_applications(
    db: Session,
    scope: Scope,
    request_id: int,
    page: Page,
    status: str | None,
    classification: str | None,
    cv: CvSearch | None = None,
):
    """Rows are (application, candidate, posting, request, latest profile or None)."""
    cv = cv or CvSearch()
    stmt = (
        visible_applications(scope)
        .add_columns(CvProfile)
        .outerjoin(
            CvProfile,
            and_(
                CvProfile.application_id == Application.id, CvProfile.id.in_(latest_profile_ids())
            ),
        )
        .where(RecruitmentRequest.id == request_id)
    )
    if status:
        stmt = stmt.where(Application.status == status)
    if classification:
        stmt = stmt.where(Application.classification == classification)
    if cv.active:
        stmt = _apply_cv_search(stmt.where(CvProfile.id.is_not(None)), cv)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    if cv.sort == "-experience":
        order = (CvProfile.estimated_experience_months.desc().nulls_last(), Application.id)
    elif cv.sort == "-received_at":
        order = (Application.created_at.desc(), Application.id.desc())
    else:
        order = (Application.created_at, Application.id)
    rows = db.execute(stmt.order_by(*order).offset(page.offset).limit(page.page_size)).all()
    return rows, total


def matching_evidence(db: Session, profile_ids: list[int], cv: CvSearch, per_profile: int = 3):
    """Cited passages that explain a match: the evidence of the searched skill or text."""
    if not profile_ids or not (cv.skill or cv.q):
        return {}
    conds = []
    if cv.skill:
        conds.append(func.lower(CvSkillEvidence.skill) == cv.skill.lower())
    if cv.q:
        pat = _like(cv.q)
        conds.append(
            or_(
                CvSkillEvidence.quotation.ilike(pat, escape="\\"),
                CvSkillEvidence.skill.ilike(pat, escape="\\"),
            )
        )
    out: dict[int, list[CvSkillEvidence]] = {}
    for ev in db.scalars(
        select(CvSkillEvidence)
        .where(CvSkillEvidence.profile_id.in_(profile_ids), or_(*conds))
        .order_by(CvSkillEvidence.profile_id, CvSkillEvidence.position)
    ):
        bucket = out.setdefault(ev.profile_id, [])
        if len(bucket) < per_profile:
            bucket.append(ev)
    return out


def status_counts(db: Session, posting_id: int) -> dict[str, int]:
    rows = db.execute(
        select(Application.status, func.count())
        .where(Application.posting_id == posting_id)
        .group_by(Application.status)
    ).all()
    return {s: n for s, n in rows}


def documents(db: Session, application_id: int) -> list[CandidateDocument]:
    return list(
        db.scalars(
            select(CandidateDocument)
            .where(CandidateDocument.application_id == application_id)
            .order_by(CandidateDocument.uploaded_at, CandidateDocument.id)
        )
    )


def document(db: Session, application_id: int, public_id: str) -> CandidateDocument | None:
    return db.scalar(
        select(CandidateDocument).where(
            CandidateDocument.application_id == application_id,
            CandidateDocument.public_id == public_id,
        )
    )


def latest_profile(db: Session, application_id: int) -> CvProfile | None:
    return db.scalar(
        select(CvProfile)
        .where(CvProfile.application_id == application_id)
        .order_by(CvProfile.imported_at.desc(), CvProfile.id.desc())
        .limit(1)
    )


def opinions_for(db: Session, application_id: int) -> list[ManagerOpinion]:
    return list(
        db.scalars(
            select(ManagerOpinion)
            .where(ManagerOpinion.application_id == application_id)
            .order_by(ManagerOpinion.requested_at, ManagerOpinion.id)
        )
    )


def visible_opinions(scope: Scope) -> Select:
    stmt = (
        select(ManagerOpinion, Application, Candidate, RecruitmentRequest)
        .join(Application, Application.id == ManagerOpinion.application_id)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.request_id)
    )
    return scoped(stmt, scope)


def open_posting(db: Session, posting_public_id: str, lock: bool = False):
    """A posting accepts applications while its request is approved and at stage 5."""
    stmt = (
        select(JobPosting, RecruitmentRequest)
        .join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.request_id)
        .where(
            JobPosting.public_id == posting_public_id,
            JobPosting.status == "approved",
            RecruitmentRequest.status == "approved",
            RecruitmentRequest.stage == 5,
        )
    )
    if lock:
        stmt = stmt.with_for_update(of=JobPosting)
    return db.execute(stmt).first()


def open_postings(db: Session, page: Page):
    stmt = (
        select(JobPosting)
        .join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.request_id)
        .where(
            JobPosting.status == "approved",
            RecruitmentRequest.status == "approved",
            RecruitmentRequest.stage == 5,
        )
    )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(JobPosting.updated_at.desc(), JobPosting.id)
        .offset(page.offset)
        .limit(page.page_size)
    )
    return list(rows), total


def candidate_by_email(db: Session, email: str) -> Candidate | None:
    return db.scalar(
        select(Candidate)
        .where(func.lower(Candidate.email) == email.lower())
        .order_by(Candidate.id)
        .limit(1)
    )


def application_exists(db: Session, candidate_id: int, posting_id: int) -> bool:
    return (
        db.scalar(
            select(Application.id).where(
                Application.candidate_id == candidate_id, Application.posting_id == posting_id
            )
        )
        is not None
    )
