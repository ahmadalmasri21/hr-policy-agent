"""The counting in evals/retrieval.py, with a search that always returns the same sections."""

from types import SimpleNamespace as NS

import pytest

from evals import retrieval
from evals.cases import Case


def case(*cites):
    return Case(id="sick-pay-en", kind="better", question="Is it paid?", expected="Yes.", cites=list(cites))


@pytest.fixture
def searches(monkeypatch):
    calls = []

    def search(question, source, limit, weight):
        calls.append((source, weight))
        return [NS(section=s) for s in ("4.2", "4.3", "4.4")]

    monkeypatch.setattr(retrieval.retrieve, "search", search)
    return calls


def test_every_section_is_looked_up_in_its_own_document(searches):
    retrieval.look_up([case("handbook 4.3", "handbook 10.3|labour_law 51")], weight=0.1)
    assert searches == [("handbook", 0.1), ("handbook", 0.1), ("labour_law", 0.1)]


def test_questions_without_a_source_are_skipped(searches):
    hello = Case(id="hello-en", kind="small_talk", agent="other", question="Hello", expected="A greeting.")
    assert retrieval.look_up([hello], weight=0.2) == []


def test_ranks(searches):
    lookups = retrieval.look_up([case("handbook 4.2", "handbook 4.4", "handbook 9.9")], weight=0.2)
    assert [x.rank for x in lookups] == [1, 3, None]
    assert [retrieval.found_within(lookups, depth) for depth in (1, 2, 3)] == [1, 1, 2]
