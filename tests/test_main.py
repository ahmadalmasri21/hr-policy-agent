"""The CLI: confirming a draft, and choosing between a question and a PDF. Agents and save are replaced."""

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


def test_refused_at_save_time_in_arabic(monkeypatch, capsys):
    def save(ctx, draft):
        raise ActionError("These dates overlap LR-2027-00399.", "تتداخل هذه التواريخ مع الطلب LR-2027-00399.")
    monkeypatch.setattr(cli, "save_draft", save)
    assert run(monkeypatch, "نعم", language="ar") == 1
    assert "تتداخل" in capsys.readouterr().err


@pytest.fixture
def uploads(monkeypatch):
    calls = []

    def read(pdf, employee_id, language):
        calls.append((pdf, employee_id, language))
        request = DRAFT.request.model_copy(update={"document_ref": "AWM-2026-031877"})
        return Reply(agent="document", answer=Answer(answer="ok", language=language),
                     draft=DRAFT.model_copy(update={"request": request}))
    monkeypatch.setattr(cli, "read_certificate", read)
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    return calls


def test_pdf_is_read_shown_and_saved(uploads, saved, capsys, tmp_path):
    path = tmp_path / "certificate.pdf"
    path.write_bytes(b"%PDF")
    assert cli.main(["--as", "GDS-10023", "--pdf", str(path), "--lang", "ar"]) == 0
    assert uploads == [(b"%PDF", "GDS-10023", "ar")]
    assert "رقم الشهادة: AWM-2026-031877" in capsys.readouterr().out
    assert saved[0][1].request.document_ref == "AWM-2026-031877"


@pytest.mark.parametrize("args, message", [
    ([], "one of the two"),
    (["--pdf", "x.pdf", "a question"], "one of the two"),
    (["--pdf", "/no/such/file.pdf"], "can't read"),
    (["--pdf", "x.pdf", "--as", "10023"], "should match pattern"),
])
def test_bad_arguments(uploads, capsys, args, message):
    with pytest.raises(SystemExit):
        cli.main(["--as", "GDS-10023", *args])
    assert message in capsys.readouterr().err
    assert uploads == []
