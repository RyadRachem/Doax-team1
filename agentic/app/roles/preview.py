"""Project the assistant's single-location draft into the backend request format."""
from datetime import date
import re

from pydantic import BaseModel

from .comparison import CATEGORIES, Draft, normalize


class Proposal(Draft):
    reason: str | None = None
    start_date: str | None = None
    justification: str | None = None
    languages: list[str] = []
    tools: list[str] = []
    additional_info: str | None = None


def _clean(value, limit):
    text = (value or "").strip()
    return text[:limit] if text else None


def _optional_fields(proposal: Proposal) -> dict:
    """Optional backend fields: sent when the manager gave them, never required."""
    out = {}
    for key, value, limit in (("reason_details", proposal.justification, 5000),
                              ("department", proposal.department, 200),
                              ("experience", proposal.experience, 2000),
                              ("additional_info", proposal.additional_info, 5000)):
        text = _clean(value, limit)
        if text:
            out[key] = text
    for key, items in (("languages", proposal.languages), ("tools", proposal.tools)):
        seen, values = set(), []
        for item in items or []:
            text = _clean(item, 60)
            if text and normalize(text) not in seen:
                seen.add(normalize(text))
                values.append(text)
        if values:
            out[key] = values[:50]
    return out


def draft_payload(draft) -> dict:
    """What can be saved as a backend draft now: only valid fields, nothing required (no e-mail, no submit)."""
    proposal = Proposal.model_validate(draft)
    out = _optional_fields(proposal)
    title = _clean(proposal.job_title, 200)
    if title:
        out["title"] = title
    reason = _clean(proposal.reason, 100)
    if reason:
        out["reason"] = reason
    duties = "\n".join(line.strip() for line in proposal.responsibilities if line.strip())
    if duties:
        out["responsibilities"] = duties[:10000]
    start = (proposal.start_date or "").strip()
    try:
        if start and date.fromisoformat(start).isoformat() == start:
            out["start_date"] = start
    except ValueError:
        pass
    location = _clean(proposal.location, 200)
    count = proposal.headcount if proposal.headcount and 1 <= proposal.headcount <= 10000 else None
    if location or count:
        out["positions"] = [{"location": location, "count": count}]
    skills, seen = [], set()
    for item in proposal.skills:
        name = _clean(item.name, 120)
        if name and item.category and normalize(name) not in seen:
            seen.add(normalize(name))
            skills.append({"name": name, "category": CATEGORIES[item.category]})
    out["skills"] = skills[:100]
    return out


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
        **_optional_fields(proposal),
    })
