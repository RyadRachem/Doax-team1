"""Demonstrate the V4 read tools with fictional records only."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from app.mock_backend.documents import active_index, replace_cv
from app.mock_backend.history import Backend
from app.mock_backend.seed import seed
from app.mock_backend.tools import ReviewTools
from app.rag.embeddings import Encoder
from app.rag.vector_store import VectorStore


def main():
    with TemporaryDirectory() as temp:
        backend = Backend(temp)
        key = seed(backend)
        tools = ReviewTools(backend, authorized_recruitments={key})
        print(json.dumps(tools.check_consistency(key), indent=2))
        encoder = Encoder()
        for i, skill in enumerate(("Python","SQL"), 1):
            path = Path(temp) / f"sample{i}.pdf"
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((40,50), f"Experience\nDeveloped financial reporting systems with {skill}.")
                pdf.save(path)
            replace_cv(backend, key, "A", "D1", path, "hr", encoder, expected=i-1)
            with closing(VectorStore(active_index(backend)/"chroma", linked=True)) as store:
                metadata = store.collection.get(include=["metadatas"])["metadatas"]
                print("Indexed D1 versions", sorted({m["document_version"] for m in metadata}))
        print("D1 history", [r["version"] for r in tools.get_version_history("cv", "D1")])


if __name__ == "__main__":
    main()
