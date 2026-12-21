"""Stand-ins for Fadoua's tools, with the same names. Replace the bodies with her functions when they are ready.

Her real versions will use RAG over CVs and embeddings; these mocks use simple word overlap on mock data.
"""

from app.core.permissions import UserContext
from app.manager.draft import normalize
from app.schemas.recruitment import MatchingCVs, RecruitmentDraft, SimilarRequest
from app.tools import mock_data
from app.tools.backend_client import BackendClient


def _words(text: str) -> set[str]:
    stop = {"de", "du", "des", "la", "le", "les", "un", "une", "et", "en", "a"}
    return {w for w in normalize(text).replace("-", " ").split() if w not in stop}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def title_similarity(title_a: str, title_b: str) -> float:
    """0 to 1: share of job-title words in common."""
    return round(_jaccard(_words(title_a), _words(title_b)), 2)


def similarity(title_a: str, skills_a: list[str], title_b: str, skills_b: list[str]) -> float:
    """0 to 1: 60% job title words, 40% skills in common."""
    skill_score = _jaccard({normalize(s) for s in skills_a}, {normalize(s) for s in skills_b})
    return round(0.6 * title_similarity(title_a, title_b) + 0.4 * skill_score, 2)


def compare_roles(draft: RecruitmentDraft, user: UserContext, backend: BackendClient,
                  threshold: float = 0.3) -> list[SimilarRequest]:
    """Existing hiring requests similar to this draft, most similar first."""
    skills = [s.name for s in draft.skills]
    results = []
    for request in backend.get_existing_requests(user):
        score = similarity(draft.job_title or "", skills, request["job_title"], request.get("skills", []))
        if score >= threshold:
            results.append(SimilarRequest(
                request_id=request["request_id"], job_title=request["job_title"],
                department=request.get("department"), status=request["status"],
                created_at=request["created_at"], similarity=score))
    return sorted(results, key=lambda r: r.similarity, reverse=True)


def search_cvs(must_haves: list[str], user: UserContext, max_examples: int = 3) -> MatchingCVs:
    """CVs already in the system that show every must-have skill."""
    wanted = {normalize(s) for s in must_haves}
    matches = [c["ref"] for c in mock_data.CANDIDATE_POOL
               if wanted and wanted <= {normalize(s) for s in c["skills"]}]
    return MatchingCVs(count=len(matches), must_haves_used=must_haves, examples=matches[:max_examples])
