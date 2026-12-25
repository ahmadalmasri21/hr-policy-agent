"""What ghaf_actions can and can't do. Nothing is kept: every test rolls back."""

from contextlib import contextmanager

import psycopg
import pytest

from hr_agent.db.connection import actions_session

pytestmark = pytest.mark.usefixtures("db_available")

INSERT = """
INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, status, submitted_at, source)
VALUES (%(employee_id)s, 'ANNUAL', '2026-12-28', '2026-12-29', %(days)s, %(status)s, now(), 'agent')
RETURNING request_id
"""


@contextmanager
def trial(employee_id="GDS-10023"):
    """actions_session that never commits, even when the check under test lets something through."""
    with actions_session(employee_id) as cur:
        yield cur
        raise psycopg.Rollback


def insert(cur, employee_id="GDS-10023", days=2, status="pending"):
    cur.execute(INSERT, {"employee_id": employee_id, "days": days, "status": status})
    return cur.fetchone()["request_id"]


def pending_days(cur):
    cur.execute("SELECT pending FROM leave_balances WHERE year = 2026 AND leave_type = 'ANNUAL'")
    return cur.fetchone()["pending"]


def test_insert_gets_a_number_and_reserves_days():
    with trial() as cur:
        before = pending_days(cur)
        assert insert(cur).startswith("LR-")
        assert pending_days(cur) == before + 2


def test_error_rolls_everything_back():
    with actions_session("GDS-10023") as cur:
        before = pending_days(cur)
    with pytest.raises(RuntimeError):
        with actions_session("GDS-10023") as cur:
            insert(cur)
            raise RuntimeError("something broke after the insert")
    with actions_session("GDS-10023") as cur:
        assert pending_days(cur) == before


def test_cannot_overdraw():
    with pytest.raises(psycopg.errors.CheckViolation, match="not enough ANNUAL days"):
        with trial() as cur:
            insert(cur, days=60)


def test_cannot_insert_for_someone_else():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with trial() as cur:
            insert(cur, employee_id="GDS-10001")


def test_cannot_approve_own_request():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with trial() as cur:
            insert(cur, status="approved")


@pytest.mark.parametrize("sql", [
    "UPDATE leave_balances SET pending = 0",
    "DELETE FROM leave_requests",
    "SELECT * FROM salaries",
])
def test_no_other_access(sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with trial() as cur:
            cur.execute(sql)
