"""Runs against the seeded ghaf_hr database (seed 42, as-of 2026-12-15)."""

import psycopg
import pytest
from pydantic import ValidationError

from hr_agent.config import get_settings
from hr_agent.db.connection import employee_session
from hr_agent.tools.base import RequestContext
from hr_agent.tools.leave import leave_balance_tool

pytestmark = pytest.mark.usefixtures("db_available")


def run(who, **args):
    return leave_balance_tool.run(RequestContext(who), args)


def test_known_balance():
    [annual] = run("GDS-10023", year=2026, leave_type="ANNUAL")
    assert annual.available == 8.0
    assert annual.available == annual.entitled + annual.carried_forward - annual.used - annual.pending


def test_both_types_by_default():
    rows = run("GDS-10023", year=2026)
    assert {r.leave_type for r in rows} == {"ANNUAL", "SICK"}


def test_unknown_employee_gets_nothing():
    result = run("GDS-19871", year=2026)
    assert result["balances"] == []


def test_model_cannot_pass_employee_id():
    with pytest.raises(ValidationError):
        run("GDS-10023", year=2026, employee_id="GDS-10001")


def test_rls_only_own_rows():
    with employee_session("GDS-10023") as cur:
        cur.execute("SELECT DISTINCT employee_id FROM leave_balances")
        assert [r["employee_id"] for r in cur.fetchall()] == ["GDS-10023"]
        cur.execute("SELECT count(*) AS n FROM salaries WHERE employee_id = 'GDS-10001'")
        assert cur.fetchone()["n"] == 0


def test_no_employee_set_means_no_rows():
    with psycopg.connect(get_settings().agent_database_url) as conn:
        assert conn.execute("SELECT count(*) FROM leave_balances").fetchone()[0] == 0


def test_setting_does_not_leak_past_transaction():
    with psycopg.connect(get_settings().agent_database_url) as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.employee_id', 'GDS-10023', true)")
        assert conn.execute("SELECT count(*) FROM leave_balances").fetchone()[0] == 0


def test_agent_role_is_read_only():
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        with employee_session("GDS-10023") as cur:
            cur.execute("DELETE FROM leave_balances")
