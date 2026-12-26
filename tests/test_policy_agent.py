"""The policy agent with a scripted model and canned sections.

What matters here is what happens to the model's citations. How good the answers are
needs the real model and comes with the evals.
"""

import json

import pytest

from hr_agent.agents import policy
from hr_agent.schemas import Question, SearchHit
from hr_agent.tools import policy as tools
from tests.fakes import final, make_llm, reply, tool_use

SECTIONS = {
    "handbook": ("4.3", "4.3.1 **Entitlement.** Employees get\n90 days of sick leave."),
    "labour_law": ("31", "1. A worker is entitled to sick leave of no more than 90 days."),
    "executive_regulation": ("20", "Sick leave needs a medical report."),
}
HANDBOOK = {"source": "handbook", "reference": "Handbook 4.3", "quote": None}
LAW = {"source": "labour_law", "reference": "Art. 31", "quote": None}


@pytest.fixture(autouse=True)
def canned_search(monkeypatch):
    def search(query, source, limit):
        section, text = SECTIONS[source]
        return [SearchHit(source=source, language="en", section=section, title="Sick Leave", text=text, score=0.8)]
    monkeypatch.setattr(tools, "search", search)


def ask(*citations, language="en", searches=True, query="sick leave"):
    replies = [final(answer="You get 90 days.", language=language, citations=list(citations))]
    if searches:
        replies.insert(0, reply(tool_use("search_policy", {"query": query}), stop="tool_use"))
    llm, client = make_llm(replies)
    result = policy.run(Question(text="How many sick days?", employee_id="GDS-10023"), llm)
    assert result.agent == "policy"
    return result.answer, client


def test_model_gets_the_sections():
    _, client = ask(HANDBOOK)
    [result] = client.calls[1]["messages"][-1]["content"]
    assert [r["reference"] for r in json.loads(result["content"])] == ["Handbook 4.3", "Art. 31", "Art. 20"]


def test_answer_with_its_sources():
    answer, _ = ask(HANDBOOK, LAW)
    assert answer.answer == "You get 90 days."
    assert [c.reference for c in answer.citations] == ["Handbook 4.3", "Art. 31"]
    assert answer.cites_law


@pytest.mark.parametrize("made_up", [
    {"source": "labour_law", "reference": "Art. 99", "quote": None},
    {"source": "handbook", "reference": "Handbook 4.31", "quote": None},
    {"source": "executive_regulation", "reference": "Art. 31", "quote": None},   # right number, wrong document
    {"source": "hr_database", "reference": "leave_balances 2026", "quote": None},
])
def test_section_that_was_never_opened_is_dropped(made_up):
    answer, _ = ask(HANDBOOK, made_up)
    assert [c.reference for c in answer.citations] == ["Handbook 4.3"]


def test_part_of_an_opened_section_is_fine():
    answer, _ = ask(HANDBOOK | {"reference": "Handbook 4.3.1"}, LAW | {"reference": "Art. 31 (1)"})
    assert [c.reference for c in answer.citations] == ["Handbook 4.3.1", "Art. 31 (1)"]


@pytest.mark.parametrize("quote, kept", [
    ("Entitlement. Employees get 90 days of sick leave.", True),   # no bold, no line break
    ("Employees get 120 days of sick leave.", False),
])
def test_quote_has_to_be_in_the_section(quote, kept):
    answer, _ = ask(HANDBOOK | {"quote": quote})
    assert answer.citations[0].quote == (quote if kept else None)


@pytest.mark.parametrize("language", ["en", "ar"])
def test_no_source_no_answer(language):
    answer, _ = ask(language=language)
    assert answer.answer == policy.NO_SOURCE[language]
    assert answer.language == language
    assert answer.citations == []


def test_answering_from_memory_is_not_accepted():
    answer, _ = ask(LAW, searches=False)
    assert answer.answer == policy.NO_SOURCE["en"]


@pytest.mark.model
def test_with_the_real_search(monkeypatch, db_available):
    monkeypatch.undo()   # back to the real search
    if not tools.search("sick leave"):
        pytest.skip("run python -m hr_agent.rag.ingest first")
    quote = "Employees may take up to 2 single days of sick leave per calendar year without a medical certificate."
    answer, _ = ask(HANDBOOK | {"quote": quote}, LAW, query="How is sick leave paid?")
    assert [c.reference for c in answer.citations] == ["Handbook 4.3", "Art. 31"]
    assert answer.citations[0].quote == quote
