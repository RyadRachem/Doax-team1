"""Separate the private staging collection from application-scoped retrieval."""
from dataclasses import dataclass, field
from pathlib import Path

import chromadb
from chromadb.config import Settings
from chromadb.errors import NotFoundError

from app.schemas.candidate import SkillEvidence
from .chunker import Chunk
from app.config import PIPELINE
from .model_files import MODEL, REVISION


@dataclass(frozen=True)
class Entry:
    chunk: Chunk
    language: str
    application: str = ""
    document: str = ""
    evidence: tuple[SkillEvidence, ...] = field(default=(), repr=False)
    document_version: int | None = None

    def key(self) -> str:
        key = self.chunk.key(self.application, self.document)
        return key if self.document_version is None else f"{key}-v{self.document_version}"

    def metadata(self) -> dict:
        c = self.chunk
        meta = {"sha256": c.digest, "language": self.language, "section": c.section,
                "page": c.page, "line_start": c.start, "line_end": c.end, "part": c.part}
        if self.application:
            meta.update(application_id=self.application, document_id=self.document)
        if self.document_version is not None:
            meta["document_version"] = self.document_version
        return meta


class VectorStore:
    def __init__(self, path: Path, *, linked: bool, chunk_version=None):
        if (PIPELINE.embedding_model, PIPELINE.embedding_revision) != (MODEL, REVISION):
            raise ValueError("Install the configured encoder revision before indexing")
        version = chunk_version or PIPELINE.chunking_version
        if not version.startswith("chunk-v") or not version[7:].isdigit():
            raise ValueError("Invalid chunk version")
        self.suffix = f"{MODEL.split('/')[-1]}-{REVISION[:12]}__{version}-s{PIPELINE.chunk_size}"
        self.linked = linked
        self.client = chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))
        scope = "linked" if linked else "staging"
        self.collection = self.client.get_or_create_collection(
            f"cv_{scope}__{self.suffix}", embedding_function=None,
            metadata={"hnsw:space": "cosine", "revision": REVISION},
        )

    def close(self):
        self.client.close()

    def _staged_vectors(self, desired, missing):
        """Indexing only. Copy exact matching vectors, never source text or permissions."""
        if not self.linked or not missing:
            return {}
        try:
            staged = self.client.get_collection(f"cv_staging__{self.suffix}",
                                                embedding_function=None)
        except NotFoundError:
            return {}
        sources = {desired[key].chunk.key(): desired[key].chunk.text for key in missing}
        keys = list(sources)
        vectors = {}
        for offset in range(0, len(keys), 500):
            rows = staged.get(ids=keys[offset:offset+500], include=["embeddings"])
            for key, vector in zip(rows["ids"], rows["embeddings"], strict=True):
                vectors[sources[key]] = vector
        return vectors

    def sync(self, entries: list[Entry], encoder, progress=None) -> dict:
        """Input must be a complete snapshot of this collection, never a partial batch."""
        if not entries:
            raise ValueError("Refusing to replace the index with an empty snapshot")
        desired = {}
        for entry in entries:
            if bool(entry.application) != self.linked or bool(entry.document) != self.linked:
                raise ValueError("Application and document IDs must match the collection scope")
            desired[entry.key()] = entry
        existing = set(self.collection.get(include=[])["ids"])
        missing = desired.keys() - existing
        # Repeated passages and multiple applications can share embedding work.
        grouped = {}
        for key in sorted(missing):
            grouped.setdefault(desired[key].chunk.text, []).append(key)
        staged = self._staged_vectors(desired, missing)
        texts = sorted(grouped, key=len)
        for offset in range(0, len(texts), 16):
            batch = texts[offset:offset+16]
            new = [text for text in batch if text not in staged]
            vectors = dict(zip(new, encoder.embed(new), strict=True)) if new else {}
            ids, embeddings = [], []
            for text in batch:
                vector = staged[text] if text in staged else vectors[text]
                for key in grouped[text]:
                    ids.append(key)
                    embeddings.append(vector)
            for i in range(0, len(ids), 500):
                keys = ids[i:i+500]
                self.collection.upsert(ids=keys, embeddings=embeddings[i:i+500],
                                       metadatas=[desired[k].metadata() for k in keys])
            if progress:
                progress(offset + len(batch), len(texts))
        # Remove superseded references only after all new vectors were stored.
        stale = list(existing - desired.keys())
        for i in range(0, len(stale), 500):
            self.collection.delete(ids=stale[i:i+500])
        if self.collection.count() != len(desired):
            raise RuntimeError("Index size mismatch. Rerun the full sync.")
        return {"passages": len(desired), "reused": len(desired) - len(missing),
                "from_staging": len(staged), "embedded_texts": len(texts) - len(staged),
                "removed": len(stale)}

    def search(self, query: str, encoder, *, authorized_ids: set[str], limit: int = 5):
        """Use only trusted backend IDs already restricted to the active job."""
        if not self.linked:
            raise PermissionError("Unlinked CVs cannot be searched")
        if not isinstance(authorized_ids, (set, frozenset)) or not authorized_ids:
            return []
        if any(not isinstance(key, str) or not key.strip() for key in authorized_ids):
            raise ValueError("Invalid application scope")
        if not 1 <= limit <= 50:
            raise ValueError("Limit must be 1 through 50")
        matches = self.collection.query(
            query_embeddings=encoder.embed([query], query=True),
            where={"application_id": {"$in": sorted(authorized_ids)}},
            n_results=limit, include=["metadatas", "distances"],
        )
        return [{"id": key, "source": meta, "distance": distance}
                for key, meta, distance in zip(matches["ids"][0], matches["metadatas"][0],
                                               matches["distances"][0], strict=True)]
