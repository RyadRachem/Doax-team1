"""Plain-code checks on the draft. No LLM here: the same draft always gives the same result."""

import re
from datetime import date

from app.manager.draft import _VALUE_LABELS
from app.schemas.conversation import Gap
from app.schemas.recruitment import HRReview, RecruitmentDraft, SkillCategory, Urgency

MAX_REASONABLE_MUST_HAVES = 5
SENIOR_YEARS = 5
FAR_START_DAYS = 120


def find_gaps(draft: RecruitmentDraft, vague_points: list[str] | None = None) -> list[Gap]:
    """What HR still needs, most important first. Required gaps block sending."""
    gaps: list[Gap] = []

    for point in vague_points or []:
        gaps.append(Gap(key=f"clarify:{point.lower()}", required=False,
                        description=f"clarify this vague point: \"{point}\""))

    if not draft.job_title:
        gaps.append(Gap(key="job_title", required=True, description="the job title"))
    if not draft.responsibilities:
        gaps.append(Gap(key="responsibilities", required=True,
                        description="what the person will concretely do in their first months"))
    if not draft.skills:
        gaps.append(Gap(key="skills", required=True,
                        description="the technologies, tools or skills the job uses"))
    elif any(s.category is None for s in draft.skills) or not draft.must_haves():
        unclear = [s.name for s in draft.skills if s.category is None]
        gaps.append(Gap(key="skill_categories", required=True,
                        description="which skills are needed from day one and which can be learned after hiring"
                                    + (f" (not yet clear for: {', '.join(unclear)})" if unclear else "")))
    if draft.mentoring_available is None and not draft.team_context:
        gaps.append(Gap(key="team", required=False,
                        description="whether the person joins a team and whether someone can train or mentor them"))
    if draft.headcount is None:
        gaps.append(Gap(key="headcount", required=True, description="how many people to hire"))
    if not draft.location:
        gaps.append(Gap(key="location", required=True, description="where the person will work"))
    if not draft.start_date and draft.urgency is None:
        gaps.append(Gap(key="timing", required=False, description="when the person should start, and how urgent it is"))
    if not draft.experience:
        gaps.append(Gap(key="experience", required=False, description="the level of experience expected"))
    if draft.reason is None:
        gaps.append(Gap(key="reason", required=False,
                        description="why the position is needed (departure, new position, more workload, new project)"))
    if _over_restrictive(draft):
        gaps.append(Gap(key="challenge_requirements", required=False,
                        description="whether all these requirements (experience and must-have skills) are truly "
                                    "necessary, or whether a less experienced, mentored profile could work"))
    return gaps


def _years(experience: str | None) -> int | None:
    """Minimum years asked: '1 à 3 ans' -> 1, '5 ans minimum' -> 5."""
    if not experience:
        return None
    numbers = [int(n) for n in re.findall(r"\d+", experience)]
    return min(numbers) if numbers else None


def _over_restrictive(draft: RecruitmentDraft) -> bool:
    years = _years(draft.experience) or 0
    musts = len(draft.must_haves())
    return musts > MAX_REASONABLE_MUST_HAVES or (years >= SENIOR_YEARS and musts >= 3) or (
        years >= 3 and draft.mentoring_available is True
    )


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


_MISSING_LABELS = {
    "job_title": "l'intitulé du poste",
    "responsibilities": "les missions du poste",
    "skills": "les compétences recherchées",
    "skill_categories": "au moins une compétence indispensable, et le classement des autres",
    "headcount": "le nombre de postes",
    "location": "le lieu de travail",
}


def build_review(draft: RecruitmentDraft, today: date | None = None) -> HRReview:
    today = today or date.today()
    missing = []
    for gap in find_gaps(draft):
        if not gap.required or gap.key not in _MISSING_LABELS:
            continue
        if gap.key == "skill_categories" and draft.must_haves():
            unclear = ", ".join(s.name for s in draft.skills if s.category is None)
            missing.append(f"le niveau requis pour : {unclear} (indispensable, acquérable ou souhaitable)")
        else:
            missing.append(_MISSING_LABELS[gap.key])

    warnings: list[str] = []
    musts = draft.must_haves()
    years = _years(draft.experience)
    if len(musts) > MAX_REASONABLE_MUST_HAVES:
        warnings.append(f"{len(musts)} compétences indispensables : le profil risque d'être introuvable.")
    if years is not None and years >= SENIOR_YEARS and len(musts) >= 3:
        warnings.append(f"{years} ans d'expérience exigés en plus de {len(musts)} compétences indispensables.")
    if draft.mentoring_available and musts and not any(s.category == SkillCategory.learnable for s in draft.skills):
        warnings.append("Un encadrement est possible, mais aucune compétence n'est classée « acquérable ».")
    start = _parse_date(draft.start_date)
    if draft.urgency == Urgency.high and start and (start - today).days > FAR_START_DAYS:
        warnings.append("Demande marquée urgente, mais la date de début est dans plus de 4 mois.")
    if start and start < today:
        warnings.append("La date de début est déjà passée.")
    if draft.headcount and draft.headcount > 10:
        warnings.append(f"{draft.headcount} postes demandés : vérifier le volume.")

    return HRReview(complete=not missing, missing=missing, warnings=warnings, summary=_summary(draft))


def _summary(draft: RecruitmentDraft) -> str:
    """Deterministic one-paragraph summary for HR: built only from the draft, so nothing is invented."""
    if not draft.job_title:
        return ""
    parts = [f"{draft.headcount or '?'} × {draft.job_title}"]
    if draft.location:
        parts.append(f"à {draft.location}")
    if draft.start_date:
        parts.append(f"début {draft.start_date}")
    text = " ".join(parts) + "."
    if draft.reason:
        text += f" Motif : {_VALUE_LABELS['fr'][draft.reason.value]}."
    if draft.responsibilities:
        text += " Missions : " + "; ".join(draft.responsibilities[:3]) + "."
    musts = [s.name for s in draft.must_haves()]
    if musts:
        text += " Indispensable : " + ", ".join(musts) + "."
    learnable = [s.name for s in draft.skills if s.category == SkillCategory.learnable]
    if learnable:
        text += " Acquérable : " + ", ".join(learnable) + "."
    return text
