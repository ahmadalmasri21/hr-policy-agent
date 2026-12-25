"""Text extraction from the real files in data/raw. No database or model needed."""

import re

import pytest

from hr_agent.rag.load import FILES, _repair_line, load, normalize

ARTICLE = {"en": r"^Article ?\((\d+) ?\)$", "ar": r"^المادة \((\d+)\)$"}


@pytest.fixture(scope="module")
def texts():
    return {key: load(*key) for key in FILES}


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("source, articles", [("labour_law", 74), ("executive_regulation", 39)])
def test_every_article_is_there_in_order(texts, source, articles, language):
    found = re.findall(ARTICLE[language], texts[source, language], flags=re.M)
    assert [int(n) for n in found] == list(range(1, articles + 1))


@pytest.mark.parametrize("key, phrase", [
    (("labour_law", "en"), "Sick Leave"),
    (("labour_law", "ar"), "إجازة حداد لمدة (5) خمسة أيام"),
    (("executive_regulation", "ar"), "مع مراعاة أحكام البند رقم (1) من المادة رقم (70) من المرسوم بقانون"),
    (("handbook", "en"), "### 4.3 Sick Leave"),
    (("handbook", "ar"), "### 4.3 "),
])
def test_known_phrases(texts, key, phrase):
    assert phrase in texts[key]


def test_no_leftovers(texts):
    for text in texts.values():
        assert "\ufffd" not in text   # what extractors print for a letter they can't read
        assert not re.search(r"^\d+$", text, flags=re.M)   # page numbers
        assert not text.startswith("---")
    assert "Concerning Regulating Labor Relations" not in texts["labour_law", "en"]


def test_eval_notes_are_not_loaded():
    assert not any("notes" in name for name in FILES.values())


def test_normalize():
    assert normalize("إجازةً سنويّة") == "إجازة سنوية"
    assert normalize("ﻗﺮار ﻣﺠﻠﺲ اﻟﻮزراء") == "قرار مجلس الوزراء"


@pytest.mark.parametrize("raw, fixed", [
    ("المادة ( 29 )", "المادة (29)"),
    ("1. ( لصاحب العمل مدة لا تزيد على6 ) ستة أشهر", "1. لصاحب العمل مدة لا تزيد على (6) ستة أشهر"),
    ("لا تقل عن ( 50 %) خمسين بالمائة", "لا تقل عن (50%) خمسين بالمائة"),
    ("الأجر الأساس ي", "الأجر الأساسي"),
    ("القانون رقم (13 ) لسنة2020 بشأن", "القانون رقم (13) لسنة 2020 بشأن"),
    ("3. .يبرم عقد العمل", "3. يبرم عقد العمل."),
])
def test_repair_line(raw, fixed):
    assert _repair_line(raw) == fixed
