"""Compare a proposed role with visible recruitment requests. No writes or LLM calls."""
from datetime import datetime
import re
from typing import Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, Field

from .backend import History, Position, RoleBackend, Skill


class DraftSkill(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str = Field(min_length=1)
    category: Literal["must_have", "nice_to_have", "learnable"] | None = None


class Draft(BaseModel):
    """Read the relevant fields of Ryad's RecruitmentDraft without importing his app."""
    model_config = ConfigDict(from_attributes=True)
    job_title: str | None = None
    responsibilities: list[str] = Field(default_factory=list)
    skills: list[DraftSkill] = Field(default_factory=list)
    location: str | None = None
    headcount: int | None = None
    experience: str | None = None
    department: str | None = None


class Match(BaseModel):
    request_id: str
    job_title: str | None
    created_at: datetime
    status: str
    stage: int
    version: int
    posting_title: str | None
    posting_status: str | None
    basis: Literal["request", "posting"]
    similarity: Literal["same_title", "related_title", "related_duties"]
    shared_skills: list[str]
    missing_skills: list[str]
    other_skills: list[str]
    priority_changes: list[str]
    existing_requirements: list[Skill]
    shared_responsibility_terms: list[str]
    existing_positions: list[Position]
    location_overlap: bool | None
    same_headcount: bool | None
    template_candidate: bool


class Comparison(BaseModel):
    proposal: Draft
    requests_checked: int
    unchecked_postings: int
    matches: list[Match]


CATEGORIES = {"must_have": "must", "nice_to_have": "nice", "learnable": "learnable"}
_STOP = set("a an and as at de des du en et for in la le les of on ou pour the to un une with".split())


def normalize(value):
    decomposed = unicodedata.normalize("NFKD", value or "")
    folded = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    return " ".join(folded.split())


def _terms(text):
    value = re.sub(r"\b(back|front)[ -]end\b", r"\1end", normalize(text))
    return set(re.findall(r"\w+(?:\.\w+)*(?:\+\+|#)?", value)) - _STOP


def _overlap(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def _basis(draft, title, duties, common, location):
    left, right = _terms(draft.job_title), _terms(title)
    # A common tech stack is not sufficient for roles on opposite sides of a product.
    areas = {"backend", "frontend"}
    if left & areas and right & areas and not left & right & areas:
        return None
    proposed = _terms(" ".join(draft.responsibilities))
    existing = _terms(duties)
    shared = sorted(proposed & existing)
    title_score = _overlap(left, right)
    duty_score = _overlap(proposed, existing)
    if left and left == right:
        label, priority = "same_title", 3
    elif title_score >= 0.5 and (common or len(shared) >= 2):
        label, priority = "related_title", 2
    elif len(shared) >= 3 and duty_score >= 0.5:
        label, priority = "related_duties", 1
    else:
        return None
    rank = (priority, len(common), duty_score, title_score, location is True)
    return rank, label, shared


def compare_history(draft: Draft, history: History) -> Comparison:
    wanted = {normalize(s.name): s for s in draft.skills}
    results = []
    for row in history.requests:
        skills = {normalize(s.name): s for s in row.skills}
        common = sorted(wanted.keys() & skills.keys())
        locations = {normalize(p.location) for p in row.positions if p.location}
        location = normalize(draft.location) in locations if draft.location and locations else None
        counts = [p.count for p in row.positions]
        headcount = sum(counts) == draft.headcount if draft.headcount and counts and all(counts) else None
        posting = history.postings.get(row.id)
        sources = [("request", row.title, row.responsibilities)]
        if posting:
            sources.append(("posting", posting.title, posting.responsibilities))
        comparisons = []
        for source, title, duties in sources:
            basis = _basis(draft, title, duties, common, location)
            if basis:
                comparisons.append((*basis, source))
        if not comparisons:
            continue
        rank, label, shared, source = max(comparisons, key=lambda item: item[0])
        changes = [
            f"{wanted[k].name}: {skills[k].category} -> {CATEGORIES[wanted[k].category]}"
            for k in common if wanted[k].category and CATEGORIES[wanted[k].category] != skills[k].category
        ]
        match = Match(
            request_id=row.id, job_title=row.title, status=row.status, stage=row.stage,
            version=row.version, created_at=row.created_at, basis=source, similarity=label,
            posting_title=posting.title if posting else None,
            posting_status=posting.status if posting else None,
            shared_skills=[wanted[k].name for k in common],
            missing_skills=[s.name for k, s in wanted.items() if k not in skills],
            other_skills=[s.name for k, s in skills.items() if k not in wanted],
            priority_changes=changes, existing_requirements=row.skills,
            shared_responsibility_terms=shared, existing_positions=row.positions,
            location_overlap=location, same_headcount=headcount,
            template_candidate=(row.status in ("approved", "closed") and bool(common or len(shared) >= 3)
                                and (source == "request" or posting.status == "approved")),
        )
        results.append((rank, match))
    results.sort(key=lambda item: item[0], reverse=True)
    return Comparison(proposal=draft, requests_checked=len(history.requests),
                      unchecked_postings=history.unchecked_postings,
                      matches=[match for _, match in results])


def compare_roles(draft, user, backend: RoleBackend, *, current_id: str | None = None) -> Comparison:
    """Call before confirmation with the conversation owner's ID and the caller's token."""
    proposal = Draft.model_validate(draft)
    history = backend.history(token=user.token, manager_id=user.user_id, current_id=current_id)
    return compare_history(proposal, history)
