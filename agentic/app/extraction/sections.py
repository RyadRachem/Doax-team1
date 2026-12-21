import re
from dataclasses import dataclass, field

from .cleaner import clean

HEADINGS = {
    "profile": r"profil[e]?|summary|about me|résumé",
    "experience": r"(professional |work )?experiences?|expériences?( professionnelles?)?|stages?|internships?",
    "education": r"education|éducation|formations?( académiques?)?",
    "projects": r"(academic |personal )?projects?|projets?( universitaires?| académiques?| personnels?| réalisés?)?",
    "skills": r"((technical|hard|soft) )?skills|comp[eé]tences?( techniques| personnelles)?|qualités personnelles",
    "languages": r"langues|languages",
    "certifications": r"certifications?( & programs)?|certificates?|certificats?",
    "training": r"training|courses?|online courses|cours en ligne|formations? complémentaires?",
    "unclassified": r"centres d['’]intérêt|interests|hobbies|références|references|contact|personal information|informations personnelles",
}


@dataclass(frozen=True)
class Section:
    page: int
    kind: str
    text: str = field(repr=False)
    heading: str = ""
    # One original PDF text line per cleaned line, including inline headings.
    sources: tuple[tuple[int, str], ...] = field(default=(), repr=False)


def split_sections(pages: list[str]) -> list[Section]:
    sections = []
    for page, text in enumerate(pages, start=1):
        kind = "unclassified"
        heading = ""
        lines = []
        sources = []
        for number, raw in enumerate(text.splitlines(), start=1):
            line = clean(raw)
            if not line:
                continue
            title, _, inline = line.partition(":")
            match = next((key for key, pattern in HEADINGS.items()
                          if re.fullmatch(pattern, title.strip().rstrip("."), re.I)), None)
            if match is None:
                lines.append(line)
                sources.append((number, raw.strip()))
                continue
            if lines:
                sections.append(Section(page, kind, "\n".join(lines), heading, tuple(sources)))
            kind = match
            heading = title.strip()
            lines = [inline.strip()] if inline.strip() else []
            sources = [(number, raw.strip())] if lines else []
        if lines:
            sections.append(Section(page, kind, "\n".join(lines), heading, tuple(sources)))
    return sections
