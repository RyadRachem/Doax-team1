"""Classify individual CV passages, without inferring proficiency or suitability."""
import re

from app.schemas.candidate import EvidenceType, SkillEvidence
from .review import ReviewSession
from .sections import Section

TRAINING = re.compile(
    r"\b(?:course|bootcamp|workshop|training|trained in|certificat(?:ion|e)?s?|"
    r"cours|formation|atelier|tutoriel|tutorial)\b", re.I
)
ACADEMIC = re.compile(r"\b(?:academic|university|universitaires?|académiques?|coursework|school project)\b", re.I)
USAGE = re.compile(
    r"\b(?:built|created|developed|implemented|managed|maintained|deployed|automated|"
    r"model(?:l)?ed|designed|analyzed|analysed|using|used|migrated|integrated|"
    r"cré(?:er|é|ation)|développ(?:er|é|ement)|conception|conçu|réalis(?:er|é|ation)|"
    r"automatis(?:er|é|ation)|modélisation|utilis(?:er|é|ant|ation)|mis en place|"
    r"déploiement|implémentation|déployé|intégration)\b", re.I
)
# Do not treat plans, denials or someone else's requirements as observed usage.
UNCERTAIN = re.compile(
    r"\b(?:no|not|never|without|lack|want|plan|would|seeking|required|"
    r"(?<!machine )(?<!deep )learning|"
    r"sans|aucun[e]?|jamais|pas|souhaite|apprendre|requis[e]?|recherche)\b", re.I
)


WORK = re.compile(
    r"\b(?:clients?|customers?|employer|production|freelance|commercial|professional|"
    r"entreprise|employeur|professionnel(?:le)?s?|stagiaire|internship)\b", re.I
)


def classify(section: Section, clause: str) -> list[EvidenceType]:
    """Collect supported interpretations. An empty list is a mention only."""
    if UNCERTAIN.search(clause):
        return []
    options: list[EvidenceType] = []
    if section.kind in ("training", "certifications") or TRAINING.search(clause):
        options.append("training_only")
    academic = section.kind == "projects" and bool(ACADEMIC.search(section.heading))
    if academic or ACADEMIC.search(clause):
        options.append("academic_project")
    action = bool(USAGE.search(clause))
    work = bool(WORK.search(clause))
    if action and (section.kind == "experience" or work):
        options.append("professional_project")
    return options


def cue_sequence(clause: str, names: list[str]) -> list[str]:
    """Only pass fixed labels and anonymous skill references across the model boundary."""
    signals = {
        "training": TRAINING, "academic": ACADEMIC, "action": USAGE, "work": WORK,
        "for": re.compile(r"\b(?:for|pour)\b", re.I),
        "and": re.compile(r"\b(?:and|et|puis|then)\b", re.I),
        "project": re.compile(r"\b(?:projects?|projets?)\b", re.I),
    }
    hits = [(m.start(), tag) for tag, pattern in signals.items() for m in pattern.finditer(clause)]
    for i, name in enumerate(names):
        pattern = r"(?<![\w+#])" + re.escape(name).replace(r"\ ", r"[\s·]*") + r"(?![\w+#])"
        matches = list(re.finditer(pattern, clause, re.I))
        if not matches:
            return []  # A normalized alias cannot be tied to a token with certainty.
        hits.extend((m.start(), f"s{i}") for m in matches)
    return [tag for _, tag in sorted(hits)]


def explicit_duration(name: str, clause: str) -> int | None:
    """Only attach an explicit skill duration, never the entire job's date range."""
    if not re.search(r"\b(?:months?|mois)\b", clause, re.I):
        return None
    match = re.search(rf"(?<!\w){re.escape(name)}\s*\((\d{{1,3}})\s+(?:months?|mois)\)", clause, re.I)
    return int(match[1]) if match else None


def evidence_for_line(section: Section, number: int, quote: str, clause: str,
                      names: list[str], review: ReviewSession | None = None) -> list[SkillEvidence]:
    """Use a document-local line ID. Confidence and duration stay unknown without evidence."""
    if not names:
        return []
    source_id = f"p{section.page}-l{number}"
    options = classify(section, clause)
    labels = [options[0] if len(options) == 1 else "mentioned_only"] * len(names)
    if len(options) > 1 and review is not None:
        kind = "academic_projects" if ACADEMIC.search(section.heading) else section.kind
        labels = review.resolve(kind, cue_sequence(clause, names), len(names), options, source_id)
    return [
        SkillEvidence(skill=name, evidence_type=label, page=section.page,
                      chunk_id=source_id, quotation=quote,
                      duration_months=explicit_duration(name, clause))
        for name, label in zip(names, labels, strict=True)
    ]
