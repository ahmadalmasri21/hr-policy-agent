"""The search is replaced by canned sections, apart from the tests marked `model`."""

import psycopg
import pytest
from pydantic import ValidationError

from hr_agent.rag.retrieve import get_section
from hr_agent.schemas import SearchHit
from hr_agent.tools import policy
from hr_agent.tools.base import RequestContext

CTX = RequestContext("GDS-10023")


def hit(source, section):
    return SearchHit(source=source, language="en", section=section, title="Sick Leave", text="90 days.", score=0.8)


def tools(found):
    return {tool.name: tool for tool in policy.policy_tools(found)}


@pytest.fixture
def fake_search(monkeypatch):
    monkeypatch.setattr(policy, "search", lambda query, source, limit: [hit(source, "31")])


@pytest.fixture
def asked_for(monkeypatch):
    """Records what read_section looks up, and finds only law article 31."""
    calls = []

    def fake(source, section, language):
        calls.append((source, section, language))
        return hit(source, section) if (source, section) == ("labour_law", "31") else None

    monkeypatch.setattr(policy, "get_section", fake)
    return calls


def test_search_returns_every_source(fake_search):
    found = []
    result = tools(found)["search_policy"].run(CTX, {"query": "sick leave"})
    assert [(r["source"], r["reference"]) for r in result] == [
        ("handbook", "Handbook 31"), ("labour_law", "Art. 31"), ("executive_regulation", "Art. 31"),
    ]
    assert result[0]["text"] == "90 days."
    assert [c.reference for c in found] == [r["reference"] for r in result]


def test_found_keeps_growing(fake_search, asked_for):
    found = []
    t = tools(found)
    t["search_policy"].run(CTX, {"query": "sick leave"})
    t["read_section"].run(CTX, {"source": "labour_law", "section": "31", "language": "en"})
    assert len(found) == 4


@pytest.mark.parametrize("source, written, number", [
    ("labour_law", "29", "29"),
    ("labour_law", "Art. 29 (3)", "29"),
    ("labour_law", "Federal Decree-Law No. 33 of 2021, Art. 31", "31"),
    ("labour_law", "المرسوم بقانون رقم 33 لسنة 2021، المادة 31", "31"),
    ("handbook", "4.3", "4.3"),
    ("handbook", "Handbook 4.3.1", "4.3"),
    ("handbook", "Appendix A", "Appendix A"),
])
def test_section_number_can_be_written_differently(asked_for, source, written, number):
    tools([])["read_section"].run(CTX, {"source": source, "section": written, "language": "ar"})
    assert asked_for == [(source, number, "ar")]


def test_missing_section_is_explained_and_not_added(asked_for):
    found = []
    result = tools(found)["read_section"].run(CTX, {"source": "labour_law", "section": "99", "language": "en"})
    assert result == {"found": False, "problem": "There is no section 99 in labour_law."}
    assert found == []


def test_unknown_source_is_refused():
    with pytest.raises(ValidationError):
        tools([])["read_section"].run(CTX, {"source": "blog", "section": "1", "language": "en"})


@pytest.mark.model
def test_on_the_real_documents(db_available):
    try:
        article = get_section("labour_law", "29", "ar")
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        article = None
    if article is None:
        pytest.skip("run hr_agent/db/documents.sql and python -m hr_agent.rag.ingest first")
    assert article.reference == "Art. 29"

    result = tools([])["search_policy"].run(CTX, {"query": "How is sick leave paid?"})
    assert {"Handbook 4.3", "Art. 31"} <= {r["reference"] for r in result}
