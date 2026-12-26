"""Drafting and saving, against the seeded database (seed 42, as-of 2026-12-15).

GDS-10023 has 8 annual days left in 2026 and pending leave on 21-24 December.
"""

from contextlib import contextmanager
from datetime import date

import psycopg
import pytest
from pydantic import ValidationError

from hr_agent.db.connection import actions_session, employee_session
from hr_agent.schemas import LeaveDraft, LeaveRequest, TicketDraft
from hr_agent.tools import actions
from hr_agent.tools.actions import ActionError, prepare_tools, save_draft, working_days
from hr_agent.tools.base import RequestContext

pytestmark = pytest.mark.usefixtures("db_available")

OMAR = RequestContext("GDS-10023")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(actions, "_today", lambda: date(2026, 12, 15))


@pytest.fixture
def rolled_back(monkeypatch):
    """save_draft runs for real, then its transaction is undone."""
    @contextmanager
    def session(employee_id):
        with actions_session(employee_id) as cur:
            yield cur
            raise psycopg.Rollback
    monkeypatch.setattr(actions, "actions_session", session)


def prepare(name, **args):
    drafts = []
    tool = {t.name: t for t in prepare_tools(drafts)}[name]
    return tool.run(OMAR, args), drafts


def leave(start, end, leave_type="ANNUAL", **extra):
    return prepare("prepare_leave_request", leave_type=leave_type, start_date=start, end_date=end, **extra)


def count(table):
    with employee_session(OMAR.employee_id) as cur:
        cur.execute(f"SELECT count(*) AS n FROM {table}")
        return cur.fetchone()["n"]


def test_working_days():
    assert working_days(date(2026, 12, 18), date(2026, 12, 21)) == 2   # Fri to Mon
    assert working_days(date(2026, 12, 19), date(2026, 12, 20)) == 0


def test_prepare_leave_saves_nothing():
    before = count("leave_requests")
    result, [draft] = leave("2026-12-28", "2026-12-30")
    assert result["prepared"] and result["days"] == 3
    assert isinstance(draft, LeaveDraft) and draft.request.employee_id == "GDS-10023"
    assert count("leave_requests") == before


def test_weekends_only_count_for_some_types():
    annual, _ = leave("2026-12-25", "2026-12-28")
    sick, _ = leave("2026-12-25", "2026-12-28", "SICK")
    assert (annual["days"], sick["days"]) == (2, 4)


def test_short_notice_is_a_note_not_a_refusal():
    result, drafts = leave("2026-12-17", "2026-12-17")
    assert drafts and "Short notice" in result["notes"][0]


@pytest.mark.parametrize("start, end, problem", [
    ("2026-12-01", "2026-12-02", "in the past"),
    ("2026-12-19", "2026-12-20", "weekend"),
    ("2026-12-24", "2026-12-28", "overlap LR-"),
    ("2026-12-31", "2027-01-04", "one request per year"),
])
def test_refused(start, end, problem):
    result, drafts = leave(start, end)
    assert problem in result["problem"]
    assert drafts == []


def test_not_enough_days(monkeypatch):
    monkeypatch.setattr(actions, "OVERLAP_SQL", "SELECT 1 WHERE %(start)s::date > %(end)s::date")
    result, drafts = leave("2026-12-16", "2026-12-31")
    assert "8.0 are available" in result["problem"] and drafts == []


def test_model_cannot_pick_the_employee():
    with pytest.raises(ValidationError):
        leave("2026-12-28", "2026-12-28", employee_id="GDS-10001")


def test_new_draft_replaces_the_old_one():
    drafts = []
    tool = prepare_tools(drafts)[1]
    for subject in ("first", "second"):
        tool.run(OMAR, {"category": "visa", "subject": subject, "description": "d"})
    assert [d.request.subject for d in drafts] == ["second"]


def test_refused_request_clears_the_old_draft():
    drafts = []
    tool = prepare_tools(drafts)[0]
    tool.run(OMAR, {"leave_type": "ANNUAL", "start_date": "2026-12-28", "end_date": "2026-12-30"})
    assert len(drafts) == 1
    tool.run(OMAR, {"leave_type": "ANNUAL", "start_date": "2026-12-19", "end_date": "2026-12-20"})
    assert drafts == []


def test_save_leave(rolled_back):
    _, [draft] = leave("2026-12-28", "2026-12-30")
    receipt = save_draft(OMAR, draft)
    assert receipt.reference.startswith("LR-") and receipt.status == "pending"


def test_save_ticket(rolled_back):
    _, [draft] = prepare("prepare_ticket", category="documents", subject="شهادة راتب", description="أحتاج شهادة راتب للبنك")
    assert isinstance(draft, TicketDraft)
    receipt = save_draft(OMAR, draft)
    assert receipt.reference.startswith("HRT-") and receipt.status == "open"


def test_save_checks_again(rolled_back):
    _, [draft] = leave("2026-12-28", "2026-12-30")
    changed = draft.model_copy(update={"days": 1})
    with pytest.raises(ActionError, match="days has changed"):
        save_draft(OMAR, changed)


def test_cannot_save_someone_elses_draft():
    _, [draft] = leave("2026-12-28", "2026-12-30")
    with pytest.raises(ActionError, match="another employee"):
        save_draft(RequestContext("GDS-10001"), draft)


def test_problem_in_both_languages():
    request = LeaveRequest(employee_id="GDS-10023", leave_type="SICK", start_date="2026-12-23", end_date="2026-12-23")
    with pytest.raises(ActionError, match="overlap LR-") as e:
        actions.draft_leave(OMAR, request)
    assert "تتداخل" in e.value.text["ar"] and "LR-" in e.value.text["ar"]
