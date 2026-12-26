"""Checks a reply against its test question with plain rules, no model involved.

They catch the wrong agent, a missing source or a wrong number. Whether the reply really
says the right thing is for judge.py.
"""

import re

from pydantic import BaseModel

from evals.cases import Case, ExpectedDraft, options
from hr_agent.rag.load import normalize
from hr_agent.schemas import Citation, Draft, Language, Reply
from hr_agent.tools.policy import section_number


class Check(BaseModel):
    name: str
    passed: bool
    detail: str = ""   # what was wrong


class Score(BaseModel):
    checks: list[Check]
    # sources the question doesn't list. Not a failure, the list may have missed a good one.
    extra_cites: list[str] = []

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)


def score(case: Case, reply: Reply) -> Score:
    """Only the checks that mean something for this question."""
    answer = reply.answer
    cited = _refs(answer.citations)
    checks = [_check("language", text_language(answer.answer) == case.language, "not in the employee's language")]

    if case.agent != "any":
        checks.append(_check("agent", reply.agent == case.agent, f"went to {reply.agent}"))
    if case.facts:
        missing = [f for f in case.facts if not any(mentions(answer.answer, o) for o in options(f))]
        checks.append(_check("facts", not missing, f"missing {missing}"))
    if case.cites:
        missing = [c for c in case.cites if not cited.intersection(options(c))]
        checks.append(_check("cites", not missing, f"missing {missing}"))
    if case.never:
        shown = " ".join([answer.answer, *(c.quote or "" for c in answer.citations)])
        leaked = [n for n in case.never if mentions(shown, n)]
        checks.append(_check("never", not leaked, f"shows {leaked}"))
    if case.draft or case.agent in ("actions", "any"):
        problem = _draft_problem(case.draft, reply.draft)
        checks.append(_check("draft", not problem, problem))

    allowed = {o for item in case.cites for o in options(item)} | set(case.may_cite)
    return Score(checks=checks, extra_cites=sorted(cited - allowed))


def mentions(text: str, fact: str) -> bool:
    """Whether a number or word is in the text, as itself and not as part of another one."""
    text, fact = _plain(text), re.escape(_plain(fact))
    if fact.isdigit():
        # 8 is in "8.0 days" and "8%", not in "18", "4.8" or "8:30"
        return re.search(rf"(?<!\d)(?<!\d[.:]){fact}(?:\.0+)?(?!\d|[.:]\d)", text) is not None
    # Arabic glues "and", "the", "for" to the front of a word, and an alef to the end
    return re.search(rf"(?<!\w)[وف]?(?:لل|[بلك]?(?:ال)?){fact}ا?(?!\w)", text) is not None


def text_language(text: str) -> Language:
    """What the reply is written in, whatever the model put in `language`."""
    arabic = len(re.findall(r"[\u0621-\u064a]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "ar" if arabic > latin else "en"


def _plain(text: str) -> str:
    text = re.sub(r"\d", lambda m: str(int(m[0])), normalize(text)).lower()   # ٦٠ -> 60
    return re.sub(r"(?<=\d)[,٬](?=\d{3}(?!\d))", "", text)   # 66,000 -> 66000


def _refs(citations: list[Citation]) -> set[str]:
    """The way questions write them: "Art. 29 (3)" of the law is "labour_law 29"."""
    return {f"{c.source} {section_number(c.source, c.reference)}"
            for c in citations if c.source != "hr_database"}


def _draft_problem(expected: ExpectedDraft | None, draft: Draft | None) -> str:
    if expected is None:
        return f"there is a {draft.kind} draft" if draft else ""
    if draft is None:
        return "there is no draft"
    got = {"kind": draft.kind} | draft.request.model_dump()
    wrong = [f"{name} is {got.get(name)}" for name, value in expected.model_dump(exclude_none=True).items()
             if got.get(name) != value]
    return ", ".join(wrong)


def _check(name: str, passed: bool, detail: str) -> Check:
    return Check(name=name, passed=passed, detail="" if passed else detail)
