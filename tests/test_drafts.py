"""Keeping and confirming drafts, against the seeded database. Every test is rolled back."""

from contextlib import contextmanager
from datetime import date, timedelta
from uuid import uuid4

import psycopg
import pytest

from hr_agent.api import drafts
from hr_agent.api.drafts import DraftNotFound
from hr_agent.db.connection import actions_session, employee_session
from hr_agent.schemas import LeaveDraft, LeaveRequest, TicketDraft, TicketRequest
from hr_agent.tools import actions
from hr_agent.tools.actions import ActionError
from hr_agent.tools.base import RequestContext

pytestmark = pytest.mark.usefixtures("db_available")

OMAR = RequestContext("GDS-10023")
OTHER = RequestContext("GDS-10033")

LEAVE = LeaveDraft(days=2, request=LeaveRequest(
    employee_id="GDS-10023", leave_type="ANNUAL", start_date="2026-12-28", end_date="2026-12-29"))
TICKET = TicketDraft(request=TicketRequest(
    employee_id="GDS-10023", category="documents", subject="شهادة راتب", description="أحتاج شهادة راتب للبنك"))


@pytest.fixture(autouse=True)
def cur(monkeypatch):
    """One transaction for the whole test. Each session is a step inside it."""
    monkeypatch.setattr(actions, "_today", lambda: date(2026, 12, 15))
    with actions_session(OMAR.employee_id) as cur:
        @contextmanager
        def session(employee_id):
            with cur.connection.transaction():
                cur.execute("SELECT set_config('app.employee_id', %s, true)", (employee_id,))
                yield cur
        monkeypatch.setattr(drafts, "actions_session", session)
        yield cur
        raise psycopg.Rollback


def count(cur, table):
    cur.execute(f"SELECT count(*) AS n FROM {table}")
    return cur.fetchone()["n"]


@pytest.mark.parametrize("draft, table, prefix", [
    (LEAVE, "leave_requests", "LR-"),
    (TICKET, "tickets", "HRT-"),
], ids=["leave", "ticket"])
def test_nothing_is_submitted_before_the_yes(cur, draft, table, prefix):
    before = count(cur, table)
    draft_id = drafts.add(OMAR, draft)
    assert count(cur, table) == before
    assert drafts.confirm(OMAR, draft_id).reference.startswith(prefix)
    assert count(cur, table) == before + 1


def test_arabic_text_is_kept(cur):
    receipt = drafts.confirm(OMAR, drafts.add(OMAR, TICKET))
    cur.execute("SELECT subject FROM tickets WHERE ticket_id = %s", (receipt.reference,))
    assert cur.fetchone()["subject"] == "شهادة راتب"


def test_confirming_twice_submits_once(cur):
    draft_id = drafts.add(OMAR, TICKET)
    first = drafts.confirm(OMAR, draft_id)
    after_first = count(cur, "tickets")
    assert drafts.confirm(OMAR, draft_id) == first
    assert count(cur, "tickets") == after_first


def test_someone_elses_draft():
    draft_id = drafts.add(OMAR, LEAVE)
    with pytest.raises(DraftNotFound):
        drafts.confirm(OTHER, draft_id)
    assert drafts.confirm(OMAR, draft_id)


def test_unknown_id():
    with pytest.raises(DraftNotFound):
        drafts.confirm(OMAR, uuid4())


def test_expired(cur, monkeypatch):
    draft_id = drafts.add(OMAR, TICKET)
    before = count(cur, "tickets")
    monkeypatch.setattr(drafts, "LIFETIME", timedelta(seconds=-1))
    with pytest.raises(ActionError, match="expired"):
        drafts.confirm(OMAR, draft_id)
    assert count(cur, "tickets") == before


def test_receipt_is_still_there_after_it_expires(monkeypatch):
    draft_id = drafts.add(OMAR, TICKET)
    receipt = drafts.confirm(OMAR, draft_id)
    monkeypatch.setattr(drafts, "LIFETIME", timedelta(seconds=-1))
    assert drafts.confirm(OMAR, draft_id) == receipt


def test_refused_draft_stays_unconfirmed(cur):
    first, second = drafts.add(OMAR, LEAVE), drafts.add(OMAR, LEAVE)
    drafts.confirm(OMAR, first)
    with pytest.raises(ActionError, match="overlap"):
        drafts.confirm(OMAR, second)
    cur.execute("SELECT receipt FROM app.drafts WHERE draft_id = %s", (second,))
    assert cur.fetchone()["receipt"] is None


def test_the_shown_draft_cannot_be_changed(cur):
    draft_id = drafts.add(OMAR, LEAVE)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with cur.connection.transaction():
            cur.execute("UPDATE app.drafts SET draft = '{}' WHERE draft_id = %s", (draft_id,))


def test_the_question_agents_cannot_read_drafts():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with employee_session("GDS-10023") as cur:
            cur.execute("SELECT * FROM app.drafts")
