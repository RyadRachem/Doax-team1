"""Questions on a candidate's CV, answered with passages.

The kit agent may only ask about the candidate it is preparing: the candidate is chosen by code, not by the model.
`MockRagClient` searches the CV summary we already have; `HybridRagClient` uses Fadoua's RAG (app/rag/hybrid.py).
"""

import logging
import re
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.manager.draft import normalize
from app.schemas.scheduling import ShortlistedCandidate

LOG = logging.getLogger("doxa.rag_client")
MAX_QUESTION = 500   # search_cvs refuses longer questions
MAX_PASSAGE = 1200   # what the kit agent sees of one passage


class RagClient(Protocol):
    def search_cv(self, candidate: ShortlistedCandidate, question: str) -> list[dict]: ...


class MockRagClient:
    """Keyword match over the CV summary we have. Returns [{"passage", "source"}]."""

    def search_cv(self, candidate: ShortlistedCandidate, question: str) -> list[dict]:
        words = {w for w in re.findall(r"\w+", normalize(question)) if len(w) > 3}
        passages = ([(t, "compétences") for t in candidate.skills] + [(t, "réalisations") for t in candidate.highlights]
                    + [(t, "points faibles") for t in candidate.gaps])
        hits = [{"passage": text, "source": source} for text, source in passages
                if words & set(re.findall(r"\w+", normalize(text)))]
        return hits[:5]


class HybridRagClient:
    """Fadoua's hybrid search (vectors + SQLite FTS5), scoped by code to ONE application id.

    Her search keeps the best passage per application, so each question returns at most one cited passage.
    If the index is not ready or the question is refused, the kit is written without CV passages (no crash).
    """

    def __init__(self, store, encoder, index_path: Path, search: Callable | None = None):
        if search is None:
            from app.rag.hybrid import search_cvs  # needs chromadb / onnxruntime: imported only when used
            search = search_cvs
        self.store, self.encoder, self.index_path, self._search = store, encoder, Path(index_path), search

    def search_cv(self, candidate: ShortlistedCandidate, question: str) -> list[dict]:
        query = " ".join(str(question).split())[:MAX_QUESTION]
        if not query or not candidate.application_id:
            return []
        try:
            matches = self._search(query, authorized_ids={candidate.application_id}, store=self.store,
                                   encoder=self.encoder, path=self.index_path, limit=1)
        except (RuntimeError, ValueError, PermissionError, sqlite3.Error) as exc:
            LOG.warning("CV search unavailable for %s: %s", candidate.application_id, type(exc).__name__)
            return []
        hits = []
        for match in matches:
            if match.application_id != candidate.application_id:  # never another candidate's CV
                continue
            p = match.passage
            hits.append({"passage": p.excerpt[:MAX_PASSAGE], "source": f"CV p.{p.page}, l.{p.line_start}-{p.line_end}",
                         "document_id": p.document_id})
        return hits

    def close(self) -> None:
        self.store.close()


def open_hybrid_rag(chroma_path: str, index_path: str) -> HybridRagClient:
    """One encoder and one vector store for the whole app (loading the model on every call would be slow)."""
    chroma, index = Path(chroma_path), Path(index_path)
    for label, path in (("RAG_CHROMA_PATH", chroma), ("RAG_INDEX_PATH", index)):
        if not path.exists():
            raise ValueError(f"RAG_MODE=hybrid but {label} does not exist: {path}")
    from app.rag.embeddings import Encoder
    from app.rag.vector_store import VectorStore
    return HybridRagClient(VectorStore(chroma, linked=True), Encoder(), index)
