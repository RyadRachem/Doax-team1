"""Local English/French search criteria. No credentials or authorization in the query."""
from dataclasses import dataclass
import re
from typing import Literal

from app.extraction.profile import TOOL_PATTERNS


Category = Literal["must_have", "nice_to_have", "excluded"]


@dataclass(frozen=True)
class Requirement:
    name: str
    category: Category | None = None
    minimum_months: int | None = None


@dataclass(frozen=True)
class SearchCriteria:
    query: str
    skills: tuple[Requirement, ...]
    overall_minimum_months: int | None = None


class ClarificationNeeded(ValueError):
    """Ask the recruiter to clarify before running either search."""


# Longer negative expressions must be consumed before their positive suffixes.
_PRIORITY = re.compile(
    r"\b(?:"
    r"(?P<ignore>(?:not|isn['’]t) (?:required|mandatory|needed)|no need for|non (?:requis[e]?s?|obligatoires?)|"
    r"pas (?:besoin de|obligatoires?|requis[e]?s?))|"
    r"(?P<excluded>exclude[ds]?|excluding|without|must not (?:have|use)|sans|exclure|exclu[e]?s?)|"
    r"(?P<nice_to_have>nice[- ]to[- ]have|prefer(?:red|ably)?|optional|(?:is )?a plus|bonus|"
    r"de préférence|idéalement|souhait[ée]e?s?|optionnel(?:le)?s?|un plus|un atout)|"
    r"(?P<must_have>must(?:[- ]have| use| know)?|require[ds]?|mandatory|essential|"
    r"obligatoires?|indispensables?|requis[e]?s?|exig[ée]e?s?|doit (?:avoir|maîtriser))"
    r")\b", re.I,
)
_DURATION = re.compile(
    r"(?<![\w.])(?P<n>\d{1,3})\s*\+?\s*(?P<unit>years?|yrs?|ans?|années?|months?|mois)\b", re.I
)
_UNSUPPORTED = re.compile(
    r"\b(?:at most|less than|more than|under|up to|maximum|max|moins de|plus de|au plus|"
    r"between|entre)\s+\d|\d\s*(?:[-–.,]|to|à)\s*\d|\d+\s*ans?\s+d['’]âge|\byears? old\b", re.I,
)
# A duration belongs to one skill only with a direct grammatical link.
_LINK = re.compile(
    r"\s*(?:of\s+|d['’])?(?:(?:professional\s+)?exp[ée]rience\s+)?"
    r"(?:in|with|using|en|avec|sur|de)?\s*", re.I,
)
_AFTER = re.compile(r"\s*(?:for|pendant|depuis|\()\s*(?:at least |au moins )?", re.I)


def _groups(text):
    """Keep skill lists together, including 'SQL and Python required'."""
    for sentence in re.split(r"[;!?\n]|\.(?=\s|$)|\b(?:but|mais)\b|"
                             r"(?=\b(?:without|sans|excluding|exclude|exclure|preferably|idéalement|"
                             r"must not|no need for|pas besoin de)\b)",
                             text, flags=re.I):
        current = ""
        separator = ""
        for piece in re.split(r"(,|\b(?:and|et)\b)", sentence, flags=re.I):
            piece = piece.strip()
            if not piece or piece.lower() in {"and", "et", ","}:
                separator = piece
                continue
            cue = _PRIORITY.search(piece)
            new_priority = cue and (separator == "," or cue.start() == 0 or
                                    _PRIORITY.search(current) or _DURATION.search(current))
            if current and (new_priority or _DURATION.search(piece) or
                            (separator == "," and _DURATION.search(current))):
                yield current
                current = ""
            current = f"{current} {piece}".strip()
        if current:
            yield current


def parse_criteria(question: str) -> SearchCriteria:
    if not isinstance(question, str) or not question.strip() or len(question) > 500:
        raise ClarificationNeeded("Provide a question of 1 to 500 characters.")
    if _UNSUPPORTED.search(question):
        raise ClarificationNeeded("Specify a single minimum in whole years or months.")

    requested = {}
    ignored = set()
    positive = []
    overall = None
    for group in _groups(question):
        names = sorted((m.start(), m.end(), name) for name, pattern in TOOL_PATTERNS.items()
                       for m in pattern.finditer(group))
        priorities = {m.lastgroup for m in _PRIORITY.finditer(group)}
        if re.search(r"\b(?:no|not|never|pas|aucune?|jamais)\b", _PRIORITY.sub("", group), re.I):
            raise ClarificationNeeded("Clarify whether this skill is optional or excluded.")
        if len(priorities) > 1 or (len(names) > 1 and re.search(r"\b(?:or|ou)\b", group, re.I)):
            raise ClarificationNeeded("Separate each group of skills by priority and clarify alternatives.")
        priority = next(iter(priorities), None)
        if priority and not names and not (priority == "must_have" and _DURATION.search(group)):
            raise ClarificationNeeded("Specify a recognized technology for each skill priority.")
        if priority == "ignore":
            ignored.update(name for _, _, name in names)
            continue
        if priority != "excluded":
            positive.append(_PRIORITY.sub(" ", group).strip(" :,-"))

        minimum = {}
        for m in _DURATION.finditer(group):
            months = int(m["n"]) * (1 if m["unit"].lower().startswith("mo") else 12)
            if not months or priority in ("excluded", "nice_to_have"):
                raise ClarificationNeeded("Clarify the minimum experience for each required skill.")
            linked = {name for start, end, name in names if
                      (start >= m.end() and _LINK.fullmatch(group[m.end():start])) or
                      (end <= m.start() and _AFTER.fullmatch(group[end:m.start()]))}
            if linked and len({name for _, _, name in names}) > 1:
                raise ClarificationNeeded("Specify a separate minimum for each skill.")
            if linked:
                name, = linked
                if name in minimum and minimum[name] != months:
                    raise ClarificationNeeded("Specify just one minimum for this skill.")
                minimum[name] = months
            else:
                if overall is not None and overall != months:
                    raise ClarificationNeeded("Specify just one overall experience minimum.")
                overall = months

        for _, _, name in names:
            previous = requested.get(name, Requirement(name))
            months = minimum.get(name)
            if ((name in requested and (previous.category == "excluded") != (priority == "excluded")) or
                    (previous.category and priority and previous.category != priority) or
                    (previous.minimum_months and months and previous.minimum_months != months)):
                raise ClarificationNeeded("The same skill has conflicting requirements.")
            category = priority or previous.category or ("must_have" if months else None)
            if (months or previous.minimum_months) and category != "must_have":
                raise ClarificationNeeded("Clarify this skill's priority and minimum experience.")
            requested[name] = Requirement(name, category, months or previous.minimum_months)
    if ignored.intersection(requested):
        raise ClarificationNeeded("The same skill has conflicting requirements.")
    query = " ".join(" ".join(positive).split()).strip(" :,-")
    if not query or len(requested) > 12:
        raise ClarificationNeeded("Give a positive search topic with at most 12 skills.")
    return SearchCriteria(query, tuple(requested.values()), overall)
