"""Questions on a candidate's CV, answered with passages. Fadoua's RAG service will replace MockRagClient.

The kit agent may only ask about the candidate it is preparing: the candidate is chosen by code, not by the model.
"""

import re
from typing import Protocol

from app.manager.draft import normalize
from app.schemas.scheduling import ShortlistedCandidate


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
