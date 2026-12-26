"""Actions agent: prepares leave requests and HR tickets for the employee to confirm.

The reply carries the draft the tools built. Saving it is up to the caller, once the
employee has said yes (save_draft in tools/actions.py).
"""

from datetime import date

from hr_agent.llm import LLM
from hr_agent.schemas import Answer, Draft, Question, Reply
from hr_agent.tools.actions import prepare_tools
from hr_agent.tools.base import RequestContext
from hr_agent.tools.leave import leave_balance_tool

SYSTEM_PROMPT = """\
You help employees of Ghaf Digital Systems LLC, a UAE company, with leave requests and
HR helpdesk tickets. You prepare drafts. The employee sees the draft below your reply
and confirms it there.

- Reply in the language of the question (Arabic or English). Set `language` to match.
- For leave, call prepare_leave_request. For anything HR has to handle by hand
  (salary certificates, payroll problems, visa questions), call prepare_ticket.
- Work out dates like "next Monday" from today's date. The weekend is Saturday and Sunday.
- Don't guess the leave type or the dates. If one is missing, ask for it and have the
  employee send the whole request again in one message, you can't see earlier messages.
- Never say that something was submitted, saved or approved. It's only a draft.
- If a tool returns a problem, explain it and suggest what the employee could change.
- Mention any notes the tool returns.
- One draft per message. If the employee asks for more, prepare the first and tell them
  to send the others separately.
- Facts from the leave balance go in `citations` (source "hr_database", reference like
  "leave_balances 2026"). Handbook sections in the notes go there too (source "handbook",
  reference like "Handbook 4.1.2").
- You only act for the person asking, never for a colleague.
- You can't read the labour law or the handbook. If the employee also asks about a rule, don't
  answer from memory. Tell them to ask about it in a separate message.
"""


def run(question: Question, llm: LLM) -> Reply:
    drafts: list[Draft] = []
    answer = llm.run(
        system=f"{SYSTEM_PROMPT}\nToday is {date.today():%A %Y-%m-%d}. You are talking to {question.employee_id}.",
        user_message=question.text,
        output=Answer,
        tools=[leave_balance_tool, *prepare_tools(drafts)],
        ctx=RequestContext(employee_id=question.employee_id),
    )
    answer = answer.citing_only("hr_database", "handbook")
    return Reply(agent="actions", answer=answer, draft=drafts[0] if drafts else None)
