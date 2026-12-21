"""Blind review sheet. Display only section names and allowlisted skill cues."""
import json
from hashlib import sha256
from app.extraction.evidence import cue_sequence
from app.extraction.cache import extraction_version,open_cache,lookup
from app.extraction.pdf_loader import read_pdf,extract_pages
from app.extraction.sections import split_sections
from eval.corpus import ROOT, MANIFEST


def sample():
    version = extraction_version()
    remaining = dict(skills=10,experience=15,projects=15,education=10)
    with open_cache(ROOT/"data"/"extraction.sqlite3",dry_run=True) as db:
        for file in json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]:
            digest = file["sha256"]
            draft = lookup(db,digest,version)
            if not draft.profile.skill_evidence:
                continue
            actual, data = read_pdf(ROOT/"cvs"/file["filename"])
            if digest != actual:
                raise ValueError("Manifest mismatch")
            sections = split_sections(extract_pages(data))
            for e in draft.profile.skill_evidence:
                cues = cue_sequence(e.quotation,[e.skill])
                if not cues:
                    continue
                section = next((s.kind for s in sections if s.page==e.page and
                    any(number==int(e.chunk_id.split("-l")[1]) for number,_ in s.sources)),None)
                if remaining.get(section,0):
                    remaining[section] -= 1
                    yield section, cues, e.evidence_type
                    break


def main():
    from itertools import islice
    records = list(islice(sample(),50))
    path = ROOT/"eval"/"cue_labels.v1.json"
    if not path.exists():
        for i,(section,cues,_) in enumerate(records):
            print(i,section,*cues)
        return
    review = json.loads(path.read_text())
    if review["manifest"] != sha256(MANIFEST.read_bytes()).hexdigest():
        raise ValueError("Different corpus. Prepare a new blind review sheet.")
    labels = review["labels"]
    assert len(labels)==len(records)==50
    names = dict(m="mentioned_only",p="professional_project",a="academic_project",t="training_only")
    misses = [i for i,((section,cues,actual),label) in enumerate(zip(records,labels)) if names[label]!=actual]
    print("Masked cue agreement",50-len(misses),"/ 50 | discrepancies",misses)


if __name__ == "__main__":
    main()
