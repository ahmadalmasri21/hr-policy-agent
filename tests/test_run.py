"""The runner with scripted models. The real one is `python -m evals.run`."""

from types import SimpleNamespace as NS

import pytest

from evals import run
from evals.cases import Case
from evals.score import Check, Score
from evals.judge import Verdict
from hr_agent.schemas import Answer, Reply
from tests.fakes import final, make_llm

HELLO = Case(id="hello-en", kind="small_talk", agent="other", question="Hello", expected="A greeting.")
ROUTE = final(agent="other", language="en", reason="a greeting")
GOOD = final(reason="It greets.", correct=True, unsupported=[])


def result(kind="records", id_="balance-en", rules=True, correct=True, unsupported=(), **extra):
    case = Case(id=id_, kind=kind, agent="hr_data", question="How many days?", expected="8 days.")
    return run.Result(
        case=case, model="m", judge_model="j",
        reply=Reply(agent="hr_data", answer=Answer(answer="8 days.", language="en")),
        score=Score(checks=[Check(name="facts", passed=rules, detail="" if rules else "missing ['8']")]),
        verdict=Verdict(reason="Not the same.", correct=correct, unsupported=list(unsupported)), **extra)


def test_run_case():
    (agent, _), (grader, _) = make_llm([ROUTE]), make_llm([GOOD])
    done = run.run_case(HELLO, agent, grader)
    assert done.passed and done.error is None
    assert done.reply.agent == "other"


def test_an_error_is_kept_apart_from_a_wrong_answer():
    (agent, _), (grader, _) = make_llm([]), make_llm([])
    broken = run.run_case(HELLO, agent, grader)
    assert broken.error.startswith("IndexError") and not broken.passed

    text = run.summary([broken, result()])
    assert "errors 1" in text
    assert "all                     1       1       1       1" in text


@pytest.mark.parametrize("changes, problems", [
    ({}, []),
    ({"rules": False}, ["facts: missing ['8']"]),
    ({"correct": False}, ["judge: Not the same."]),
    ({"unsupported": ["9 days"]}, ["unsupported: 9 days"]),
])
def test_passes_only_with_rules_and_judge(changes, problems):
    r = result(**changes)
    assert r.problems == problems and r.passed is (not problems)


def test_cost_counts_every_call():
    usage = NS(input_tokens=1_000_000, output_tokens=100_000)
    llm, _ = make_llm([NS(**vars(ROUTE) | {"usage": usage}), NS(**vars(ROUTE) | {"usage": usage})])
    llm.settings = llm.settings.model_copy(update={"llm_model": "claude-opus-5-5"})
    for _ in range(2):
        run.supervisor.handle(run.Question(text="Hello", employee_id="GDS-10023"), llm)
    assert run.cost(llm) == pytest.approx(12)   # 2 x ($4 + $2)


def test_results_can_be_read_back(tmp_path, monkeypatch):
    fakes = [make_llm([ROUTE])[0], make_llm([GOOD])[0]]
    monkeypatch.setattr(run, "LLM", lambda settings=None, client=None: next(
        (f for f in fakes if f.client is client), fakes[0]))
    monkeypatch.setattr(run, "judge_llm", lambda: fakes[1])
    monkeypatch.setattr(run, "embed_question", lambda text: None)

    path = tmp_path / "results" / "run.jsonl"
    [done] = run.run_all([HELLO], path, workers=2)
    assert run.read(path) == [done]


def test_answers_show_everything_needed_to_judge_by_hand():
    text = run.answers([result(correct=False)])
    for part in ("FAIL  balance-en", "How many days?", "expected: 8 days.", "cites: nothing", "judge: Not the same."):
        assert part in text


def test_rejudge_keeps_the_reply_and_uses_the_new_expected_answer():
    old = result(correct=False, seconds=9.5)
    case = old.case.model_copy(update={"facts": ["12"]})
    grader, client = make_llm([GOOD])
    new = run.rejudge_case(old, case, grader)
    assert new.reply == old.reply and new.seconds == 9.5
    assert new.verdict.passed and not new.score.passed
    assert len(client.calls) == 1


def test_changes():
    old = [result(id_="a-en", correct=False), result(id_="b-en"), result(id_="c-en")]
    new = [result(id_="a-en"), result(id_="b-en", rules=False)]
    text = run.changes(old, new)
    assert "of the same 2 questions, 1 passed before and 1 pass now" in text
    assert "fixed:  a-en" in text and "broken: b-en" in text


def test_wrong_id_costs_nothing(capsys):
    with pytest.raises(SystemExit):
        run.main(["--id", "helo-en"])
    assert "no such question: helo-en" in capsys.readouterr().err
