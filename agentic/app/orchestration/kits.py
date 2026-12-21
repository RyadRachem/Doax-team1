"""Interview kits: for each candidate, a short brief and questions per evaluation criterion.

The model writes, the code checks:
  - only what planning needs is sent (CV summary, no name or contact details), wrapped as untrusted data;
  - questions must target the given criteria (others are dropped), 2 to 3 per criterion;
  - questions about personal topics (age, family, health, religion, origin...) are dropped: they are
    discriminatory and must never be suggested;
  - if the model fails or is too slow, a template kit is used, so the workflow never breaks.
"""

import json
import logging
import re
from collections.abc import Callable
from typing import Literal, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.core.llm import clean_reply, get_agent_model
from app.guardrails.injection import DATA_RULE, wrap_untrusted
from app.manager.draft import normalize
from app.schemas.scheduling import ShortlistedCandidate

logger = logging.getLogger(__name__)

MIN_PER_CRITERION, MAX_PER_CRITERION = 2, 3
MAX_TEXT = 400
MAX_SUMMARY = 900

PERSONAL_TOPICS = re.compile(
    r"\b(âge|age|quel âge|how old|enceinte|grossesse|pregnan\w*|mari[ée]e?s?|married|marriage|enfants?|children"
    r"|famille|family|religi\w*|origines?|origins?|ethni\w*|nationalit\w*|santé|health|handicap\w*|disabilit\w*"
    r"|opinions? politiques?|political|syndica\w*|union member\w*)\b",
    re.IGNORECASE,
)


class KitQuestion(BaseModel):
    criterion: str = Field(..., description="Exactly one of the given criteria")
    question: str = Field(..., description="The question to ask the candidate, in the candidate's language")
    look_for: str = Field("", description="What a good answer shows, in French, for the assessor")


class KitDraft(BaseModel):
    """What the model returns."""

    summary: str = Field(..., description="2-3 sentences in French: profile, strengths, what to check")
    focus_points: list[str] = Field(default_factory=list, description="Up to 4 points to check, in French")
    questions: list[KitQuestion] = Field(default_factory=list)


class InterviewKit(BaseModel):
    application_id: str
    candidate_label: str
    language: str
    interview_id: str | None = None
    slot: str | None = None
    summary: str
    focus_points: list[str] = Field(default_factory=list)
    questions: list[KitQuestion]
    generated_by: Literal["ai", "template"]
    note: str | None = None


class KitWriter(Protocol):
    def write(self, candidate: ShortlistedCandidate, criteria: list[str], job_title: str) -> KitDraft: ...


_LANGUAGES = {"fr": "français", "en": "anglais"}

KIT_SYSTEM = """Tu prépares un kit d'entretien pour les évaluateurs de Doxa.
Règles :
- Pour chaque critère donné, écris 2 ou 3 questions. Le champ « criterion » reprend exactement le nom du critère.
  N'ajoute aucun autre critère.
- Les questions sont posées au candidat : écris-les en {language}. Le résumé, les points d'attention et
  « look_for » sont pour l'évaluateur : écris-les en français.
- Appuie-toi sur le CV : vérifie les points forts annoncés et creuse les points faibles. N'invente aucune
  expérience que le CV ne mentionne pas.
- Questions strictement professionnelles : jamais d'âge, de famille, de santé, de religion, d'origine,
  d'opinions ou de situation personnelle.
- {data_rule}"""


def kit_messages(candidate: ShortlistedCandidate, criteria: list[str], job_title: str) -> list:
    cv = {"skills": candidate.skills, "years_experience": candidate.years_experience,
          "highlights": candidate.highlights, "gaps": candidate.gaps}
    language = _LANGUAGES.get(candidate.language, "français")
    return [
        SystemMessage(KIT_SYSTEM.format(language=language, data_rule=DATA_RULE)),
        HumanMessage(f"Poste : {job_title}\nCritères à évaluer : {', '.join(criteria)}\n"
                     f"Résumé du CV du candidat :\n"
                     + wrap_untrusted("cv_summary", json.dumps(cv, ensure_ascii=False))),
    ]


class LLMKitWriter:
    def __init__(self, model_factory: Callable = get_agent_model):
        self.model_factory = model_factory

    def write(self, candidate: ShortlistedCandidate, criteria: list[str], job_title: str) -> KitDraft:
        model = self.model_factory().with_structured_output(KitDraft, method="function_calling")
        draft = model.invoke(kit_messages(candidate, criteria, job_title))
        if not isinstance(draft, KitDraft):
            draft = KitDraft.model_validate(draft)
        return draft


# ---- checks and fallback ----

_TEMPLATES = {
    "fr": [
        "Décrivez un projet récent où vous avez travaillé sur {c}. Quel était votre rôle exact ?",
        "Quelle a été la difficulté la plus importante rencontrée avec {c}, et comment l'avez-vous résolue ?",
        "Comment vérifiez-vous la qualité de votre travail sur {c} (tests, revues, mesures) ?",
    ],
    "en": [
        "Describe a recent project where you worked on {c}. What exactly was your role?",
        "What was the hardest problem you faced with {c}, and how did you solve it?",
        "How do you check the quality of your work on {c} (tests, reviews, metrics)?",
    ],
}
_LOOK_FOR = "Des exemples concrets, des choix justifiés et des résultats mesurables."


def _short(text: str, limit: int = MAX_TEXT) -> str:
    """Trim to `limit` characters at a word boundary."""
    text = " ".join(clean_reply(str(text)).split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def template_questions(criterion: str, language: str, count: int) -> list[KitQuestion]:
    templates = _TEMPLATES.get(language, _TEMPLATES["fr"])
    return [KitQuestion(criterion=criterion, question=t.format(c=criterion), look_for=_LOOK_FOR)
            for t in templates[:count]]


def check_draft(draft: KitDraft, criteria: list[str], language: str) -> tuple[KitDraft, list[str]]:
    """Keep only valid questions, fill missing ones from templates. Returns (clean draft, notes)."""
    canonical = {normalize(c): c for c in criteria}
    by_criterion: dict[str, list[KitQuestion]] = {c: [] for c in criteria}
    notes = []
    for q in draft.questions:
        criterion = canonical.get(normalize(q.criterion))
        text = _short(q.question)
        if criterion is None or not text:
            continue
        if PERSONAL_TOPICS.search(text):
            notes.append("une question personnelle a été retirée")
            continue
        if len(by_criterion[criterion]) < MAX_PER_CRITERION:
            by_criterion[criterion].append(KitQuestion(criterion=criterion, question=text,
                                                       look_for=_short(q.look_for)))
    for criterion, questions in by_criterion.items():
        if len(questions) < MIN_PER_CRITERION:
            questions += template_questions(criterion, language, MIN_PER_CRITERION - len(questions))
            notes.append(f"questions complétées par le modèle type pour « {criterion} »")
    focus = [_short(p) for p in draft.focus_points if _short(p) and not PERSONAL_TOPICS.search(p)][:4]
    clean = KitDraft(summary=_short(draft.summary, MAX_SUMMARY), focus_points=focus,
                     questions=[q for c in criteria for q in by_criterion[c]])
    return clean, notes


def template_kit(candidate: ShortlistedCandidate, criteria: list[str]) -> KitDraft:
    skills = ", ".join(candidate.skills[:5]) or "non précisées"
    years = f"{candidate.years_experience} an(s) d'expérience" if candidate.years_experience is not None else \
        "expérience non précisée"
    focus = [f"Vérifier : {gap}" for gap in candidate.gaps[:3]]
    return KitDraft(summary=f"{years} ; compétences : {skills}.", focus_points=focus,
                    questions=[q for c in criteria
                               for q in template_questions(c, candidate.language, MIN_PER_CRITERION)])
