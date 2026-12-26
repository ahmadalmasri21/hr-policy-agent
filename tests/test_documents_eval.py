"""The scoring of the document agent, with made-up readings. The real run is `python -m evals.documents`."""

import pytest

from evals import documents
from hr_agent.schemas import Certificate
from tests.fakes import final, make_llm

DOCS = documents.load_samples()


def fields(doc_id, **changes):
    return {"doc_type": DOCS[doc_id]["doc_type"], "signed_or_stamped": True, **DOCS[doc_id]["fields"], **changes}


def reading(doc_id, **changes):
    return documents.Reading(doc_id=doc_id, model="m", cert=Certificate(**fields(doc_id, **changes)))


def score(doc_id, **changes):
    return documents.score(DOCS[doc_id], reading(doc_id, **changes).cert)


@pytest.mark.usefixtures("db_available")
@pytest.mark.parametrize("doc_id", DOCS)
def test_a_perfect_reading_scores_full_marks(doc_id):
    s = score(doc_id)
    assert s.right and s.wrong == {}


@pytest.mark.usefixtures("db_available")
def test_a_corrected_mistake_is_the_worst_result():
    s = score("SL-006", employee_id="GDS-10058")   # O read as 0
    assert s.accepted_by_mistake and not s.right
    assert list(s.wrong) == ["employee_id"]


@pytest.mark.usefixtures("db_available")
def test_refused_by_mistake():
    s = score("SL-001", days=8)
    assert s.refused_by_mistake and s.problems == ["days_mismatch"]


@pytest.mark.usefixtures("db_available")
def test_a_wrong_field_can_leave_the_decision_right():
    s = score("SL-001", doctor_name="Dr. Samir Joshi")
    assert s.right and list(s.wrong) == ["doctor_name"]


@pytest.mark.usefixtures("db_available")
def test_right_refusal_for_the_wrong_reason():
    s = score("SL-009", days=3, signed_or_stamped=False)
    assert not s.right and not s.accepted_by_mistake and not s.refused_by_mistake


@pytest.mark.usefixtures("db_available")
def test_spacing_is_not_an_error():
    assert score("SL-002", patient_name="فاطمة  سعيد المزروعيّ").wrong == {}


@pytest.mark.usefixtures("db_available")
def test_report():
    broken = documents.Reading(doc_id="SL-003", model="m", error="LLMError: no")
    text = documents.report([reading("SL-001"), reading("SL-006", employee_id="GDS-10058"), broken], DOCS)
    assert "right decisions      1 of 2" in text
    assert "accepted by mistake  1" in text
    assert "right fields         25 of 26" in text
    assert "employee_id: read 'GDS-10058', printed 'GDS-1O058'" in text
    assert "errors 1" in text


def test_read_sample_uses_the_agents_prompt():
    llm, client = make_llm([final(**fields("SL-001"))])
    r = documents.read_sample(DOCS["SL-001"], llm)
    assert r.error is None and r.cert.employee_id == "GDS-10023"
    assert "Don't correct mistakes" in client.calls[0]["system"]


def test_a_failed_reading_is_kept():
    llm, _ = make_llm([])
    assert documents.read_sample(DOCS["SL-001"], llm).error.startswith("IndexError")
