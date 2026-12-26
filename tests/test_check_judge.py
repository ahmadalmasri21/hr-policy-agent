"""The hand-written examples and how they're counted, with a scripted judge."""

import pytest

from evals import check_judge
from evals.cases import load_cases
from evals.judge import Verdict, cited_text
from tests.fakes import final, make_llm

CASES = {c.id: c for c in load_cases()}


@pytest.mark.usefixtures("db_available")
@pytest.mark.parametrize("example", check_judge.EXAMPLES, ids=lambda e: e.name)
def test_examples_cite_real_sections(example):
    shown = cited_text(check_judge.as_reply(example, CASES[example.case]))
    assert bool(shown) == bool(example.cites)


@pytest.mark.parametrize("want, correct, unsupported, ok", [
    ("good", True, [], True),
    ("good", True, ["10 days"], False),
    ("wrong", False, [], True),
    ("wrong", True, [], False),
    ("unsupported", True, ["10 days"], True),
    ("unsupported", True, [], False),
])
def test_agrees(want, correct, unsupported, ok):
    assert check_judge.agrees(want, Verdict(reason="", correct=correct, unsupported=unsupported)) is ok


def test_a_judge_that_likes_everything_is_caught(capsys):
    right = check_judge.check(lambda: make_llm([final(reason="Fine.", correct=True, unsupported=[])])[0])
    assert right == sum(e.want == "good" for e in check_judge.EXAMPLES)
    assert "MISS  wrong        empty" in capsys.readouterr().out
