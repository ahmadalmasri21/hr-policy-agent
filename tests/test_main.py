"""The confirmation step in the CLI. The agents and the save itself are replaced."""

import pytest

from hr_agent import main as cli
from hr_agent.schemas import Answer, LeaveDraft, LeaveRequest, Receipt, Reply
from hr_agent.tools.actions import ActionError

DRAFT = LeaveDraft(days=3, request=LeaveRequest(
    employee_id="GDS-10023", leave_type="ANNUAL", start_date="2027-01-11", end_date="2027-01-13"))


@pytest.fixture
def saved(monkeypatch):
    calls = []

    def save(ctx, draft):
        calls.append((ctx.employee_id, draft))
        return Receipt(kind="leave_request", reference="LR-2027-00400", status="pending")
    monkeypatch.setattr(cli, "save_draft", save)
    return calls


def run(monkeypatch, typed=None, draft=DRAFT, language="en", flags=()):
    """typed=None means there's nobody at the keyboard."""
    def fake_input(prompt):
        if typed is None:
            raise EOFError
        return typed
    monkeypatch.setattr("builtins.input", fake_input)
    answer = Answer(answer="Here is the draft.", language=language)
    monkeypatch.setattr(cli, "ask", lambda q: Reply(agent="actions", answer=answer, draft=draft))
    return cli.main(["--as", "GDS-10023", *flags, "leave please"])


@pytest.mark.parametrize("typed", ["y", "YES", " yes ", "نعم"])
def test_yes_saves_the_draft_that_was_shown(monkeypatch, saved, capsys, typed):
    assert run(monkeypatch, typed) == 0
    assert saved == [("GDS-10023", DRAFT)]
    out = capsys.readouterr().out
    assert "2027-01-11" in out and "Days: 3" in out
    assert "LR-2027-00400" in out


@pytest.mark.parametrize("typed", ["", "n", "maybe", "yes but change the dates", "لا", None])
def test_anything_else_saves_nothing(monkeypatch, saved, capsys, typed):
    assert run(monkeypatch, typed) == 0
    assert saved == []
    assert "Nothing was submitted" in capsys.readouterr().out


def test_no_draft_no_question(monkeypatch, saved, capsys):
    run(monkeypatch, "yes", draft=None)
    assert saved == []
    assert "Nothing was submitted" not in capsys.readouterr().out


def test_json_never_saves(monkeypatch, saved, capsys):
    run(monkeypatch, "yes", flags=["--json"])
    assert saved == []
    assert Reply.model_validate_json(capsys.readouterr().out).draft == DRAFT


def test_arabic_labels(monkeypatch, saved, capsys):
    run(monkeypatch, "نعم", language="ar")
    out = capsys.readouterr().out
    assert "طلب إجازة" in out and "تم الإرسال" in out


def test_refused_at_save_time(monkeypatch, capsys):
    def save(ctx, draft):
        raise ActionError("These dates overlap LR-2027-00399.")
    monkeypatch.setattr(cli, "save_draft", save)
    assert run(monkeypatch, "yes") == 1
    assert "overlap" in capsys.readouterr().err
