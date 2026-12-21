"""Project the assistant's single-location draft into the backend request format."""
from datetime import date
import re

from pydantic import BaseModel

from .comparison import CATEGORIES, Draft, normalize


class Proposal(Draft):
    reason: str | None = None
    start_date: str | None = None


class RequestPreview(BaseModel):
    issues: list[str]
    payload: dict | None


def preview_request(draft) -> RequestPreview:
    """Collect actionable gaps without posting a draft or triggering backend email."""
    proposal = Proposal.model_validate(draft)
    issues = []
    title = (proposal.job_title or "").strip()
    reason = (proposal.reason or "").strip()
    location = (proposal.location or "").strip()
    duties = "\n".join(line.strip() for line in proposal.responsibilities if line.strip())
    for field, text, limit in (("title", title, 200), ("reason", reason, 100),
                               ("responsibilities", duties, 10000), ("location", location, 200)):
        if not text or len(text) > limit:
            issues.append(field)
    if re.search(r"[,;/+]|\b(?:and|et|or|ou)\b", location, re.I):
        issues.append("position_allocation")
    if proposal.headcount is None or not 1 <= proposal.headcount <= 10000:
        issues.append("headcount")
    start = (proposal.start_date or "").strip()
    try:
        if date.fromisoformat(start).isoformat() != start:
            raise ValueError
    except ValueError:
        issues.append("start_date")

    skills = []
    seen = set()
    for item in proposal.skills:
        name = item.name.strip()
        key = normalize(name)
        if not name or len(name) > 120:
            issues.append("skill_name")
        if key in seen:
            issues.append("duplicate_skill")
        seen.add(key)
        if not item.category:
            issues.append("skill_category")
        else:
            skills.append({"name": name, "category": CATEGORIES[item.category]})
    if len(skills) > 100:
        issues.append("too_many_skills")
    if not any(skill["category"] == "must" for skill in skills):
        issues.append("must_have_skill")
    if issues:
        return RequestPreview(issues=list(dict.fromkeys(issues)), payload=None)
    return RequestPreview(issues=[], payload={
        "title": title, "reason": reason, "start_date": start, "responsibilities": duties,
        "positions": [{"location": location, "count": proposal.headcount}], "skills": skills,
    })
