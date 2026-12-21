"""Local-only retrieval evaluation. Never emit filenames, quotations or real identifiers."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean
from time import perf_counter

from app.extraction.pdf_loader import read_pdf, extract_pages
from app.rag.embeddings import Encoder
from app.rag.hybrid import sync_linked, search_cvs
from app.rag.vector_store import VectorStore
from scripts.index_cvs import snapshot

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT/"data"/"benchmark400"
MANIFEST = ROOT/"data"/"dataset.v1.json"
TERMS = ["Kubernetes","Docker","Power BI","SQL","Python","Java","Excel","Tableau","React","Angular"]
NEGATIVE = ["UnlistedSkillX731", "UnlistedSkillZ942"]


def prepare():
    PRIVATE.mkdir(exist_ok=True,parents=True)
    files = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    if len(files) != 400 or len({f["sha256"] for f in files}) != 400:
        raise ValueError("Expected 400 unique sources")
    truth = {s:[] for s in TERMS+NEGATIVE}
    mapping = PRIVATE/"links.csv"
    paths = []
    with mapping.open("w",encoding="utf-8") as stream:
        stream.write("document_sha256,application_id,document_id\n")
        for i,f in enumerate(files):
            path = ROOT/"cvs"/f["filename"]
            if path.resolve().parent != (ROOT/"cvs").resolve():
                raise ValueError("Invalid manifest path")
            digest, data = read_pdf(path)
            if digest != f["sha256"]:
                raise ValueError("Manifest mismatch")
            paths.append(path)
            stream.write(f"{digest},A{i},D{i}\n")
            text = "\n".join(extract_pages(data))
            for term in truth:
                if re.search(r"\b"+re.escape(term)+r"\b",text,re.I):
                    truth[term].append(f"A{i}")
    entries, report = snapshot(paths, ROOT/"data"/"extraction.sqlite3", mapping)
    print("PDFs",report["unique_pdfs"],"passages",len(entries),flush=True)
    with closing(VectorStore(PRIVATE/"vectors",linked=True)) as store:
        path = PRIVATE/(store.collection.name+".sqlite3")
        encoder = Encoder()
        sync_linked(path,entries,store,encoder)
        print("indexed applications",len({e.application for e in entries}),flush=True)
        return score(store,path,encoder,truth,entries)


def score(store,path,encoder,truth,entries):
    ids = {f"A{i}" for i in range(400)}
    indexed = {(e.application,e.document,e.chunk.page,e.chunk.start,e.chunk.end,e.chunk.text) for e in entries}
    rows = []
    times = []
    for term in TERMS+NEGATIVE:
        expected = set(truth[term])
        if bool(expected) != (term in TERMS):
            raise ValueError("Check gold labels for "+term)
        start = perf_counter()
        hits = search_cvs(term,authorized_ids=ids,store=store,encoder=encoder,path=path,limit=10)
        times.append((perf_counter()-start)*1000)
        returned = [h.application_id for h in hits]
        valid = sum((h.application_id,h.passage.document_id,h.passage.page,h.passage.line_start,
                     h.passage.line_end,h.passage.excerpt) in indexed for h in hits)
        restricted = ids-set(returned)
        second = search_cvs(term,authorized_ids=restricted,store=store,encoder=encoder,path=path,limit=10)
        leaks = sum(h.application_id not in restricted for h in second)
        row = dict(term=term,expected=len(expected),leaks=leaks,cited=len(hits),valid=valid)
        if expected:
            row.update(p5=len(expected.intersection(returned[:5]))/5,
                       r10=len(expected.intersection(returned))/len(expected))
        else:
            row["no_literal_support"] = not any(term.lower() in h.passage.excerpt.lower() for h in hits)
        rows.append(row)
    result = dict(manifest_sha256=sha256(MANIFEST.read_bytes()).hexdigest(),pdfs=400,
                  indexed=len({e.application for e in entries}),questions=rows,
                  precision_at_5=mean(r["p5"] for r in rows if "p5" in r),
                  recall_at_10=mean(r["r10"] for r in rows if "r10" in r),
                  leaks=sum(r["leaks"] for r in rows),passages=sum(r["cited"] for r in rows),
                  verified=sum(r["valid"] for r in rows),p50_ms=sorted(times)[5],p95_ms=max(times))
    (PRIVATE/"metrics.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    prepare()
