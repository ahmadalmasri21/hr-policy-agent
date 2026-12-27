"""Leave requests and HR tickets: prepare a draft, then save it.

The model gets the two prepare_* tools. They only read, and put the draft in a list
the caller owns. save_draft() is not a tool: the app calls it after the employee has
seen the draft and said yes. draft_leave() is the same check without a model, for the
document agent.
"""

from datetime import date, timedelta

import psycopg
from pydantic import BaseModel, ConfigDict, Field

from hr_agent.db.connection import actions_session, employee_session
from hr_agent.schemas import (
    Draft, LeaveDraft, LeaveRequest, LeaveType, Receipt,
    TicketCategory, TicketDraft, TicketPriority, TicketRequest,
)
from hr_agent.tools.base import RequestContext, Tool

LEAVE_TYPE_SQL = """
SELECT counts_weekends, requires_document, handbook_ref
FROM leave_types WHERE leave_type = %s
"""

OVERLAP_SQL = """
SELECT request_id, start_date, end_date
FROM leave_requests
WHERE employee_id = current_setting('app.employee_id')
  AND status IN ('pending', 'approved')
  AND start_date <= %(end)s AND end_date >= %(start)s
ORDER BY start_date
LIMIT 1
"""

AVAILABLE_SQL = """
SELECT available FROM leave_balances
WHERE employee_id = current_setting('app.employee_id')
  AND year = %s AND leave_type = %s
"""

INSERT_LEAVE_SQL = """
INSERT INTO leave_requests
    (employee_id, leave_type, start_date, end_date, days, status, reason, submitted_at, document_ref, source)
VALUES
    (%(employee_id)s, %(leave_type)s, %(start_date)s, %(end_date)s, %(days)s, 'pending',
     %(reason)s, now(), %(document_ref)s, 'agent')
RETURNING request_id AS reference, status
"""

INSERT_TICKET_SQL = """
INSERT INTO tickets
    (employee_id, category, subject, description, priority, status, created_at, updated_at, source)
VALUES
    (%(employee_id)s, %(category)s, %(subject)s, %(description)s, %(priority)s, 'open', now(), now(), 'agent')
RETURNING ticket_id AS reference, status
"""


class ActionError(ValueError):
    """The request can't go ahead. The message is safe to show to the employee."""

    def __init__(self, en: str, ar: str | None = None):
        super().__init__(en)
        self.text = {"en": en, "ar": ar or en}


class PrepareLeaveArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_type: LeaveType
    start_date: date = Field(description="First day of leave")
    end_date: date = Field(description="Last day of leave, included")
    reason: str | None = Field(default=None, description="Only if the employee gave one")


class PrepareTicketArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: TicketCategory
    subject: str = Field(description="Short title, under 120 characters, in the employee's language")
    description: str = Field(description="What the employee needs, in their language")
    priority: TicketPriority = Field(default="normal", description="high only if the employee says it's urgent")


def _today() -> date:
    return date.today()


def working_days(start: date, end: date) -> int:
    """Mon-Fri between two dates, both included."""
    span = (end - start).days + 1
    return sum((start + timedelta(days=i)).weekday() < 5 for i in range(span))


def _check_leave(cur: psycopg.Cursor, req: LeaveRequest) -> tuple[int, dict]:
    """Returns the days to deduct and the leave type's rules, or raises ActionError."""
    if req.leave_type == "ANNUAL" and req.start_date < _today():
        raise ActionError("Annual leave can't start in the past.")

    cur.execute(LEAVE_TYPE_SQL, (req.leave_type,))
    rules = cur.fetchone()
    if rules["counts_weekends"]:
        days = (req.end_date - req.start_date).days + 1
    else:
        days = working_days(req.start_date, req.end_date)
    if days == 0:
        raise ActionError("Those dates are a weekend, so there is no leave to take.")

    cur.execute(OVERLAP_SQL, {"start": req.start_date, "end": req.end_date})
    if other := cur.fetchone():
        raise ActionError(f"These dates overlap {other['request_id']} "
                          f"({other['start_date']} to {other['end_date']}).",
                          f"تتداخل هذه التواريخ مع الطلب {other['request_id']} "
                          f"(من {other['start_date']} إلى {other['end_date']}).")

    if req.leave_type in ("ANNUAL", "SICK"):
        year = req.start_date.year
        if req.end_date.year != year:
            raise ActionError("Leave that crosses into a new year needs one request per year.",
                              "الإجازة الممتدة بين سنتين تحتاج إلى طلب منفصل لكل سنة.")
        cur.execute(AVAILABLE_SQL, (year, req.leave_type))
        row = cur.fetchone()
        if row is None:
            raise ActionError(f"There is no {req.leave_type} balance for {year} yet.",
                              f"لا يوجد رصيد لهذه الإجازة لسنة {year} بعد.")
        if days > row["available"]:
            raise ActionError(f"This needs {days} {req.leave_type} days and "
                              f"{row['available']} are available in {year}.",
                              f"عدد الأيام المطلوبة {days}، والمتاح في رصيدك لسنة {year} هو {row['available']}.")
    return days, rules


def draft_leave(ctx: RequestContext, req: LeaveRequest) -> tuple[LeaveDraft, dict]:
    """The draft and the leave type's rules, or ActionError."""
    with employee_session(ctx.employee_id) as cur:
        days, rules = _check_leave(cur, req)
    return LeaveDraft(request=req, days=days), rules


def _leave_notes(req: LeaveRequest, days: int, rules: dict) -> list[str]:
    """Things the employee should know that don't stop the request."""
    notes = []
    if rules["requires_document"]:
        notes.append(f"A supporting document may be needed (Handbook {rules['handbook_ref']}).")
    if req.leave_type in ("ANNUAL", "UNPAID"):
        needed = 5 if days <= 5 else 20
        given = working_days(_today(), req.start_date - timedelta(days=1))
        if given < needed:
            notes.append(f"Short notice: {given} working day(s) ahead, the handbook asks for {needed} (Handbook 4.1.2).")
    return notes


def prepare_tools(drafts: list[Draft]) -> list[Tool]:
    """The actions agent's tools. A finished draft lands in `drafts`, replacing any earlier one."""

    def prepare_leave_request(ctx: RequestContext, args: PrepareLeaveArgs) -> dict:
        drafts.clear()   # a refused request shouldn't leave the previous draft waiting
        req = LeaveRequest(employee_id=ctx.employee_id, **args.model_dump())
        try:
            draft, rules = draft_leave(ctx, req)
        except ActionError as e:
            return {"prepared": False, "problem": str(e)}
        drafts.append(draft)
        return {"prepared": True, "days": draft.days, "notes": _leave_notes(req, draft.days, rules)}

    def prepare_ticket(ctx: RequestContext, args: PrepareTicketArgs) -> dict:
        drafts.clear()
        req = TicketRequest(employee_id=ctx.employee_id, **args.model_dump())
        drafts.append(TicketDraft(request=req))
        return {"prepared": True}

    return [
        Tool(
            name="prepare_leave_request",
            description=(
                "Checks a leave request for the current employee and prepares a draft. "
                "Counts the days, and checks the balance and overlapping leave. Does not submit "
                "anything: the employee is shown the draft and confirms it afterwards. "
                "Only one draft is kept, a new one replaces it."
            ),
            args_model=PrepareLeaveArgs,
            fn=prepare_leave_request,
        ),
        Tool(
            name="prepare_ticket",
            description=(
                "Prepares a draft HR helpdesk ticket for the current employee. Does not submit "
                "anything: the employee is shown the draft and confirms it afterwards. "
                "Only one draft is kept, a new one replaces it."
            ),
            args_model=PrepareTicketArgs,
            fn=prepare_ticket,
        ),
    ]


def save_draft(ctx: RequestContext, draft: Draft) -> Receipt:
    with actions_session(ctx.employee_id) as cur:
        return insert_draft(cur, ctx, draft)


def insert_draft(cur: psycopg.Cursor, ctx: RequestContext, draft: Draft) -> Receipt:
    """save_draft inside a transaction the caller has open, for saving something else along with it."""
    req = draft.request
    if req.employee_id != ctx.employee_id:
        raise ActionError("This draft belongs to another employee.")

    try:
        if isinstance(draft, LeaveDraft):
            # things may have changed since the draft was shown
            days, _ = _check_leave(cur, req)
            if days != draft.days:
                raise ActionError("The number of days has changed, please prepare the request again.")
            cur.execute(INSERT_LEAVE_SQL, {**req.model_dump(), "days": days})
        else:
            cur.execute(INSERT_TICKET_SQL, req.model_dump())
    except psycopg.errors.CheckViolation as e:
        # another request took the days between the check and the insert
        raise ActionError(e.diag.message_primary) from e
    return Receipt(kind=draft.kind, **cur.fetchone())
