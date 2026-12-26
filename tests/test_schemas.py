"""The shapes with something worth checking: Chunk's reference and what Certificate accepts."""

import json
from datetime import date

import pytest
from pydantic import ValidationError

from hr_agent.config import ROOT
from hr_agent.schemas import Certificate, Chunk, SearchHit

SAMPLES = json.loads((ROOT / "data/raw/samples/ground_truth.json").read_text(encoding="utf-8"))["documents"]


def chunk(**changes):
    fields = {"source": "handbook", "language": "en", "section": "4.3", "title": "Sick Leave", "text": "90 days"}
    return fields | changes


@pytest.mark.parametrize("source, section, reference", [
    ("handbook", "4.3", "Handbook 4.3"),
    ("handbook", "Appendix A", "Handbook Appendix A"),
    ("labour_law", "29", "Art. 29"),
    ("executive_regulation", "19", "Art. 19"),
])
def test_reference(source, section, reference):
    assert Chunk(**chunk(source=source, section=section)).reference == reference


@pytest.mark.parametrize("bad", [{"source": "hr_database"}, {"text": "  "}, {"part": 0}])
def test_rejects(bad):
    with pytest.raises(ValidationError):
        Chunk(**chunk(**bad))


def test_hit_is_a_chunk_with_a_score():
    hit = SearchHit(**chunk(), score=0.82)
    assert hit.reference == "Handbook 4.3"


def sample(doc_id):
    doc = next(d for d in SAMPLES if d["doc_id"] == doc_id)
    return {"doc_type": doc["doc_type"], "signed_or_stamped": True, **doc["fields"]}


@pytest.mark.parametrize("doc_id", [d["doc_id"] for d in SAMPLES])
def test_certificate_holds_every_sample(doc_id):
    fields = sample(doc_id)
    assert Certificate(**fields).model_dump(mode="json") == fields


def test_certificate_keeps_mistakes():
    assert Certificate(**sample("SL-004")).start_date is None
    assert Certificate(**sample("SL-006")).employee_id == "GDS-1O058"   # letter O
    backwards = Certificate(**sample("SL-005"))
    assert backwards.end_date < backwards.start_date == date(2026, 5, 10)


def test_certificate_wants_null_not_silence():
    fields = sample("SL-001")
    del fields["start_date"]
    with pytest.raises(ValidationError, match="start_date"):
        Certificate(**fields)


def test_certificate_has_no_place_for_the_diagnosis():
    assert not {"remarks", "diagnosis"} & set(Certificate.model_fields)
