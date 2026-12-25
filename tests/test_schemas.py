"""Chunk is the only shape here with logic of its own."""

import pytest
from pydantic import ValidationError

from hr_agent.schemas import Chunk, SearchHit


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
