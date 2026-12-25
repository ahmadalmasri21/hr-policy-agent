"""Chunks from the real documents, plus split() on small made-up texts."""

import pytest

from hr_agent.rag.chunk import MAX_CHARS, chunk, split
from hr_agent.rag.load import load_all


@pytest.fixture(scope="module")
def chunks():
    return [c for doc in load_all() for c in chunk(doc)]


def find(chunks, source, language, section):
    return [c for c in chunks if (c.source, c.language, c.section) == (source, language, section)]


def sections(chunks, source, language):
    return {c.section for c in chunks if (c.source, c.language) == (source, language)}


@pytest.mark.parametrize("source, count", [("labour_law", 74), ("executive_regulation", 39), ("handbook", 72)])
def test_both_languages_have_the_same_sections(chunks, source, count):
    english = sections(chunks, source, "en")
    assert len(english) == count
    assert english == sections(chunks, source, "ar")


def test_chunks_are_unique_and_not_too_long(chunks):
    keys = {(c.source, c.language, c.section, c.part) for c in chunks}
    assert len(keys) == len(chunks)
    assert max(len(c.text) for c in chunks) <= MAX_CHARS


@pytest.mark.parametrize("source, language, section, title", [
    ("labour_law", "en", "31", "Sick Leave"),
    ("labour_law", "ar", "31", "الإجازة المرضية"),
    ("labour_law", "en", "59", ""),   # starts straight with the fine
    ("executive_regulation", "en", "11",
     "Grant of a New Permit after Employment Contract Expiry during the Probation Period"),
    ("handbook", "en", "4.3", "Sick Leave"),
    ("handbook", "ar", "Appendix A", "ملخص الإجازات"),
])
def test_titles(chunks, source, language, section, title):
    assert find(chunks, source, language, section)[0].title == title


def test_long_section_is_cut_between_clauses(chunks):
    first, second = find(chunks, "handbook", "en", "4.3")
    assert (first.part, second.part) == (1, 2)
    assert first.text.startswith("4.3.1 ")
    assert second.text.startswith("4.3.")


def test_definitions_keep_one_term_per_line(chunks):
    text = "\n".join(c.text for c in find(chunks, "labour_law", "en", "1"))
    assert "\nBasic Wage : The wage specified in the employment contract" in text


def test_signature_is_left_out(chunks):
    assert "Zayed" not in find(chunks, "labour_law", "en", "74")[0].text


def test_split_leaves_short_text_alone():
    assert split("1. one\n2. two") == ["1. one\n2. two"]


def test_split_fills_a_piece_before_starting_the_next():
    clause = "x" * (MAX_CHARS // 2 - 10)
    pieces = split(f"1. {clause}\n2. {clause}\n3. {clause}")
    assert [p[:2] for p in pieces] == ["1.", "3."]


def test_split_goes_inside_a_clause_that_is_too_long():
    item = "x" * (MAX_CHARS - 100)
    pieces = split(f"1. The following:\na. {item}\nb. {item}")
    assert [p[:2] for p in pieces] == ["1.", "b."]
