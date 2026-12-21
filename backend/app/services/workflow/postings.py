from app.models import JobPosting, SearchStrategy
from app.services.missing import MissingItem


def _blank(v: str | None) -> bool:
    return v is None or not v.strip()


POSTING_REQUIRED = [
    ("title", "Intitulé de l'offre"),
    ("responsibilities", "Missions et responsabilités"),
    ("work_location", "Lieu de travail"),
    ("qualifications", "Qualifications requises"),
    ("employment_terms", "Conditions d'emploi (contrat, rémunération, horaires)"),
]


def posting_missing_items(p: JobPosting) -> list[MissingItem]:
    return [
        MissingItem(field, "required", label)
        for field, label in POSTING_REQUIRED
        if _blank(getattr(p, field))
    ]


def strategy_missing_items(s: SearchStrategy) -> list[MissingItem]:
    channels = s.channels or []
    if not channels:
        return [MissingItem("channels", "min_items", "Au moins un canal de recherche")]
    return [
        MissingItem(
            f"channels[{i}].justification",
            "required",
            f"Justification du canal « {c.get('name') or i + 1} »",
        )
        for i, c in enumerate(channels)
        if _blank(c.get("justification"))
    ]


def posting_snapshot(p: JobPosting) -> dict:
    return {
        "title": p.title,
        "responsibilities": p.responsibilities,
        "work_location": p.work_location,
        "qualifications": p.qualifications,
        "employment_terms": p.employment_terms,
        "required_documents": list(p.required_documents or []),
    }
