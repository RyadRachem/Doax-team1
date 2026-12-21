"""Conservative local extraction for private review. No inference of hiring fitness."""
import re
from collections.abc import Iterator

from app.schemas.candidate import CandidateProfile, Contact, Education, Experience, Project
from .dates import RANGE, TRAILING_DATE, interval
from .evidence import evidence_for_line
from .pipeline import PrivateDocument
from .review import ReviewSession
from .sections import Section

EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.I)
PHONE = re.compile(r"(?<!\d)(?:\+213|0)[567](?:[ .-]?\d){8}(?!\d)")
# Reject whole lines with personal details instead of copying them into profile text.
PRIVATE = re.compile(
    r"@|https?://|\b(?:birth|born|dob|age|âge|né[e]? le|naissance|nationalit[éy]|"
    r"gender|sexe?|genre|photo|marital|célibataire|marié[e]?|permis de conduire|"
    r"homme|femme|male|female|citizenship|adresse|address|phone|téléphone|tel|tél)\b|"
    r"\b\d{1,3}\s*(?:ans|years old)\b|\+\d(?:[ .()-]*\d){7,}", re.I
)
BULLETS = "•●▪◦"
DEGREE = re.compile(
    r"\b(?:bachelors?|masters?|licence|license|mba|bsc|msc|baccalauréat|bac|doctorat|phd|"
    r"dipl[oôˆ]+me|cycle d['’]ingénieur|engineer['’]s degree|engineering degree|"
    r"state engineer|ing[ée]nieur d['’][ée]tat|computer science engineering|"
    r"computer science student|year student|élève ingénieur)\b", re.I
)
SCHOOL = re.compile(r"\b(?:universit[éy]|[ée]cole|institut[e]?|lycée|college|school|esi|usthb)\b", re.I)
INTERN = re.compile(r"\b(?:intern(ship)?|stagiaire|stage)\b", re.I)
ROLE = re.compile(r"\b(?:developer|d(?:[ée]| e)veloppeu[rs]e?|designer|analyste?|engineer|ingénieur|consultant|manager)\b", re.I)
LANGUAGES = re.compile(
    r"\b(arabe|arabic|fran[cç]ais|french|anglais|english|espagnol|spanish|allemand|german|"
    r"italien|italian|chinois|chinese|tamazight|kabyle|turc|turkish|portugais|portuguese)\b", re.I
)
# This vocabulary identifies mentions only. Evidence classification is a separate step.
TOOLS = (
    "Power BI", "Python", "SQL", "MySQL", "PostgreSQL", "MongoDB", "SQLite", "Oracle",
    "Excel", "PowerPoint", "Tableau", "Word", "SAP", "Pandas", "NumPy", "Matplotlib",
    "JavaScript", "TypeScript", "Java", "C++", "C#", "PHP", "Django", "FastAPI", "Flask",
    "HTML", "CSS", "React", "React Native", "Angular", "Vue.js", "Node.js", "Express.js",
    "Next.js", "Docker", "Git", "GitHub", "Linux", "Figma", "Postman", "Flutter", "AWS",
    "Kotlin", "Spring Boot", "Kubernetes", "TensorFlow", "PyTorch", "Scikit-learn",
    "NestJS", "Tailwind CSS", "Jira", "Wireshark", "Firebase", "Redis", "Virtual DOM",
)
TOOL_PATTERNS = {
    tool: re.compile(r"(?<![\w+#])" + re.escape(tool).replace(r"\ ", r"[\s·]*") + r"(?![\w+#])", re.I)
    for tool in TOOLS
}
# Both words also occur in ordinary French/English prose.
TOOL_PATTERNS["Tableau"] = re.compile(
    r"\b(?:Tableau|TABLEAU)\b(?!\s+(?i:de|des|du|mensuel|croisé|comparatif|récapitulatif)\b)"
)
TOOL_PATTERNS["Word"] = re.compile(r"\b(?:Word|WORD)\b(?!\s+(?i:embedding|embeddings|processing|organization)\b)")
TOOL_PATTERNS["React"] = re.compile(r"\bReact(?!\s+Native\b)\b", re.I)
for framework in ("NestJS", "Express.js", "Node.js", "Next.js"):
    root = framework[:-2].rstrip(".")
    TOOL_PATTERNS[framework] = re.compile(rf"\b{root}[. ]?js\b", re.I)


def technologies(text: str) -> list[str]:
    return [name for name, pattern in TOOL_PATTERNS.items() if pattern.search(text)]


def contact(doc: PrivateDocument) -> Contact | None:
    first = doc.raw_pages[0] if doc.raw_pages else ""
    email, phone = EMAIL.search(first), PHONE.search(first)
    header = next((s.text.splitlines() for s in doc.sections
                   if s.page == 1 and s.kind == "unclassified"), [])
    name = city = None
    if len(header) >= 2:
        # In this collection the title block is "Name" then "Role | City, Algeria"
        # or "Name" then "City · Algérie". Do not guess names from file names.
        location = re.fullmatch(r"(?:.*\|\s*)?([^|·]+?)\s*[,·]\s*(?:Algérie|Algeria)", header[1], re.I)
        if location and not PRIVATE.search(header[1]):
            city = location[1].split(",")[-1].strip() or None
    if header:
        label = re.match(r"^(?:full name|nom(?: complet)?|name)\s*:\s*", header[0], re.I)
        value = header[0][label.end():] if label else header[0]
        if (label or city or email or phone) and re.fullmatch(r"[^\W\d_][^\W\d_’'\-]*(?: [^\W\d_][^\W\d_’'\-]*){1,5}", value):
            if not (PRIVATE.search(value) or ROLE.search(value) or
                    re.search(r"\b(?:resume|curriculum|vitae|cv|student|étudiant[e]?)\b", value, re.I)):
                name = value
    if name or city or phone or email:
        return Contact(full_name=name, city=city, email=email[0] if email else None,
                       phone=phone[0] if phone else None)
    return None


def education(lines: list[str]) -> Iterator[Education]:
    for i, line in enumerate(lines):
        if not DEGREE.search(line) or line.startswith(tuple(BULLETS)):
            continue
        dates = RANGE.search(line)
        # Keep dates attached to programs in progress; a range is not proof of graduation.
        title = line
        if dates and dates["end"].isdigit():
            title = line[:dates.start()].strip()
        school = next((lines[j] for j in (i+1, i-1)
                       if 0 <= j < len(lines) and SCHOOL.search(lines[j])
                       and not DEGREE.search(lines[j])), None)
        year = re.search(r"(?:graduated|diplômé[e]? en|obtenu en)\s+((?:19|20)\d\d)", line, re.I)
        if title:
            yield Education(qualification=title, institution=school,
                            graduation_year=int(year[1]) if year else None)


def experiences(lines: list[str]) -> Iterator[Experience]:
    for i, line in enumerate(lines):
        if line.startswith(tuple(BULLETS)):
            continue
        dates = RANGE.search(line)
        title = line[:dates.start()].strip() if dates else line
        if not title or (not dates and not (INTERN.search(title) or ROLE.search(title))):
            continue
        if not dates and (i != 0 or len(title) > 90):
            continue
        start, end = interval(dates) if dates else (None, None)
        kind = "unknown"
        if INTERN.search(title):
            kind = "internship"
        elif "freelance" in title.lower():
            kind = "freelance"
        org = None
        j = i + 1
        if j < len(lines) and lines[j].lower().strip("()") == "freelance":
            kind = "freelance"
            j += 1
        elif dates and j + 1 < len(lines) and lines[j+1].startswith(tuple(BULLETS)):
            following = lines[j]
            if ROLE.search(following) and not RANGE.search(following):
                if " — " in title:
                    role, company = title.split(" — ", 1)
                    if INTERN.search(role) or ROLE.search(role):
                        title, org = role, company
                    else:
                        title, org = following, role
                j += 1
            elif len(following) <= 75 and not (
                following.startswith(tuple(BULLETS)) or RANGE.search(following) or INTERN.search(following)
            ):
                org = following.split(" — ")[0].strip() or None
                j += 1
        tasks = []
        while j < len(lines) and lines[j].startswith(tuple(BULLETS)):
            task = lines[j].lstrip(BULLETS + " ")
            if task:
                tasks.append(task)
            j += 1
        yield Experience(kind=kind, title=title, start=start, end=end, organization=org,
                         responsibilities=tasks, technologies=technologies(" ".join([title, *tasks])))


def projects(lines: list[str], heading: str) -> Iterator[Project]:
    kind = "unknown"
    if re.search(r"academic|universitaire|académique", heading, re.I):
        kind = "academic"
    elif re.search(r"personal|personnel", heading, re.I):
        kind = "personal"
    for i, line in enumerate(lines):
        if line.startswith(tuple(BULLETS)):
            continue
        date = RANGE.search(line) or TRAILING_DATE.search(line)
        if not date and i > 0 and "|" not in line:
            continue
        title = (line[:date.start()] if date else line).split("|")[0].strip()
        if not title or len(title) > 120:
            continue
        yield Project(name=title, kind=kind, technologies=technologies(line))


def skills(line: str) -> Iterator[str]:
    """Extract short list items, skipping dates and spilled adjacent CV columns."""
    if re.search(r"\b(?:19|20)\d{2}\b|\b(?:Algeria|Algérie)\b", line, re.I) or SCHOOL.search(line):
        return
    line = re.sub(r"\bPower\s*·\s*BI\b", "Power BI", line, flags=re.I)
    for part in re.split(r"[,;·|•]", line):
        skill = part.split(":")[-1].strip(" -.")
        skill = re.sub(r"\s*\(\d{1,3}\s+(?:months?|mois)\)$", "", skill, flags=re.I)
        if skill.casefold() in {"langages", "tools", "languages", "outils", "techniques"}:
            continue
        if skill.lower().startswith("tableau ") and "Tableau" not in technologies(skill):
            continue
        if LANGUAGES.match(skill) or (part.endswith(".") and len(skill.split()) > 3):
            continue
        if skill == "C" or (1 < len(skill) <= 55 and len(skill.split()) <= 6 and skill[0].isalpha()):
            yield skill


def collect_skills(profile: CandidateProfile, section: Section, review: ReviewSession | None) -> list[str]:
    """Use the normalized text for matching and the PDF text for exact quotations."""
    lines = []
    for i, line in enumerate(section.text.splitlines()):
        if PRIVATE.search(line) or PHONE.search(line):
            continue
        lines.append(line)
        # Separate different assertions while retaining the full line as context.
        for clause in re.split(r";|(?<=\.)\s+(?=[A-ZÉ])", line):
            tools = technologies(clause)
            listed = list(skills(clause)) if section.kind == "skills" else []
            profile.technologies.extend(tools)
            profile.skills.extend(listed)
            names = {name.casefold(): name for name in [*listed, *tools]}
            if not names:
                continue
            if i >= len(section.sources):
                profile.quality_flags.append("unverified_evidence")
                continue
            number, quote = section.sources[i]
            profile.skill_evidence.extend(
                evidence_for_line(section, number, quote, clause, list(names.values()), review)
            )
    return lines


def extract_profile(doc: PrivateDocument, *, review: ReviewSession | None = None) -> CandidateProfile:
    # Section heuristics cannot guarantee completeness. Keep every draft under review.
    profile = CandidateProfile(contact=contact(doc), quality_flags=["partial_extraction"])
    if doc.language == "unknown":
        profile.quality_flags.append("unknown_language")
    if doc.blank_pages:
        profile.quality_flags.append("needs_ocr")
    for section in doc.sections:
        if section.kind == "unclassified":
            continue
        lines = collect_skills(profile, section, review)
        text = "\n".join(lines)
        if section.kind == "education":
            profile.education.extend(education(lines))
        elif section.kind == "experience":
            profile.experiences.extend(experiences(lines))
            if any(None in interval(m) for line in lines if (m := RANGE.search(line))):
                profile.quality_flags.append("ambiguous_dates")
        elif section.kind == "projects":
            profile.projects.extend(projects(lines, section.heading))
        elif section.kind == "languages":
            profile.languages.extend(LANGUAGES.findall(text))
        elif section.kind == "certifications":
            profile.certifications.extend(line for line in lines if len(line) <= 95
                                          and not line.startswith(tuple(BULLETS)))
    for field in ("skills", "technologies", "certifications", "languages", "quality_flags"):
        setattr(profile, field, list(dict.fromkeys(getattr(profile, field))))
    profile.verify_quotes(doc.raw_pages)
    return CandidateProfile.model_validate(profile.model_dump())
