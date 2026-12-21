"""Run a bilingual search using only fictional documents in a temporary index."""
import argparse
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from app.rag.chunker import chunks
from app.rag.embeddings import Encoder
from app.rag.vector_store import Entry, VectorStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?", default="Création de tableaux de bord financiers dans une banque")
    args = parser.parse_args()
    if not args.query.strip():
        parser.error("Enter a question")
    docs = {
        "A": ("en", "Developed financial reporting dashboards for a bank."),
        "B": ("fr", "Enseignement du piano et du violon au conservatoire."),
        "C": ("en", "Built web applications using React and FastAPI."),
        "restricted": ("en", "Built bank dashboards with Power BI."),
    }
    entries = []
    for key, (language, text) in docs.items():
        digest = sha256(text.encode()).hexdigest()
        chunk, = chunks(digest, ["Experience\n" + text])
        entries.append(Entry(chunk, language, key, "sample-" + key))
    model = Encoder()
    with TemporaryDirectory() as folder, closing(VectorStore(Path(folder), linked=True)) as store:
        store.sync(entries, model)
        hits = store.search(args.query, model, authorized_ids={"A", "B", "C"}, limit=3)
        print("Synthetic demo. Lower cosine distance means closer passage meaning.")
        for hit in hits:
            key = hit["source"]["application_id"]
            print(f"{hit['distance']:.3f}  {key}  {docs[key][1]}")


if __name__ == "__main__":
    main()
