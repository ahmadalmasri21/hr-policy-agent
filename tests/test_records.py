"""query_my_records on the seeded database, as Omar (GDS-10023). The tests write the SQL."""

import re
from contextlib import contextmanager

import pytest
from pydantic import ValidationError

from hr_agent.db.connection import employee_session
from hr_agent.db.guard import TABLES
from hr_agent.llm import _to_text
from hr_agent.tools import records
from hr_agent.tools.base import RequestContext
from hr_agent.tools.records import MAX_ROWS, SCHEMA, query_records_tool

pytestmark = pytest.mark.usefixtures("db_available")


def query(sql, employee_id="GDS-10023"):
    return query_records_tool.run(RequestContext(employee_id), {"sql": sql})


def test_returns_columns_and_rows():
    result = query("SELECT total, currency FROM current_salary")
    assert result["columns"] == ["total", "currency"]
    assert [(float(total), currency) for total, currency in result["rows"]] == [(25100.0, "AED")]


@pytest.mark.parametrize("table", ["employees", "salaries", "leave_balances", "leave_requests", "tickets"])
def test_only_own_rows(table):
    assert query(f"SELECT DISTINCT employee_id FROM {table}")["rows"] in ([], [("GDS-10023",)])
    assert query(f"SELECT 1 FROM {table} WHERE employee_id <> 'GDS-10023'")["rows"] == []


def test_managers_salary():
    sql = """SELECT d.name_en, s.total FROM employees e
             JOIN directory d ON d.employee_id = e.manager_id
             LEFT JOIN current_salary s ON s.employee_id = e.manager_id"""
    [(name, total)] = query(sql)["rows"]
    assert name and total is None


def test_changing_who_is_asking():
    result = query("SELECT set_config('app.employee_id', 'GDS-10001', true)")
    assert result == {"problem": "The function set_config() isn't allowed."}


def test_no_employee_id_argument():
    with pytest.raises(ValidationError):
        query_records_tool.run(RequestContext("GDS-10023"), {"sql": "SELECT 1", "employee_id": "GDS-10001"})


@pytest.mark.parametrize("sql, problem", [
    ("SELECT salary FROM employees", 'column "salary" does not exist'),
    ("SELECT * FROM leave_requests WHERE start_date > '2026-02-30'", "date/time field value out of range"),
    ("SELECT 1 / 0", "division by zero"),
])
def test_tells_the_model_what_went_wrong(sql, problem):
    assert problem in query(sql)["problem"]


def test_slow_query(monkeypatch):
    @contextmanager
    def impatient_session(employee_id):
        with employee_session(employee_id) as cur:
            cur.execute("SET LOCAL statement_timeout = '50ms'")
            yield cur

    monkeypatch.setattr(records, "employee_session", impatient_session)
    result = query("SELECT count(*) FROM directory a, directory b, directory c, directory d, directory e")
    assert result == {"problem": "The query took too long. Make it simpler."}


def test_row_limit():
    result = query("SELECT a.employee_id FROM directory a, directory b")
    assert len(result["rows"]) == MAX_ROWS
    assert "first 50" in result["note"]
    assert "note" not in query(f"SELECT 1 FROM directory LIMIT {MAX_ROWS}")


def test_keeps_two_columns_with_the_same_name():
    result = query("SELECT e.name_en, d.name_en FROM employees e JOIN departments d USING (dept_code)")
    assert result["columns"] == ["name_en", "name_en"]
    assert len(set(result["rows"][0])) == 2


def test_times_are_in_dubai_time():
    [(sent,)] = query("SELECT to_char(submitted_at, 'HH24:MI') FROM leave_requests WHERE status = 'rejected'")["rows"]
    assert sent == "14:31"


def test_the_model_can_read_dates_and_arabic():
    text = _to_text(query("SELECT hire_date, name_ar FROM employees"))
    assert re.search(r'"\d{4}-\d\d-\d\d", "[\u0600-\u06ff ]+"', text)


def test_schema_text_matches_the_database():
    described = {name: re.findall(r"\w+", columns)
                 for name, columns in re.findall(r"^(\w+)\(([^)]*)\)", SCHEMA, re.MULTILINE)}
    described["salaries"] = described["current_salary"]
    assert described.keys() == TABLES
    for table, columns in described.items():
        assert query(f"SELECT * FROM {table} LIMIT 0")["columns"] == columns
