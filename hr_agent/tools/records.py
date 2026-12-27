"""query_my_records: the model writes a SELECT, and gets the rows or the reason it can't have them.

Two things stand between the query and the data: check_query() refuses anything that isn't a
plain SELECT on the hr tables, and the database only returns the employee's own rows.
"""

import psycopg
from psycopg.rows import tuple_row
from pydantic import BaseModel, ConfigDict, Field

from hr_agent.db.connection import employee_session
from hr_agent.db.guard import QueryRejected, check_query
from hr_agent.tools.base import RequestContext, Tool

MAX_ROWS = 50

# What the model knows about the database. Written by hand instead of read from it, because
# the notes matter as much as the column names. test_records.py compares it with the real tables.
SCHEMA = """\
employees(employee_id, name_en, name_ar, email, phone, gender, nationality, date_of_birth,
  dept_code, job_title_en, job_title_ar, grade, manager_id, work_location, hire_date,
  probation_end, status, end_date)
  Only the employee's own row.
current_salary(salary_id, employee_id, effective_from, basic, housing, transport,
  other_allowance, total, currency, change_reason)
  Today's monthly package, one row.
salaries(same columns as current_salary)
  Every package so far, one row per change. change_reason: joining, annual_increment, promotion.
leave_balances(employee_id, year, leave_type, entitled, carried_forward, used, pending, available)
  In days. Only ANNUAL and SICK.
leave_requests(request_id, employee_id, leave_type, start_date, end_date, days, status, reason,
  approver_id, submitted_at, decided_at, document_ref, source)
  status: pending, approved, rejected, cancelled.
leave_types(leave_type, name_en, name_ar, paid, counts_weekends, requires_document, handbook_ref)
  leave_type: ANNUAL, SICK, MATERNITY, PARENTAL, BEREAVEMENT, STUDY, HAJJ, UNPAID.
tickets(ticket_id, employee_id, category, subject, description, priority, status, assigned_to,
  created_at, updated_at, source)
  category: payroll, leave, documents, benefits, visa, other. status: open, in_progress,
  resolved, closed. subject and description can be in English or Arabic. updated_at is the
  last change, the day a ticket was closed isn't recorded.
departments(dept_code, name_en, name_ar, location, head_id)
directory(employee_id, name_en, name_ar, email, job_title_en, job_title_ar, grade, dept_code,
  dept_name_en, dept_name_ar, manager_id, work_location)
  Everyone who works here now, without pay or personal data. Use it for the names behind
  manager_id, approver_id, assigned_to and head_id."""


class QueryRecordsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sql: str = Field(description="One PostgreSQL SELECT statement")


def query_my_records(ctx: RequestContext, args: QueryRecordsArgs) -> dict:
    try:
        check_query(args.sql)
        columns, rows = _run(ctx, args.sql)
    except QueryRejected as e:
        return {"problem": str(e)}
    except psycopg.errors.QueryCanceled:
        return {"problem": "The query took too long. Make it simpler."}
    except (psycopg.ProgrammingError, psycopg.DataError) as e:
        # a wrong column or a bad date, which the model can fix by itself
        return {"problem": e.diag.message_primary or "The query failed."}

    result = {"columns": columns, "rows": rows[:MAX_ROWS]}
    if len(rows) > MAX_ROWS:
        result["note"] = f"Only the first {MAX_ROWS} rows. Use count() or sum() for totals."
    return result


def _run(ctx: RequestContext, sql: str) -> tuple[list[str], list[tuple]]:
    with employee_session(ctx.employee_id) as cur:
        # the company's time, otherwise it's whatever the database server is set to
        cur.execute("SET LOCAL timezone = 'Asia/Dubai'")
        # A named cursor stays on the server, so a query with a million rows only sends the
        # ones that are read. Tuples, because a dict loses one of two columns called name_en.
        with cur.connection.cursor("records", row_factory=tuple_row) as records:
            records.execute(sql)
            rows = records.fetchmany(MAX_ROWS + 1)
            return [column.name for column in records.description], rows


query_records_tool = Tool(
    name="query_my_records",
    description=(
        "Runs one SELECT on the HR database (PostgreSQL) and returns the columns and rows, "
        f"at most {MAX_ROWS}. If there is a problem with the query, it returns that instead: fix the "
        "query and try again.\n"
        "The database only returns the current employee's rows, so a filter on employee_id isn't "
        "needed. Other people only appear in directory. No rows for a colleague means that you "
        "can't see their records, not that there are none.\n\n"
        f"Tables:\n{SCHEMA}"
    ),
    args_model=QueryRecordsArgs,
    fn=query_my_records,
)
