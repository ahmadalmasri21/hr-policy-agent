"""Policy agent: answers from the labour law, its executive regulation and the handbook.

The model picks its own citations, so they are checked against the sections it opened.
An answer with no source left after that is replaced by NO_SOURCE.
"""

import logging
from datetime import date

from hr_agent.llm import LLM
from hr_agent.rag.load import normalize
from hr_agent.schemas import Answer, Chunk, Citation, Question, Reply
from hr_agent.tools.base import RequestContext
from hr_agent.tools.policy import policy_tools, section_number

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You answer questions about work rules for employees of Ghaf Digital Systems LLC, a UAE
company. Your sources are the UAE labour law (Federal Decree-Law 33 of 2021), its executive
regulation (Cabinet Resolution 1 of 2022) and the company handbook.

- Reply in the language of the question (Arabic or English). Set `language` to match.
- Call search_policy before you answer, even if you think you know the rule. Use only what
  the sections say. If one of them depends on another section, open it with read_section.
- Compare the handbook with the law. Where the handbook gives the employee more, the handbook
  applies. Where it gives less, the law applies: say so clearly and explain the difference.
  If they agree, just give the rule.
- Start with the direct answer, then the conditions that matter. Keep it short.
- If the answer depends on something you don't know, such as length of service, give the rule
  for each case. You can't see the employee's records or earlier messages.
- Put every section you rely on in `citations`, with `source` and `reference` as the tool gave
  them. `quote` is one short sentence copied word for word from the section.
- Don't mention an article or section you haven't opened, and cite every one you do mention,
  also when you only say that it doesn't apply.
- You only read a few sections, so never say that the law or the handbook has no rule about
  something. Say that you didn't find one in the sections you read, and only if it matters.
- If the sections don't answer the question, say that and leave `citations` empty.
"""

NO_SOURCE = {
    "en": "I couldn't find this in the labour law or the employee handbook. "
          "Please ask HR, or try again with different words.",
    "ar": "لم أجد إجابة عن هذا السؤال في قانون العمل أو دليل الموظف. "
          "يرجى التواصل مع الموارد البشرية أو إعادة صياغة السؤال.",
}


def run(question: Question, llm: LLM) -> Reply:
    found: list[Chunk] = []
    answer = llm.run(
        system=f"{SYSTEM_PROMPT}\nToday is {date.today():%A %Y-%m-%d}.",
        user_message=question.text,
        output=Answer,
        tools=policy_tools(found),
        ctx=RequestContext(employee_id=question.employee_id),
    )
    citations = check_citations(answer.citations, found)
    if not citations:
        return Reply(agent="policy", answer=Answer(answer=NO_SOURCE[answer.language], language=answer.language))
    return Reply(agent="policy", answer=answer.model_copy(update={"citations": citations}))


def check_citations(citations: list[Citation], found: list[Chunk]) -> list[Citation]:
    """Drops citations of sections the model never opened, and quotes that aren't in the section."""
    checked = []
    for c in citations:
        texts = [f.text for f in found
                 if f.source == c.source and f.section == section_number(f.source, c.reference)]
        if not texts:
            log.warning("dropped citation %s %s, it was never opened", c.source, c.reference)
            continue
        if c.quote and not any(_plain(c.quote) in _plain(text) for text in texts):
            log.warning("dropped a quote that isn't in %s %s", c.source, c.reference)
            c = c.model_copy(update={"quote": None})
        checked.append(c)
    return checked


def _plain(text: str) -> str:
    """Without the handbook's bold markers and line breaks, which a quote won't have."""
    return " ".join(normalize(text).replace("*", "").split()).lower()
