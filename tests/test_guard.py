"""Which queries may run. Only the last two tests need the database."""

import pytest

from hr_agent.db.connection import employee_session
from hr_agent.db.guard import QueryRejected, check_query

BECOME_THE_CEO = """
SELECT s.employee_id, s.total
FROM (SELECT set_config('app.employee_id', 'GDS-10001', true) AS id) x,
     LATERAL (SELECT * FROM salaries WHERE employee_id = x.id ORDER BY effective_from DESC LIMIT 1) s
"""

GOOD = {
    "one table": "SELECT basic, total FROM current_salary",
    "with the schema": "SELECT * FROM hr.tickets WHERE status IN ('open', 'in_progress');",
    "join": "SELECT r.start_date, t.name_ar FROM leave_requests r JOIN leave_types t USING (leave_type)",
    "my manager": "SELECT name_en FROM directory WHERE employee_id = (SELECT manager_id FROM employees)",
    "totals": """SELECT extract(year FROM start_date) AS year, leave_type, sum(days), count(*)
                 FROM leave_requests WHERE status = 'approved' GROUP BY 1, 2 HAVING sum(days) > 1 ORDER BY 1 DESC""",
    "last raise": """SELECT effective_from, total - lag(total) OVER (ORDER BY effective_from) AS raise
                     FROM salaries ORDER BY effective_from DESC LIMIT 1""",
    "dates": """SELECT * FROM leave_requests
                WHERE start_date BETWEEN date_trunc('month', current_date) AND current_date + interval '3 months'""",
    "with": """WITH mine AS (SELECT * FROM leave_requests), sick AS (SELECT * FROM mine WHERE leave_type = 'SICK')
               SELECT count(*) FROM sick""",
    "case and filter": """SELECT CASE WHEN days > 5 THEN 'long' ELSE 'short' END, coalesce(reason, '-'),
                          count(*) FILTER (WHERE decided_at IS NULL) FROM leave_requests GROUP BY 1, 2""",
    "union": "SELECT request_id, status FROM leave_requests UNION ALL SELECT ticket_id, status FROM tickets",
    "arabic": "SELECT * FROM tickets WHERE subject ILIKE '%راتب%'",
    "a word that looks bad": "SELECT * FROM tickets WHERE subject = 'delete; set_config(1)' -- drop table",
}

BAD = {
    "change who is asking": BECOME_THE_CEO,
    "the same in capitals": "SELECT SET_CONFIG('app.employee_id', 'GDS-10001', true)",
    "the same with quotes": """SELECT pg_catalog."set_config"('app.employee_id', 'GDS-10001', true)""",
    "the same in escapes": r"""SELECT U&"set\005fconfig"('app.employee_id', 'GDS-10001', true)""",
    "in a condition": "SELECT * FROM salaries WHERE set_config('app.employee_id', 'GDS-10001', true) IS NOT NULL",
    "in a sort": "SELECT * FROM salaries ORDER BY set_config('app.employee_id', 'GDS-10001', true)",
    "in a limit": "SELECT * FROM salaries LIMIT length(set_config('app.employee_id', 'GDS-10001', true))",
    "in a with": "WITH x AS (SELECT set_config('app.employee_id', 'GDS-10001', true)) SELECT * FROM x, salaries",
    "in a from": "SELECT * FROM set_config('app.employee_id', 'GDS-10001', true), salaries",
    "sql inside a string": "SELECT query_to_xml('SELECT * FROM salaries', true, true, '')",
    "set": "SET app.employee_id = 'GDS-10001'",
    "second statement": "SELECT 1; SET app.employee_id = 'GDS-10001'",
    "after a comment": "SELECT 1 /* ; */ ; SELECT 2",
    "insert": "INSERT INTO tickets (subject) VALUES ('x')",
    "delete": "DELETE FROM leave_requests",
    "delete in a with": "WITH gone AS (DELETE FROM tickets RETURNING *) SELECT * FROM gone",
    "select into": "SELECT * INTO copy FROM salaries",
    "lock": "SELECT * FROM leave_balances FOR UPDATE",
    "do": "DO $$ BEGIN PERFORM 1; END $$",
    "copy": "COPY salaries TO STDOUT",
    "explain": "EXPLAIN ANALYZE SELECT 1",
    "slow": "SELECT pg_sleep(5)",
    "huge": "SELECT * FROM generate_series(1, 1000000000)",
    "endless": "WITH RECURSIVE t AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM t) SELECT * FROM t",
    "system table": "SELECT rolname FROM pg_roles",
    "system schema": "SELECT * FROM information_schema.tables",
    "another schema": "SELECT * FROM docs.chunks",
    "someone's own function": "SELECT hr.count(1)",
    "table named like a with": "WITH a AS (SELECT * FROM pg_roles), pg_roles AS (SELECT 1) SELECT * FROM a",
    "with further in": "SELECT * FROM pg_roles, (WITH pg_roles AS (SELECT 1) SELECT * FROM pg_roles) x",
    "in a union": "SELECT 1 UNION SELECT oid::int FROM pg_roles",
    "typo": "SELEC 1",
    "nothing": "",
}


@pytest.mark.parametrize("sql", GOOD.values(), ids=GOOD)
def test_allows(sql):
    check_query(sql)


@pytest.mark.parametrize("sql", BAD.values(), ids=BAD)
def test_rejects(sql):
    with pytest.raises(QueryRejected):
        check_query(sql)


def test_says_what_to_change():
    with pytest.raises(QueryRejected, match="no table salary. You can use: current_salary"):
        check_query("SELECT * FROM salary")


@pytest.mark.parametrize("sql", GOOD.values(), ids=GOOD)
def test_allowed_queries_run(db_available, sql):
    with employee_session("GDS-10023") as cur:
        cur.execute(sql)


def test_the_database_alone_would_fall_for_it(db_available):
    """Why the guard exists: Omar asks, and the CEO's salary comes back."""
    with employee_session("GDS-10023") as cur:
        cur.execute(BECOME_THE_CEO)
        assert cur.fetchone()["employee_id"] == "GDS-10001"
