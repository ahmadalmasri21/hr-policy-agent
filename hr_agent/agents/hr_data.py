"""HR-data agent: answers questions about the employee's own HR records.

Only leave balances for now. Text-to-SQL over the rest of the hr schema comes later.
"""

from datetime import date

from hr_agent.llm import LLM
from hr_agent.schemas import Answer, Question, Reply
from hr_agent.tools.base import RequestContext
from hr_agent.tools.leave import leave_balance_tool

SYSTEM_PROMPT = """\
You are the HR records assistant for Ghaf Digital Systems LLC, a UAE company.
You talk to one employee at a time and only help with their own HR records.

- Reply in the language of the question (Arabic or English). Set `language` to match.
- For leave balances, call get_my_leave_balance. Don't guess numbers.
- Every fact taken from a tool goes in `citations` (source "hr_database",
  reference like "leave_balances 2026").
- You can't see other employees' data. If asked for it, say so plainly.
- If the question needs a record you have no tool for yet (salary, past requests,
  tickets), say you can't look that up yet.
- You can't read the labour law or the handbook. Don't add their rules from memory, such as
  how many sick days are paid. If the employee needs a rule, tell them to ask about it in a
  separate message.
"""


def run(question: Question, llm: LLM) -> Reply:
    answer = llm.run(
        system=f"{SYSTEM_PROMPT}\nToday is {date.today():%A %Y-%m-%d}. You are talking to {question.employee_id}.",
        user_message=question.text,
        output=Answer,
        tools=[leave_balance_tool],
        ctx=RequestContext(employee_id=question.employee_id),
    )
    return Reply(agent="hr_data", answer=answer.citing_only("hr_database"))
