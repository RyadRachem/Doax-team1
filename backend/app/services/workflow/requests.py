from app.models import RecruitmentRequest
from app.services.missing import MissingItem


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


def request_missing_items(req: RecruitmentRequest) -> list[MissingItem]:
    """What a request still lacks before it can be submitted."""
    missing: list[MissingItem] = []
    if _blank(req.title):
        missing.append(MissingItem("title", "required", "Intitulé du poste"))
    if _blank(req.reason):
        missing.append(MissingItem("reason", "required", "Motif du recrutement"))
    if req.start_date is None:
        missing.append(MissingItem("start_date", "required", "Date de début souhaitée"))
    if _blank(req.responsibilities):
        missing.append(MissingItem("responsibilities", "required", "Missions et responsabilités"))
    complete = 0
    for i, p in enumerate(req.positions):
        if _blank(p.location):
            missing.append(
                MissingItem(f"positions[{i}].location", "required", f"Lieu du poste {i + 1}")
            )
        if p.count is None:
            missing.append(
                MissingItem(f"positions[{i}].count", "required", f"Effectif du poste {i + 1}")
            )
        if not _blank(p.location) and p.count is not None:
            complete += 1
    if complete == 0 and not req.positions:
        missing.append(
            MissingItem("positions", "min_items", "Au moins un poste avec lieu et effectif")
        )
    if not any(s.category == "must" for s in req.skills):
        missing.append(MissingItem("skills", "min_must", "Au moins une compétence obligatoire"))
    return missing


def request_snapshot(req: RecruitmentRequest) -> dict:
    return {
        "title": req.title,
        "reason": req.reason,
        "reason_details": req.reason_details,
        "start_date": req.start_date.isoformat() if req.start_date else None,
        "responsibilities": req.responsibilities,
        "department": req.department,
        "experience": req.experience,
        "additional_info": req.additional_info,
        "languages": list(req.languages or []),
        "tools": list(req.tools or []),
        "positions": [{"location": p.location, "count": p.count} for p in req.positions],
        "skills": [
            {"name": s.name, "category": s.category, "level": s.level, "years": s.years}
            for s in req.skills
        ],
    }
