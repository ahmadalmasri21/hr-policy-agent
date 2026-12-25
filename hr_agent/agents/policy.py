"""Policy agent: questions about the labour law and the company handbook.

Needs the document search from week 3. Until then it says so without calling the
model, so nobody gets a policy answer without a source behind it.
"""

import re

from hr_agent.llm import LLM
from hr_agent.schemas import Answer, Question, Reply

NOT_READY = {
    "en": "I can't answer policy or labour law questions yet. Please check the handbook or ask HR.",
    "ar": "لا أستطيع الإجابة عن أسئلة السياسات أو قانون العمل حتى الآن. يرجى مراجعة دليل الموظف أو التواصل مع الموارد البشرية.",
}


def run(question: Question, llm: LLM) -> Reply:
    language = "ar" if re.search(r"[\u0600-\u06FF]", question.text) else "en"
    return Reply(agent="policy", answer=Answer(answer=NOT_READY[language], language=language))
