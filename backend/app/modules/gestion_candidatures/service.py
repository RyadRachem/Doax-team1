"""Stage 5 (reception of applications and CVs) and stage 6 (preselection, manager opinions)."""

from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.security import utcnow
from app.dependencies.pagination import Page
from app.dependencies.scope import Scope
from app.models import (
    Application,
    Candidate,
    CandidateDocument,
    JobPosting,
    ManagerOpinion,
    RecruitmentRequest,
    Role,
    User,
)
from app.modules.gestion_candidatures import repository as repo
from app.modules.gestion_candidatures.schemas import (
    ApplicationCreate,
    ApplicationListItem,
    ApplicationOut,
    ApplicationPage,
    ClassifyIn,
    CvSummaryOut,
    DocumentOut,
    EvidenceMatch,
    OpinionAnswerIn,
    OpinionOut,
    PublicApplicationOut,
    PublicPostingOut,
    StageOut,
)
from app.modules.gestion_manager.service import check_version, get_request
from app.services import audit, storage
from app.services.email import deliver_after_commit
from app.services.notify import assigned_ids, notify
from app.services.workflow import engine

UNDECIDED = ("received", "screening")


# ---------------- output ----------------


def document_out(d: CandidateDocument) -> DocumentOut:
    return DocumentOut(
        id=d.public_id,
        doc_type=d.doc_type,
        original_filename=d.original_filename,
        content_type=d.content_type,
        size_bytes=d.size_bytes,
        sha256=d.sha256,
        uploaded_at=d.uploaded_at,
    )


def opinion_out(
    o: ManagerOpinion, app: Application, cand: Candidate, req: RecruitmentRequest
) -> OpinionOut:
    return OpinionOut(
        id=o.public_id,
        application_id=app.public_id,
        candidate_name=cand.full_name,
        request_id=req.public_id,
        question=o.question,
        status=o.status,
        opinion=o.opinion,
        comment=o.comment,
        requested_at=o.requested_at,
        given_at=o.given_at,
    )


def application_out(db: Session, row) -> ApplicationOut:
    app, cand, posting, req = row
    docs = {d.id: d for d in repo.documents(db, app.id)}
    profile = repo.latest_profile(db, app.id)
    cv = None
    if profile is not None:
        cv = CvSummaryOut(
            id=profile.public_id,
            document_id=docs[profile.document_id].public_id if profile.document_id in docs else "",
            document_language=profile.document_language,
            skills=list(profile.skills or []),
            technologies=list(profile.technologies or []),
            languages=list(profile.languages or []),
            certifications=list(profile.certifications or []),
            estimated_experience_months=profile.estimated_experience_months,
            stated_seniority=profile.stated_seniority,
            quality_flags=list(profile.quality_flags or []),
            imported_at=profile.imported_at,
        )
    return ApplicationOut(
        id=app.public_id,
        request_id=req.public_id,
        posting_id=posting.public_id,
        candidate_id=cand.public_id,
        full_name=cand.full_name,
        email=cand.email,
        phone=cand.phone,
        city=cand.city,
        status=app.status,
        classification=app.classification,
        screening_note=app.screening_note,
        decision_reason=app.decision_reason,
        decided_at=app.decided_at,
        source=app.source,
        channel=app.channel,
        cover_message=app.cover_message,
        received_at=app.created_at,
        version=app.version,
        documents=[document_out(d) for d in docs.values()],
        cv_profile=cv,
        opinions=[opinion_out(o, app, cand, req) for o in repo.opinions_for(db, app.id)],
    )


def stage_out(req: RecruitmentRequest) -> StageOut:
    return StageOut(
        request_id=req.public_id, status=req.status, stage=req.stage, version=req.version
    )


# ---------------- lookups ----------------


def get_application(db: Session, scope: Scope, public_id: str, lock: bool = False):
    row = repo.get_application(db, scope, public_id, lock=lock)
    if row is None:
        raise not_found("Application not found")
    return row


def _posting_of(db: Session, req: RecruitmentRequest) -> JobPosting:
    posting = db.scalar(select(JobPosting).where(JobPosting.request_id == req.id))
    if posting is None or posting.status != "approved":
        raise AppError(409, "wrong_stage", "The job posting of this request is not approved")
    return posting


def _find_or_create_candidate(
    db: Session, full_name: str, email: str, phone: str | None, city: str | None
) -> Candidate:
    """Reuses the person known under this e-mail without touching their verified fields."""
    cand = repo.candidate_by_email(db, email)
    if cand is None:
        cand = Candidate(full_name=full_name, email=email, phone=phone, city=city)
        db.add(cand)
        db.flush()
    return cand


def _refresh(db: Session, row):
    for obj in row:
        db.refresh(obj)
    return row


# ---------------- stage 5: listing and reading ----------------


def list_applications(
    db: Session,
    scope: Scope,
    request_public_id: str,
    page: Page,
    status: str | None,
    classification: str | None,
    cv: repo.CvSearch | None = None,
) -> ApplicationPage:
    cv = cv or repo.CvSearch()
    req = get_request(db, scope, request_public_id)
    rows, total = repo.list_applications(db, scope, req.id, page, status, classification, cv)
    posting = db.scalar(select(JobPosting).where(JobPosting.request_id == req.id))
    evidence = repo.matching_evidence(db, [p.id for *_x, p in rows if p is not None], cv)
    return ApplicationPage(
        items=[
            ApplicationListItem(
                id=a.public_id,
                candidate_id=c.public_id,
                candidate_name=c.full_name,
                status=a.status,
                classification=a.classification,
                source=a.source,
                channel=a.channel,
                received_at=a.created_at,
                version=a.version,
                skills=list(prof.skills or []) if prof else [],
                estimated_experience_months=prof.estimated_experience_months if prof else None,
                matches=[
                    EvidenceMatch(
                        skill=e.skill,
                        evidence_type=e.evidence_type,
                        page=e.page,
                        quotation=e.quotation,
                    )
                    for e in evidence.get(prof.id, [])
                ]
                if prof
                else [],
            )
            for a, c, _p, _r, prof in rows
        ],
        total=total,
        page=page.page,
        page_size=page.page_size,
        counts=repo.status_counts(db, posting.id) if posting else {},
    )


# ---------------- stage 5: intake ----------------


def create_by_recruiter(
    db: Session, scope: Scope, actor: User, request_public_id: str, data: ApplicationCreate
) -> ApplicationOut:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 5)
    posting = _posting_of(db, req)
    cand = _find_or_create_candidate(db, data.full_name, data.email, data.phone, data.city)
    if repo.application_exists(db, cand.id, posting.id):
        raise conflict("already_applied", "This candidate already applied to this posting")
    app = Application(
        candidate_id=cand.id,
        posting_id=posting.id,
        status="received",
        source="recruiter",
        channel=data.channel,
        cover_message=data.cover_message,
    )
    db.add(app)
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="application_created",
        entity_type="application",
        entity_id=app.public_id,
        after={"source": "recruiter", "channel": data.channel, "request": req.public_id},
    )
    return application_out(db, _refresh(db, (app, cand, posting, req)))


def list_open_postings(db: Session, page: Page) -> tuple[list[PublicPostingOut], int]:
    rows, total = repo.open_postings(db, page)
    return [public_posting_out(p) for p in rows], total


def public_posting_out(p: JobPosting) -> PublicPostingOut:
    return PublicPostingOut(
        id=p.public_id,
        title=p.title,
        responsibilities=p.responsibilities,
        work_location=p.work_location,
        qualifications=p.qualifications,
        employment_terms=p.employment_terms,
        required_documents=list(p.required_documents or []),
    )


def get_open_posting(db: Session, posting_public_id: str) -> PublicPostingOut:
    row = repo.open_posting(db, posting_public_id)
    if row is None:
        raise not_found("This job posting is not open for applications")
    return public_posting_out(row[0])


def public_apply(
    db: Session,
    posting_public_id: str,
    *,
    full_name: str,
    email: str,
    phone: str | None,
    city: str | None,
    cover_message: str | None,
    files: list[tuple[str, str | None, bytes]],  # (doc_type, filename, bytes)
) -> PublicApplicationOut:
    row = repo.open_posting(db, posting_public_id, lock=True)
    if row is None:
        raise not_found("This job posting is not open for applications")
    posting, req = row
    given = [t for t, _n, _b in files]
    missing = [d for d in (posting.required_documents or ["cv"]) if d not in given]
    if "cv" not in given and "cv" not in missing:
        missing.insert(0, "cv")
    if missing:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": f"documents.{d}", "code": "missing"} for d in missing],
        )
    cand = _find_or_create_candidate(db, full_name, email, phone, city)
    if repo.application_exists(db, cand.id, posting.id):
        raise conflict("already_applied", "You already applied to this posting")
    app = Application(
        candidate_id=cand.id,
        posting_id=posting.id,
        status="received",
        source="public_form",
        cover_message=cover_message,
        consent_at=utcnow(),
    )
    db.add(app)
    db.flush()
    stored: list[str] = []
    try:
        for doc_type, filename, data in files:
            f = storage.save(data, doc_type=doc_type)
            stored.append(f.storage_key)
            db.add(
                CandidateDocument(
                    application_id=app.id,
                    doc_type=doc_type,
                    sha256=f.sha256,
                    original_filename=storage.clean_filename(filename),
                    content_type=f.content_type,
                    size_bytes=f.size_bytes,
                    storage_key=f.storage_key,
                )
            )
        db.flush()
    except Exception:
        for key in stored:
            storage.delete_quietly(key)
        raise
    audit.record(
        db,
        actor_id=None,
        action="application_received",
        entity_type="application",
        entity_id=app.public_id,
        after={"source": "public_form", "documents": given, "request": req.public_id},
    )
    notify(
        db,
        assigned_ids(db, req.id, "recruiter"),
        "application_received",
        "application",
        app.public_id,
        f"Nouvelle candidature reçue pour « {posting.title or req.public_id} ».",
    )
    title = posting.title or "le poste"
    deliver_after_commit(
        db,
        purpose="application_received",
        to=email,
        subject=f"Candidature reçue : {title}",
        body=(
            f"Bonjour {full_name},\n\n"
            f"Nous avons bien reçu votre candidature pour {title} "
            f"(référence {app.public_id}). Elle sera étudiée avec attention ; "
            "nous reviendrons vers vous par e-mail.\n\nL'équipe recrutement Doxa"
        ),
        object_ref=app.public_id,
    )
    return PublicApplicationOut(
        reference=app.public_id, status=app.status, documents_received=given
    )


# ---------------- stage 5: sorting and documents ----------------


def _require_open_for_screening(req: RecruitmentRequest) -> None:
    engine.require_stage(req, 5, 6)


def classify(
    db: Session, scope: Scope, actor: User, application_public_id: str, data: ClassifyIn
) -> ApplicationOut:
    row = get_application(db, scope, application_public_id, lock=True)
    app, _cand, _posting, req = row
    _require_open_for_screening(req)
    check_version(app, data.version)
    if app.status not in UNDECIDED:
        raise AppError(
            409,
            "invalid_status",
            "Only an application not yet decided can be classified",
            [{"status": app.status}],
        )
    before = {"classification": app.classification, "note": app.screening_note}
    app.classification = data.classification
    app.screening_note = data.note
    if app.status == "received":
        engine.move_application(db, app, "screening", actor.id, "classified")
    else:
        app.version += 1
    audit.record(
        db,
        actor_id=actor.id,
        action="application_classified",
        entity_type="application",
        entity_id=app.public_id,
        before=before,
        after={"classification": data.classification, "note": data.note},
    )
    db.flush()
    return application_out(db, _refresh(db, row))


def upload_document(
    db: Session,
    scope: Scope,
    actor: User,
    application_public_id: str,
    doc_type: str,
    filename: str | None,
    data: bytes,
) -> DocumentOut:
    row = get_application(db, scope, application_public_id, lock=True)
    app, _cand, _posting, req = row
    _require_open_for_screening(req)
    if app.status not in UNDECIDED:
        raise AppError(409, "invalid_status", "Documents are added before the screening decision")
    f = storage.save(data, doc_type=doc_type)
    doc = CandidateDocument(
        application_id=app.id,
        doc_type=doc_type,
        sha256=f.sha256,
        original_filename=storage.clean_filename(filename),
        content_type=f.content_type,
        size_bytes=f.size_bytes,
        storage_key=f.storage_key,
    )
    try:
        db.add(doc)
        db.flush()
    except Exception:
        storage.delete_quietly(f.storage_key)
        raise
    db.refresh(doc)
    audit.record(
        db,
        actor_id=actor.id,
        action="document_uploaded",
        entity_type="document",
        entity_id=doc.public_id,
        after={"application": app.public_id, "doc_type": doc_type, "sha256": f.sha256},
    )
    return document_out(doc)


def document_file(
    db: Session, scope: Scope, actor: User, application_public_id: str, document_public_id: str
) -> tuple[Path, CandidateDocument]:
    app, *_ = get_application(db, scope, application_public_id)
    doc = repo.document(db, app.id, document_public_id)
    if doc is None or not doc.storage_key:
        raise not_found("Document not found")
    path = storage.path_for(doc.storage_key)
    audit.record(
        db,
        actor_id=actor.id,
        action="document_downloaded",
        entity_type="document",
        entity_id=doc.public_id,
    )
    return path, doc


def withdraw(
    db: Session, scope: Scope, actor: User, application_public_id: str, version: int, reason: str
) -> ApplicationOut:
    row = get_application(db, scope, application_public_id, lock=True)
    app, *_ = row
    check_version(app, version)
    engine.move_application(db, app, "withdrawn", actor.id, reason)
    db.flush()
    return application_out(db, _refresh(db, row))


# ---------------- stage 6: preselection ----------------


def start_preselection(
    db: Session, scope: Scope, actor: User, request_public_id: str, version: int
) -> StageOut:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 5)
    check_version(req, version)
    posting = _posting_of(db, req)
    received = db.scalar(
        select(func.count()).select_from(Application).where(Application.posting_id == posting.id)
    )
    if not received:
        raise AppError(409, "no_applications", "No application was received for this posting")
    engine.advance_stage(db, req, "preselection_started", actor)
    db.flush()
    db.refresh(req)
    return stage_out(req)


def complete_preselection(
    db: Session, scope: Scope, actor: User, request_public_id: str, version: int
) -> StageOut:
    req = get_request(db, scope, request_public_id, lock=True)
    engine.require_stage(req, 6)
    check_version(req, version)
    counts = repo.status_counts(db, _posting_of(db, req).id)
    pending = sum(counts.get(s, 0) for s in UNDECIDED)
    if pending:
        raise AppError(
            409,
            "undecided_applications",
            "Every application must be shortlisted or rejected first",
            [{"undecided": pending}],
        )
    if not counts.get("shortlisted"):
        raise AppError(409, "empty_shortlist", "At least one candidate must be shortlisted")
    engine.advance_stage(db, req, "preselection_completed", actor)
    notify(
        db,
        assigned_ids(db, req.id, "internal_evaluator") | {req.manager_id},
        "shortlist_ready",
        "request",
        req.public_id,
        f"La liste restreinte de « {req.title or req.public_id} » est prête "
        f"({counts['shortlisted']} candidat(s)) : les entretiens peuvent être planifiés.",
    )
    db.flush()
    db.refresh(req)
    return stage_out(req)


def decide(
    db: Session,
    scope: Scope,
    actor: User,
    application_public_id: str,
    version: int,
    justification: str,
    to: str,
) -> ApplicationOut:
    """Shortlist, reject or reopen (back to screening) one application, during stage 6."""
    row = get_application(db, scope, application_public_id, lock=True)
    app, _cand, _posting, req = row
    engine.require_stage(req, 6)
    check_version(app, version)
    if to == "screening" and app.status not in ("shortlisted", "rejected"):
        raise AppError(409, "invalid_status", "Only a decided application can be reopened")
    engine.move_application(
        db, app, to, actor.id, justification, audit_action=f"application_{_ACTION[to]}"
    )
    if to == "screening":
        app.decision_reason = None
        app.decided_by = None
        app.decided_at = None
    else:
        app.decision_reason = justification
        app.decided_by = actor.id
        app.decided_at = utcnow()
    db.flush()
    return application_out(db, _refresh(db, row))


_ACTION = {"shortlisted": "shortlisted", "rejected": "rejected", "screening": "reopened"}


# ---------------- stage 6: manager opinions ----------------


def request_opinion(
    db: Session, scope: Scope, actor: User, application_public_id: str, question: str
) -> OpinionOut:
    row = get_application(db, scope, application_public_id, lock=True)
    app, cand, _posting, req = row
    engine.require_stage(req, 5, 6)
    if app.status not in UNDECIDED:
        raise AppError(409, "invalid_status", "The opinion is asked before the screening decision")
    if any(o.status == "requested" for o in repo.opinions_for(db, app.id)):
        raise conflict("opinion_pending", "An opinion is already pending for this application")
    o = ManagerOpinion(
        application_id=app.id,
        manager_id=req.manager_id,
        requested_by=actor.id,
        question=question,
        status="requested",
    )
    db.add(o)
    db.flush()
    db.refresh(o)
    audit.record(
        db,
        actor_id=actor.id,
        action="opinion_requested",
        entity_type="opinion",
        entity_id=o.public_id,
        after={"application": app.public_id},
    )
    notify(
        db,
        {req.manager_id},
        "opinion_requested",
        "opinion",
        o.public_id,
        f"Votre avis est demandé sur la candidature de {cand.full_name or 'un candidat'} "
        f"(« {req.title or req.public_id} »).",
    )
    return opinion_out(o, app, cand, req)


def list_opinions(db: Session, scope: Scope, actor: User, status: str | None) -> list[OpinionOut]:
    stmt = repo.visible_opinions(scope)
    if actor.role == Role.MANAGER:
        stmt = stmt.where(ManagerOpinion.manager_id == actor.id)
    if status:
        stmt = stmt.where(ManagerOpinion.status == status)
    rows = db.execute(stmt.order_by(ManagerOpinion.requested_at.desc()).limit(200)).all()
    return [opinion_out(o, a, c, r) for o, a, c, r in rows]


def answer_opinion(
    db: Session, scope: Scope, actor: User, opinion_public_id: str, data: OpinionAnswerIn
) -> OpinionOut:
    row = db.execute(
        repo.visible_opinions(scope)
        .where(ManagerOpinion.public_id == opinion_public_id)
        .with_for_update(of=ManagerOpinion)
    ).first()
    if row is None:
        raise not_found("Opinion request not found")
    o, app, cand, req = row
    if o.manager_id != actor.id:
        raise forbidden("not_addressee", "This opinion was asked to another manager")
    engine.give_opinion(o, data.opinion, data.comment, utcnow())
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="opinion_given",
        entity_type="opinion",
        entity_id=o.public_id,
        after={"opinion": data.opinion},
    )
    notify(
        db,
        {o.requested_by},
        "opinion_given",
        "opinion",
        o.public_id,
        f"Le manager a donné son avis ({data.opinion}) sur {cand.full_name or 'la candidature'}.",
    )
    return opinion_out(o, app, cand, req)
