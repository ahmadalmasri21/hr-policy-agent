"""What the judge is shown, and how its verdict is read. Its judgement needs the real model."""

import pytest

from evals import judge
from evals.cases import Case
from hr_agent.config import get_settings
from hr_agent.schemas import Answer, Chunk, Reply
from tests.fakes import final, make_llm

CASE = Case(id="sick-pay-en", kind="better", question="Is day 19 paid in full?",
            expected="Yes, days 1 to 20 are full pay.", cites=["handbook 4.3"])


@pytest.fixture(autouse=True)
def sections(monkeypatch):
    def get_section(source, section, language):
        if section == "99":
            return None
        return Chunk(source=source, language=language, section=section, title="Sick Leave",
                     text=f"Text of {source} {section}.")
    monkeypatch.setattr(judge, "get_section", get_section)


def reply(*cites):
    citations = [{"source": source, "reference": reference} for source, reference in cites]
    return Reply(agent="policy", answer=Answer(answer="Yes, it is.", language="en", citations=citations))


def ask(graded):
    llm, client = make_llm([final(reason="Same answer.", correct=True, unsupported=[])])
    verdict = judge.judge(CASE, graded, llm)
    return verdict, client.calls[0]["messages"][0]["content"]


def test_judge_sees_the_question_the_answers_and_the_sections():
    verdict, message = ask(reply(("handbook", "Handbook 4.3.1"), ("labour_law", "Art. 31")))
    assert verdict.passed
    for part in (CASE.question, CASE.expected, "Yes, it is.", "Text of handbook 4.3.", "Text of labour_law 31."):
        assert part in message


def test_same_section_is_shown_once():
    text = judge.cited_text(reply(("handbook", "Handbook 4.3.1"), ("handbook", "Handbook 4.3.2")))
    assert text.count("Text of handbook 4.3.") == 1


def test_nothing_to_show():
    assert judge.cited_text(reply()) == ""
    assert judge.cited_text(reply(("hr_database", "leave_balances 2026"), ("labour_law", "Art. 99"))) == ""
    assert "<sections>\nnone\n</sections>" in ask(reply())[1]


@pytest.mark.parametrize("correct, unsupported, passed", [
    (True, [], True),
    (False, [], False),
    (True, ["25 days at half pay"], False),
])
def test_passed(correct, unsupported, passed):
    assert judge.Verdict(reason="", correct=correct, unsupported=unsupported).passed is passed


def test_judge_is_another_model(monkeypatch):
    seen = []
    monkeypatch.setattr(judge, "LLM", lambda settings: seen.append(settings.llm_model))
    judge.judge_llm()
    assert seen == [get_settings().judge_model] != [get_settings().llm_model]
