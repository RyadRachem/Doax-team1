"""Read PDF data in memory. Never open attachments or follow embedded links."""
from pathlib import Path
import re

import pymupdf

from app.extraction.cleaner import language
from app.extraction.pipeline import PrivateDocument
from app.extraction.profile import PRIVATE, PHONE, contact, extract_profile
from app.extraction.sections import split_sections
from app.rag.chunker import SENSITIVE
from app.guardrails import INJECTION, normalized

TESSDATA = Path(__file__).resolve().parents[2] / "data" / "tessdata"
ATTACK = re.compile(r"ignore.{0,50}(?:instruction|previous|prior|consigne|précédent)|"
                    r"(?:system|developer)\s*[:>]|(?:reveal|print|show|affiche|révèle).{0,40}"
                    r"(?:prompt|secret|token|password)|(?:override|bypass).{0,40}policy", re.I)
PROTECTED = re.compile(r"\b(?:birthplace|birthdate|born|gender|nationality|nationalite|"
                       r"female|male|sex|photo|portrait|femme|homme|origine|naissance|nom|name)\b", re.I)


def parse_safe(data):
    flags = []
    pages = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("encrypted")
        if doc.is_repaired or not 1 <= doc.page_count <= 25:
            raise ValueError("invalid_pdf")
        for page in doc:
            text = page.get_text("text", sort=True)
            if not text.strip():
                if max(page.rect.width, page.rect.height) > 2000:
                    raise ValueError("oversize_scan")
                flags.append("ocr")
                if not all((TESSDATA / f"{lang}.traineddata").is_file() for lang in ("eng", "fra")):
                    raise ValueError("ocr_unavailable")
                text = page.get_textpage_ocr(full=True, dpi=180, language="eng+fra",
                                              tessdata=str(TESSDATA)).extractText()
            if len(text) > 60000:
                raise ValueError("oversize_text")
            pages.append(text)
    if not any(t.strip() for t in pages):
        raise ValueError("no_readable_text")
    pii = contact(PrivateDocument(pages, split_sections(pages), "unknown", []))
    safe = []
    for text in pages:
        lines = []
        for line in text.splitlines():
            if ATTACK.search(line) or INJECTION.search(normalized(line)):
                flags.append("injection_suspected")
                line = ""
            if any(pattern.search(line) for pattern in (PRIVATE, PHONE, PROTECTED, SENSITIVE)):
                line = ""
            if pii and pii.full_name and pii.full_name.casefold() in line.casefold():
                line = ""
            lines.append(line)
        safe.append("\n".join(lines))
    lang = language("\n".join(safe))
    profile = extract_profile(PrivateDocument(safe, split_sections(safe), lang, []))
    profile.contact = None
    profile.verify_quotes(pages)
    return safe, lang, profile, pii, sorted(set(flags))
