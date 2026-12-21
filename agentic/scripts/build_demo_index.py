"""Build and verify only the five fictional kit CVs, under data/kit-demo."""
from contextlib import closing
from pathlib import Path

import pymupdf
from app.extraction.batch import ingest
from app.extraction.pdf_loader import read_pdf
from app.rag.embeddings import Encoder
from app.rag.hybrid import sync_linked
from app.rag.vector_store import VectorStore
from app.schemas.scheduling import ShortlistedCandidate
from app.tools.rag_client import open_hybrid_rag
from scripts.index_cvs import snapshot

ROOT = Path(__file__).resolve().parents[1]/"data"/"kit-demo"
CASES = {
    "APP-211": ("fr", "Docker", "Développement d'une API REST avec Java, Spring, Docker et PostgreSQL."),
    "APP-212": ("en", "Kotlin", "Migrated Oracle to PostgreSQL and built services using Java and Kotlin."),
    "APP-213": ("fr", "MySQL", "Encadrement de quatre développeurs sur une application Java, Spring et MySQL."),
    "APP-214": ("fr", "Spring Boot", "Stage de fin d'études avec développement Java, Spring Boot et PostgreSQL."),
    "APP-215": ("en", "microservices", "Designed a microservices platform using Java and PostgreSQL."),
}


def build(root=ROOT):
    root.mkdir(exist_ok=True,parents=True)
    links, cache = root/"links.csv", root/"profiles.sqlite3"
    chroma, index = root/"chroma", root/"linked.sqlite3"
    paths = []
    with links.open("w",encoding="utf-8") as stream:
        stream.write("document_sha256,application_id,document_id\n")
        for app,(lang,_,line) in CASES.items():
            pdf = root/(app+".pdf")
            heading = "Expérience professionnelle" if lang=="fr" else "Professional experience"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((30,60),heading+"\n"+line)
                pdf.write_bytes(doc.tobytes(no_new_id=True))
            stream.write(f"{read_pdf(pdf)[0]},{app},DEMO-{app}\n")
            paths.append(pdf)
    ingest(paths,cache)
    entries,_ = snapshot(paths,cache,links)
    with closing(VectorStore(chroma,linked=True)) as store:
        sync_linked(index,entries,store,Encoder())
    with closing(open_hybrid_rag(str(chroma),str(index))) as rag:
        for app,(lang,term,_) in CASES.items():
            candidate = ShortlistedCandidate(application_id=app,candidate_label="Demo",language=lang)
            hits = rag.search_cv(candidate,term)
            if len(hits)!=1 or hits[0]["document_id"]!="DEMO-"+app or term not in hits[0]["passage"]:
                raise RuntimeError("Missing or wrong CV for "+app)
            print(app,lang,term,hits[0]["source"])
        candidate = candidate.model_copy(update={"application_id":"APP-unlinked"})
        if rag.search_cv(candidate,"Java"):
            raise RuntimeError("Unexpected cross-application result")
        print("Verified 5/5 linked applications and 0 unlinked results")


if __name__=="__main__":
    build()
