"""Runs when the request reaches HR: uses the request's fields to search the data, so HR can decide fast.

It only reports facts. It never recommends approving or rejecting.
"""

from app.core.permissions import UserContext
from app.manager.draft import normalize
from app.schemas.recruitment import HRBriefing, PastOutcome, RecruitmentDraft, SimilarRequest
from app.tools import ai_tools
from app.tools.backend_client import BackendClient, MockBackendClient

DUPLICATE_THRESHOLD = 0.5
_STATUS_FR = {"approved": "approuvée", "rejected": "refusée", "submitted": "en attente", "returned": "retournée"}


def build_hr_briefing(draft: RecruitmentDraft, user: UserContext, backend: BackendClient) -> HRBriefing:
    similar = ai_tools.compare_roles(draft, user, backend)

    open_duplicates = []
    past_outcomes = []
    for rec in backend.get_recruitments(user):
        score = ai_tools.title_similarity(draft.job_title or "", rec["job_title"])
        same_department = not draft.department or not rec.get("department") or (
            normalize(draft.department) == normalize(rec["department"]))
        if score < DUPLICATE_THRESHOLD or not same_department:
            continue
        if rec["status"] == "open":
            open_duplicates.append(SimilarRequest(
                request_id=rec["request_id"], job_title=rec["job_title"], department=rec.get("department"),
                status="open", created_at="", similarity=score))
        elif rec.get("filled") is not None:  # the real backend has no fill outcome: nothing to report
            past_outcomes.append(PastOutcome(recruitment_id=rec["recruitment_id"], job_title=rec["job_title"],
                                             filled=rec["filled"], days_to_fill=rec.get("days_to_fill")))

    must_haves = [s.name for s in draft.must_haves()]
    # The CV pool search is a demo over fictional profiles: never show its counts next to real requests.
    demo = isinstance(backend, MockBackendClient)
    matching = ai_tools.search_cvs(must_haves, user) if must_haves and demo else None

    briefing = HRBriefing(similar_requests=similar[:3], open_duplicates=open_duplicates,
                          matching_cvs=matching, past_outcomes=past_outcomes)
    briefing.highlights = _highlights(briefing)
    return briefing


def _highlights(b: HRBriefing) -> list[str]:
    lines = []
    if b.open_duplicates:
        d = b.open_duplicates[0]
        lines.append(f"Un recrutement est déjà ouvert pour un poste proche : « {d.job_title} » ({d.request_id}).")
    else:
        lines.append("Aucun recrutement ouvert pour un poste similaire.")
    if b.similar_requests:
        s = b.similar_requests[0]
        status = _STATUS_FR.get(s.status, s.status)
        lines.append(f"Demande similaire : « {s.job_title} » du {s.created_at}, statut : {status}.")
    if b.matching_cvs is not None:
        lines.append(f"{b.matching_cvs.count} CV déjà dans le système possèdent toutes les compétences "
                     f"indispensables ({', '.join(b.matching_cvs.must_haves_used)}).")
    filled = [p for p in b.past_outcomes if p.filled and p.days_to_fill]
    if filled:
        lines.append(f"Dernier recrutement similaire pourvu en {filled[0].days_to_fill} jours.")
    elif b.past_outcomes:
        lines.append("Le dernier recrutement similaire n'a pas été pourvu.")
    return lines
