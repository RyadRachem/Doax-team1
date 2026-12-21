"""The kit agent's CV search through Fadoua's RAG: one candidate only, failures never crash a kit."""
import sqlite3
from dataclasses import dataclass

import pytest

from app.schemas.scheduling import ShortlistedCandidate
from app.tools.rag_client import MAX_PASSAGE, MAX_QUESTION, HybridRagClient, open_hybrid_rag


@dataclass
class Passage:  # same fields as app.rag.hybrid.Passage
    document_id: str
    page: int
    line_start: int
    line_end: int
    excerpt: str


@dataclass
class Match:
    application_id: str
    passage: Passage


class FakeSearch:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result or [], error, []

    def __call__(self, query, **kwargs):
        self.calls.append((query, kwargs))
        if self.error:
            raise self.error
        return self.result


CANDIDATE = ShortlistedCandidate(application_id="APP-211", candidate_label="Candidat I", skills=["PostgreSQL"])


def client(search):
    return HybridRagClient(store="STORE", encoder="ENC", index_path="index.sqlite3", search=search)


def test_search_is_scoped_by_code_to_the_candidate_and_cited():
    search = FakeSearch([Match("APP-211", Passage("DOC-9", 2, 10, 14, "Migration PostgreSQL 14"))])
    hits = client(search).search_cv(CANDIDATE, "  expérience   PostgreSQL ")
    query, kwargs = search.calls[0]
    assert query == "expérience PostgreSQL"
    assert kwargs["authorized_ids"] == {"APP-211"} and kwargs["limit"] == 1
    assert kwargs["store"] == "STORE" and kwargs["encoder"] == "ENC"
    assert hits == [{"passage": "Migration PostgreSQL 14", "source": "CV p.2, l.10-14", "document_id": "DOC-9"}]


def test_another_candidates_passage_is_never_returned():
    search = FakeSearch([Match("APP-999", Passage("DOC-1", 1, 1, 2, "secret"))])
    assert client(search).search_cv(CANDIDATE, "PostgreSQL") == []


def test_long_question_and_passage_are_cut():
    search = FakeSearch([Match("APP-211", Passage("D", 1, 1, 2, "x" * 5000))])
    hits = client(search).search_cv(CANDIDATE, "a " * 1000)
    assert len(search.calls[0][0]) <= MAX_QUESTION
    assert len(hits[0]["passage"]) == MAX_PASSAGE


@pytest.mark.parametrize("error", [RuntimeError("index not ready"), ValueError("bad"), PermissionError("unlinked"),
                                   sqlite3.OperationalError("locked")])
def test_index_problems_give_no_passages_instead_of_crashing(error):
    assert client(FakeSearch(error=error)).search_cv(CANDIDATE, "PostgreSQL") == []


def test_empty_question_does_not_search():
    search = FakeSearch()
    assert client(search).search_cv(CANDIDATE, "   ") == [] and search.calls == []


def test_hybrid_mode_refuses_missing_paths(tmp_path):
    with pytest.raises(ValueError, match="RAG_CHROMA_PATH"):
        open_hybrid_rag(str(tmp_path / "nope"), str(tmp_path / "index.sqlite3"))
