"""The model is replaced by one that records its input, apart from the tests marked `model`."""

import numpy as np
import pytest

from hr_agent.config import get_settings
from hr_agent.rag import embed
from hr_agent.schemas import Chunk

SICK_LEAVE = Chunk(source="handbook", language="en", section="4.3", title="Sick Leave",
                   text="Employees are entitled to 90 days of sick leave per year.")
TRAVEL = Chunk(source="handbook", language="en", section="6.4", title="Hotels",
               text="Hotels are booked through the travel desk.")


class FakeModel:
    def __init__(self, dim):
        self.dim = dim
        self.seen = []

    def embed(self, texts, batch_size):
        self.seen += texts
        for _ in texts:
            yield np.full(self.dim, 2.0)


@pytest.fixture
def fake(monkeypatch):
    model = FakeModel(get_settings().embedding_dim)
    monkeypatch.setattr(embed, "_model", lambda: model)
    return model


def test_questions_and_documents_get_their_own_instruction(fake):
    embed.embed_question("How many sick days?")
    embed.embed_chunks([SICK_LEAVE])
    assert fake.seen == [
        "task: search result | query: How many sick days?",
        f"title: Sick Leave | text: {SICK_LEAVE.text}",
    ]


def test_chunk_without_a_title(fake):
    embed.embed_chunks([SICK_LEAVE.model_copy(update={"title": ""})])
    assert fake.seen[0].startswith("title: none | ")


def test_question_is_normalized_like_the_documents(fake):
    embed.embed_question("كم يوم إجازةً سنويّة؟")
    assert fake.seen[0].endswith("كم يوم إجازة سنوية؟")


def test_vectors_have_length_one(fake):
    assert np.linalg.norm(embed.embed_question("hi")) == pytest.approx(1)


def test_wrong_size_is_an_error(fake):
    fake.dim = 384
    with pytest.raises(ValueError, match="384"):
        embed.embed_question("hi")


@pytest.mark.model
@pytest.mark.parametrize("question", ["I am ill, do I still get paid?", "أنا مريض، هل يدفع راتبي؟"])
def test_real_model_finds_the_right_text_in_both_languages(question):
    sick, travel = embed.embed_chunks([SICK_LEAVE, TRAVEL])
    q = embed.embed_question(question)
    assert q @ sick > q @ travel
