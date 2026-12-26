"""The document agent on the sample PDFs, with a scripted model that reads them perfectly."""

import io
import json
from datetime import date
from typing import get_args

import pytest
from pypdf import PdfWriter

from hr_agent.agents import document
from hr_agent.agents.document_texts import PROBLEMS, TEXT, UNREADABLE
from hr_agent.config import ROOT
from hr_agent.db.connection import employee_session
from hr_agent.schemas import Certificate, LeaveDraft
from hr_agent.tools import actions
from hr_agent.tools.certificates import Problem
from tests.fakes import final, make_llm

SAMPLES = ROOT / "data/raw/samples"
DOCS = {
    d["doc_id"]: d
    for d in json.loads((SAMPLES / "ground_truth.json").read_text(encoding="utf-8"))["documents"]
}
UPLOADED_BY = {"SL-006": "GDS-10058", "SL-007": "GDS-10023"}

needs_db = pytest.mark.usefixtures("db_available", "no_overlap")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(document, "_today", lambda: date(2026, 3, 6))


@pytest.fixture
def no_overlap(monkeypatch):
    """A sample that was really submitted from the command line shouldn't fail these tests."""
    monkeypatch.setattr(actions, "OVERLAP_SQL", "SELECT 1 WHERE %(start)s::date > %(end)s::date")


def saved_requests():
    with employee_session("GDS-10023") as cur:
        cur.execute("SELECT count(*) AS n FROM leave_requests")
        return cur.fetchone()["n"]


def upload(doc_id="SL-001", language="en", employee_id=None, **changes):
    doc = DOCS[doc_id]
    fields = {"doc_type": doc["doc_type"], "signed_or_stamped": True, **doc["fields"], **changes}
    llm, client = make_llm([final(**fields)])
    who = employee_id or UPLOADED_BY.get(doc_id, doc["fields"]["employee_id"])
    return document.run((SAMPLES / "pdfs" / doc["file"]).read_bytes(), who, language, llm), client


def pdf_with(pages, password=None):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(100, 100)
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@needs_db
@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("doc_id", DOCS)
def test_samples(doc_id, language):
    reply, _ = upload(doc_id, language)
    doc = DOCS[doc_id]
    assert reply.agent == "document" and reply.answer.language == language
    assert (reply.draft is not None) == doc["expected_valid"]
    assert reply.answer.answer.count("\n- ") == len(doc["expected_errors"])


@needs_db
def test_draft_is_filled_from_the_certificate_and_not_saved():
    before = saved_requests()
    reply, _ = upload()
    assert isinstance(reply.draft, LeaveDraft) and reply.draft.days == 3
    request = reply.draft.request
    assert (request.employee_id, request.leave_type) == ("GDS-10023", "SICK")
    assert (request.start_date, request.end_date) == (date(2026, 3, 2), date(2026, 3, 4))
    assert request.document_ref == "AWM-2026-031877"
    assert request.reason is None
    assert saved_requests() == before


@needs_db
def test_end_date_comes_from_the_days():
    assert upload(end_date=None)[0].draft.request.end_date == date(2026, 3, 4)


@needs_db
def test_maternity():
    draft = upload("ML-003")[0].draft
    assert (draft.request.leave_type, draft.days) == ("MATERNITY", 60)


@needs_db
def test_refusal_says_what_is_printed():
    reply, _ = upload("SL-006")
    assert "GDS-1O058" in reply.answer.answer
    assert [c.reference for c in reply.answer.citations] == ["Handbook 4.3.5"]


@needs_db
@pytest.mark.parametrize("today, late", [(date(2026, 3, 9), False), (date(2026, 3, 10), True)])
def test_late_upload_is_only_a_note(monkeypatch, today, late):
    # leave ends on Wednesday the 4th: back on Thursday, two working days later is Monday the 9th
    monkeypatch.setattr(document, "_today", lambda: today)
    reply, _ = upload()
    assert reply.draft is not None
    assert (TEXT["en"]["late"] in reply.answer.answer) is late


@needs_db
@pytest.mark.parametrize("language, words", [("en", "crosses into a new year"), ("ar", "الممتدة بين سنتين")])
def test_leave_that_cannot_be_booked(language, words):
    reply, _ = upload(language=language, start_date="2026-12-31", end_date="2027-01-01", days=2)
    assert reply.draft is None and words in reply.answer.answer


@pytest.mark.parametrize("pdf, reason", [
    (b"", "not_a_pdf"),
    (b"just some text", "not_a_pdf"),
    (pdf_with(pages=4), "too_long"),
    (pdf_with(pages=1, password="secret"), "locked"),
    (b"%PDF" + b"0" * document.MAX_BYTES, "too_big"),
], ids=["empty", "text", "long", "locked", "big"])
def test_bad_files_never_reach_the_model(pdf, reason):
    llm, client = make_llm([])
    reply = document.run(pdf, "GDS-10023", "en", llm)
    assert reply.answer.answer == UNREADABLE["en"][reason]
    assert reply.draft is None and client.calls == []


def test_model_gets_the_pdf_and_no_tools():
    _, client = upload(doc_type="other")
    [call] = client.calls
    assert "tools" not in call
    assert call["messages"][0]["content"][0]["type"] == "document"


@pytest.mark.parametrize("language", ["en", "ar"])
def test_every_problem_has_a_sentence(language):
    assert set(PROBLEMS[language]) == set(get_args(Problem))
    known = dict.fromkeys(Certificate.model_fields, "x")
    for sentence in PROBLEMS[language].values():
        sentence.format(**known)


def test_both_languages_say_the_same_things():
    for texts in (UNREADABLE, TEXT):
        assert texts["en"].keys() == texts["ar"].keys()
