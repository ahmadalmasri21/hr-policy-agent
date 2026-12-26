"""Search on a small table with made-up vectors, rolled back after each test.

The tests marked `model` use the real model on the real table.
"""

from contextlib import contextmanager

import numpy as np
import psycopg
import pytest

from hr_agent.config import get_settings
from hr_agent.db.connection import documents_session, ingest_session
from hr_agent.rag import ingest, retrieve
from hr_agent.schemas import Chunk


@pytest.fixture(scope="module", autouse=True)
def table_available(db_available):
    try:
        with documents_session() as cur:
            cur.execute("SELECT 1 FROM chunks LIMIT 1")
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        pytest.skip("run hr_agent/db/documents.sql first")


def vector(similarity):
    """Length 1, with this cosine to the question."""
    v = np.zeros(get_settings().embedding_dim)
    v[0], v[1] = similarity, np.sqrt(1 - similarity**2)
    return v


def row(section, similarity, text="Nothing special.", language="en", source="handbook", part=1):
    return Chunk(source=source, language=language, section=section, title=f"Title {section}",
                 text=text, part=part), vector(similarity)


@pytest.fixture
def table(monkeypatch):
    """Call it with rows to fill the table that search() will see."""
    monkeypatch.setattr(retrieve, "embed_question", lambda text: vector(1))
    with ingest_session() as cur:
        @contextmanager
        def session():
            yield cur

        monkeypatch.setattr(retrieve, "documents_session", session)
        yield lambda *rows: ingest.replace_all(cur, *zip(*rows))
        raise psycopg.Rollback


def sections(hits):
    return [h.section for h in hits]


def test_closest_meaning_first(table):
    table(row("1.1", 0.2), row("1.2", 0.6), row("1.3", 0.4))
    hits = retrieve.search("anything")
    assert sections(hits) == ["1.2", "1.3", "1.1"]
    assert hits[0].score == pytest.approx(0.6)


def test_exact_word_lifts_a_close_match(table):
    table(row("6.5", 0.45), row("6.6", 0.40, "Salik tolls are reimbursed."))
    hits = retrieve.search("Salik")
    assert sections(hits) == ["6.6", "6.5"]
    assert hits[0].score == pytest.approx(0.6)   # 0.4 + the full keyword weight


def test_keywords_can_be_left_out(table):
    table(row("6.5", 0.45), row("6.6", 0.40, "Salik tolls are reimbursed."))
    assert sections(retrieve.search("Salik", weight=0)) == ["6.5", "6.6"]


def test_rare_word_counts_more_than_a_common_one(table):
    table(row("1.1", 0.4, "The company pays."), row("1.2", 0.4, "The company decides."),
          row("1.3", 0.4, "Salik."))
    assert sections(retrieve.search("company Salik"))[0] == "1.3"


def test_whole_section_comes_back_once(table):
    table(row("4.3", 0.1, "First part.", part=1), row("4.3", 0.7, "Second part.", part=2), row("4.4", 0.5))
    hits = retrieve.search("anything")
    assert sections(hits) == ["4.3", "4.4"]
    assert hits[0].text == "First part.\nSecond part."


def test_match_in_english_is_returned_in_arabic(table):
    table(row("4.3", 0.7, "Sick leave."), row("4.3", 0.1, "إجازة مرضية.", "ar"),
          row("4.4", 0.5, "Maternity."), row("4.4", 0.2, "إجازة وضع.", "ar"))
    hits = retrieve.search("سؤال")
    assert [(h.section, h.language) for h in hits] == [("4.3", "ar"), ("4.4", "ar")]


def test_source_and_limit(table):
    table(row("29", 0.9, source="labour_law"), row("4.2", 0.5), row("4.3", 0.4))
    assert sections(retrieve.search("anything", source="handbook")) == ["4.2", "4.3"]
    assert sections(retrieve.search("anything", limit=1)) == ["29"]


def test_question_without_useful_words(table):
    table(row("1.1", 0.3))
    assert sections(retrieve.search("what is the?")) == ["1.1"]


def test_get_section(table):
    table(row("29", 0.1, "First part.", source="labour_law"), row("29", 0.1, "Second part.", source="labour_law", part=2))
    assert retrieve.get_section("labour_law", "29", "en").text == "First part.\nSecond part."
    assert retrieve.get_section("labour_law", "29", "ar") is None
    assert retrieve.get_section("handbook", "29", "en") is None


@pytest.mark.model
@pytest.mark.parametrize("question, source, reference", [
    ("Can I move unused vacation days to next year?", "handbook", "Handbook 4.2"),
    ("توفي والدي، كم يوما يحق لي؟", "handbook", "Handbook 4.6"),
    ("How is end of service gratuity calculated?", "labour_law", "Art. 51"),
    ("ما الذي يجوز خصمه من أجري؟", "labour_law", "Art. 25"),
    ("Salik", None, "Handbook 6.6"),
])
def test_real_questions(question, source, reference):
    hits = retrieve.search(question, source)
    if not hits:
        pytest.skip("run python -m hr_agent.rag.ingest first")
    assert reference in [h.reference for h in hits[:3]]
