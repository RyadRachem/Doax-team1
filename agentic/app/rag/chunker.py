"""Build bounded, page-local passages, keeping source references for citations."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re

from app.extraction.cleaner import clean
from app.extraction.profile import PHONE, PRIVATE
from app.extraction.sections import split_sections

SECTIONS = {"experience", "projects", "education", "skills", "training", "certifications", "languages"}
SENSITIVE = re.compile(
    r"www\.|linkedin|github\.com|(?:\d[ \-().]*){9}|"
    r"\b(?:nationalité|né(?:e)?|née?|date of birth|passport|civil status|situation familiale|"
    r"driving licence|handicap|religion|identité|contact|résidence)\b", re.I
)
from app.config import PIPELINE

MAX_CHARS = PIPELINE.chunk_size


@dataclass(frozen=True)
class Chunk:
    digest: str
    page: int
    section: str
    start: int
    end: int
    part: int
    text: str = field(repr=False)

    def key(self, application: str = "", document: str = "") -> str:
        fields = [self.digest, self.page, self.section, self.start, self.end, self.part,
                  self.text, application, document]
        return sha256(json.dumps(fields).encode()).hexdigest()


def fragments(line: str):
    while len(line) > MAX_CHARS:
        cut = line.rfind(" ", 0, MAX_CHARS + 1)
        if cut < 1:
            cut = MAX_CHARS
        yield line[:cut]
        line = line[cut:].lstrip()
    if line:
        yield line


def chunks(digest: str, pages: list[str]):
    for section in split_sections(pages):
        if section.kind not in SECTIONS:
            continue
        text = ""
        start = end = part = 0
        for line, (number, raw) in zip(section.text.splitlines(), section.sources, strict=True):
            original = clean(raw)
            if PRIVATE.search(original) or PHONE.search(original) or SENSITIVE.search(original):
                if text:
                    yield Chunk(digest, section.page, section.kind, start, end, part, text)
                    text = ""
                continue
            for index, fragment in enumerate(fragments(line)):
                if text and len(text) + 1 + len(fragment) > MAX_CHARS:
                    yield Chunk(digest, section.page, section.kind, start, end, part, text)
                    text = ""
                if not text:
                    start, part = number, index
                end = number
                text = (text + "\n" + fragment).strip()
        if text:
            yield Chunk(digest, section.page, section.kind, start, end, part, text)
