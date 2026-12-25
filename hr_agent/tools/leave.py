"""get_my_leave_balance: annual and sick leave balance for the person asking."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from hr_agent.db.connection import employee_session
from hr_agent.schemas import BalanceType, LeaveBalance
from hr_agent.tools.base import RequestContext, Tool

# employee_id is filtered here as well as by RLS. RLS is what actually enforces
# it; the WHERE clause just makes the query say what it does.
BALANCE_SQL = """
SELECT b.year, b.leave_type, t.name_en, t.name_ar,
       b.entitled, b.carried_forward, b.used, b.pending, b.available
FROM leave_balances b
JOIN leave_types t USING (leave_type)
WHERE b.employee_id = current_setting('app.employee_id')
  AND b.year = %(year)s
  AND (%(leave_type)s::text IS NULL OR b.leave_type = %(leave_type)s)
ORDER BY b.leave_type
"""


class LeaveBalanceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")   # no sneaking in an employee_id

    year: int | None = Field(default=None, description="Calendar year. Leave empty for the current year.")
    leave_type: BalanceType | None = Field(default=None, description="ANNUAL or SICK. Leave empty for both.")


def get_my_leave_balance(ctx: RequestContext, args: LeaveBalanceArgs) -> list[LeaveBalance] | dict:
    year = args.year or date.today().year
    with employee_session(ctx.employee_id) as cur:
        cur.execute(BALANCE_SQL, {"year": year, "leave_type": args.leave_type})
        rows = cur.fetchall()
    if not rows:
        return {"year": year, "balances": [], "note": f"No leave balance on record for {year}."}
    return [LeaveBalance.model_validate(r) for r in rows]


leave_balance_tool = Tool(
    name="get_my_leave_balance",
    description=(
        "Returns the current employee's leave balance (ANNUAL and/or SICK) for a year: "
        "days entitled, carried forward, used, pending approval and available. "
        "Only works for the person asking; it can't look up other employees."
    ),
    args_model=LeaveBalanceArgs,
    fn=get_my_leave_balance,
)
