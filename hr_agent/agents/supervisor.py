"""Supervisor: decides which agent handles a message and passes it on.

It has no tools and never sees HR data. A wrong decision gives an unhelpful answer,
not extra access, because each agent only has its own tools.
"""

import logging

from hr_agent.agents import actions, hr_data, policy
from hr_agent.llm import LLM
from hr_agent.schemas import Answer, Question, Reply, Route
from hr_agent.tools.base import RequestContext

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You route messages from employees of Ghaf Digital Systems LLC, a UAE company, to the
right assistant. Don't answer the message, only choose who should.

- hr_data: looks things up in the HR records, such as leave days left, salary, past leave
  requests, the status of a ticket, or who someone's manager is. Also questions about another
  employee's records, it knows what may be shown.
- policy: rules in general, from the UAE labour law or the company handbook, such as
  notice periods, how sick leave is paid, or who can take study leave.
- actions: the employee wants something done, such as requesting leave, getting a
  salary certificate or reporting a payroll problem.
- other: greetings, thanks, and anything that isn't about HR.

If a message asks a question and also wants something done, choose actions.
"How many sick days do I have left?" is hr_data. "How many sick days do employees get?"
is policy. "What happened to my ticket?" is hr_data. "My salary is wrong" is actions.
Messages are in Arabic or English. Set `language` to the one the employee used.
"""

AGENTS = {
    "hr_data": hr_data.run,
    "policy": policy.run,
    "actions": actions.run,
}

OTHER = {
    "en": "I can look up your HR records, such as your leave balance and salary, prepare leave requests "
          "and HR tickets, and answer questions about the handbook or the labour law. What do you need?",
    "ar": "يمكنني الاطلاع على سجلاتك مثل رصيد إجازاتك وراتبك، وتجهيز طلبات الإجازة وتذاكر الموارد "
          "البشرية، والإجابة عن أسئلتك حول دليل الموظف وقانون العمل. كيف أساعدك؟",
}


def route(question: Question, llm: LLM) -> Route:
    return llm.run(
        system=SYSTEM_PROMPT,
        user_message=question.text,
        output=Route,
        tools=[],
        ctx=RequestContext(employee_id=question.employee_id),
    )


def handle(question: Question, llm: LLM) -> Reply:
    decision = route(question, llm)
    log.info("route %s (%s)", decision.agent, decision.reason)
    if decision.agent == "other":
        answer = Answer(answer=OTHER[decision.language], language=decision.language)
        return Reply(agent="other", answer=answer)
    return AGENTS[decision.agent](question, llm)
