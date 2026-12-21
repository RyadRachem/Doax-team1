"""Building the request draft from the conversation: merge updates, block invented skills, render the summary."""

import unicodedata
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.recruitment import (
    HiringReason,
    HRReview,
    RecruitmentDraft,
    SkillCategory,
    SkillRequirement,
    Urgency,
)


class DraftUpdate(BaseModel):
    """What the LLM extracts from ONE manager message. Empty fields mean 'not mentioned'."""

    job_title: str | None = None
    department: str | None = None
    headcount: int | None = Field(None, ge=1)
    location: str | None = None
    start_date: str | None = None
    urgency: Urgency | None = None
    reason: HiringReason | None = None
    experience: str | None = None
    team_context: str | None = None
    mentoring_available: bool | None = None
    add_responsibilities: list[str] = Field(default_factory=list)
    remove_responsibilities: list[str] = Field(default_factory=list)
    skills: list[SkillRequirement] = Field(default_factory=list, description="New skills or category changes")
    remove_skills: list[str] = Field(default_factory=list)
    vague_points: list[str] = Field(default_factory=list)
    language: Literal["fr", "en"] | None = None

    @model_validator(mode="before")
    @classmethod
    def _tolerate_model_noise(cls, data):
        """Models sometimes write "None", "null" or "" for empty fields, or an unknown choice: read those as empty."""
        if not isinstance(data, dict):
            return data
        allowed = {"urgency": {e.value for e in Urgency}, "reason": {e.value for e in HiringReason},
                   "language": {"fr", "en"}}
        cleaned = {}
        for key, value in data.items():
            if isinstance(value, str) and value.strip().lower() in _EMPTY_WORDS:
                value = None
            if key in allowed and value is not None and value not in allowed[key]:
                value = None
            if isinstance(value, list):
                value = [v for v in value if not (isinstance(v, str) and v.strip().lower() in _EMPTY_WORDS)]
            cleaned[key] = value
        return {k: v for k, v in cleaned.items() if v is not None}


_EMPTY_WORDS = {"", "none", "null", "n/a", "na", "unknown", "inconnu", "non précisé", "non precise"}


_SCALAR_FIELDS = (
    "job_title", "department", "headcount", "location", "start_date",
    "urgency", "reason", "experience", "team_context", "mentoring_available",
)


def normalize(text: str) -> str:
    """Lowercase, no accents, single spaces: used to compare names."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


def merge_update(draft: RecruitmentDraft, update: DraftUpdate) -> RecruitmentDraft:
    data = draft.model_copy(deep=True)
    vague = {normalize(v) for v in update.vague_points}
    update = update.model_copy(update={"skills": [s for s in update.skills if normalize(s.name) not in vague]})

    for field in _SCALAR_FIELDS:
        value = getattr(update, field)
        if value is not None:
            setattr(data, field, value)

    removed = {normalize(r) for r in update.remove_responsibilities}
    data.responsibilities = [r for r in data.responsibilities if normalize(r) not in removed]
    known = {normalize(r) for r in data.responsibilities}
    for item in update.add_responsibilities:
        if item.strip() and normalize(item) not in known:
            data.responsibilities.append(item.strip())
            known.add(normalize(item))

    removed_skills = {normalize(s) for s in update.remove_skills}
    data.skills = [s for s in data.skills if normalize(s.name) not in removed_skills]
    for skill in update.skills:
        existing = next((s for s in data.skills if normalize(s.name) == normalize(skill.name)), None)
        if existing is None:
            data.skills.append(skill.model_copy())
        else:
            if skill.category is not None:
                existing.category = skill.category
            if skill.reason:
                existing.reason = skill.reason

    return data


def drop_invented_skills(draft: RecruitmentDraft, manager_text: str) -> tuple[RecruitmentDraft, list[str]]:
    """Keep only skills whose name the manager actually wrote. Returns the cleaned draft and what was dropped."""
    said = normalize(manager_text)
    kept, dropped = [], []
    for skill in draft.skills:
        (kept if normalize(skill.name) in said else dropped).append(skill)
    cleaned = draft.model_copy(update={"skills": kept})
    return cleaned, [s.name for s in dropped]


# ---- Summary shown to the manager before sending ----

_CATEGORY_LABELS = {
    "fr": {
        SkillCategory.must_have: "Indispensable",
        SkillCategory.learnable: "Acquérable après recrutement",
        SkillCategory.nice_to_have: "Souhaitable",
        None: "À préciser",
    },
    "en": {
        SkillCategory.must_have: "Must-have",
        SkillCategory.learnable: "Learnable",
        SkillCategory.nice_to_have: "Nice-to-have",
        None: "To be specified",
    },
}

_TEXT = {
    "fr": {
        "intro": "Voici la demande telle que je l'ai comprise :",
        "title": "Poste", "headcount": "Nombre de postes", "location": "Lieu", "start": "Date de début",
        "urgency": "Urgence", "reason": "Motif", "experience": "Expérience", "team": "Équipe", "missions": "Missions",
        "skills": "Compétences", "warnings": "Points d'attention", "missing": "Il manque encore",
        "ready": "Vous pouvez corriger n'importe quel point en me l'écrivant, ou cliquer sur « Envoyer à la DRH ».",
        "not_ready": "Complétez ces points en me répondant pour pouvoir envoyer la demande.",
        "unknown": "non précisé",
    },
    "en": {
        "intro": "Here is the request as I understood it:",
        "title": "Job", "headcount": "Positions", "location": "Location", "start": "Start date",
        "urgency": "Urgency", "reason": "Reason", "experience": "Experience", "team": "Team", "missions": "Responsibilities",
        "skills": "Skills", "warnings": "Points to check", "missing": "Still missing",
        "ready": "You can correct anything by writing to me, or click \"Send to HR\".",
        "not_ready": "Answer these points so the request can be sent.",
        "unknown": "not specified",
    },
}


_VALUE_LABELS = {
    "fr": {"low": "faible", "medium": "moyenne", "high": "élevée", "departure": "départ",
           "new_position": "création de poste", "workload": "hausse de la charge de travail",
           "new_initiative": "nouveau projet"},
    "en": {"low": "low", "medium": "medium", "high": "high", "departure": "departure",
           "new_position": "new position", "workload": "more workload", "new_initiative": "new project"},
}


def render_summary(draft: RecruitmentDraft, review: HRReview, language: str = "fr") -> str:
    t = _TEXT.get(language, _TEXT["fr"])
    labels = _CATEGORY_LABELS.get(language, _CATEGORY_LABELS["fr"])
    values = _VALUE_LABELS.get(language, _VALUE_LABELS["fr"])

    def val(v) -> str:
        if v is None or v == "":
            return t["unknown"]
        return values.get(v.value, v.value) if hasattr(v, "value") else str(v)

    lines = [t["intro"], ""]
    lines.append(f"**{t['title']}** : {val(draft.job_title)}")
    lines.append(f"**{t['headcount']}** : {val(draft.headcount)} · **{t['location']}** : {val(draft.location)}")
    lines.append(f"**{t['start']}** : {val(draft.start_date)} · **{t['urgency']}** : {val(draft.urgency)}")
    lines.append(f"**{t['reason']}** : {val(draft.reason)} · **{t['experience']}** : {val(draft.experience)}")
    if draft.team_context:
        lines.append(f"**{t['team']}** : {draft.team_context}")
    if draft.responsibilities:
        lines += ["", f"**{t['missions']}**"] + [f"- {r}" for r in draft.responsibilities]
    if draft.skills:
        lines += ["", f"**{t['skills']}**"]
        for skill in draft.skills:
            label = labels[skill.category]
            same = skill.reason and normalize(skill.reason) in normalize(label)
            reason = f" ({skill.reason})" if skill.reason and not same else ""
            lines.append(f"- {skill.name} : {label}{reason}")
    if review.warnings:
        lines += ["", f"**{t['warnings']}**"] + [f"- {w}" for w in review.warnings]
    if review.missing:
        lines += ["", f"**{t['missing']}**"] + [f"- {m}" for m in review.missing]
        lines += ["", t["not_ready"]]
    else:
        lines += ["", t["ready"]]
    return "\n".join(lines)
