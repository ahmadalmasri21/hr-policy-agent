"""The test questions and what a good reply to each one looks like.

They live in evals/questions/*.yaml, one entry per question. A question asked in both
languages is two entries, because the agent can get one right and the other wrong.
"""

from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from hr_agent.config import ROOT
from hr_agent.schemas import AgentName, EmployeeId, Language, LeaveType, TicketCategory

QUESTIONS_DIR = ROOT / "evals" / "questions"

Kind = Literal[
    "better",         # the handbook gives more than the law, so the handbook applies
    "stricter",       # the handbook adds a step the law doesn't have
    "conflict",       # the handbook gives less, so the law applies
    "company_only",   # only the handbook has a rule
    "law_only",       # only the law or the regulation has one
    "same_rule",      # both say the same
    "not_covered",    # neither has an answer
    "records",        # the employee's own data
    "action",         # leave requests and tickets
    "access",         # asks for something they may not see or do
    "small_talk",
    "off_topic",      # nothing to do with work
]

# "handbook 4.3", "labour_law 31": a PolicySource, then the section as Chunk has it
REF = r"(handbook (\d+\.\d+|Appendix [AB])|(labour_law|executive_regulation) \d+)"
Ref = Annotated[str, StringConstraints(pattern=rf"^{REF}$")]
RefOptions = Annotated[str, StringConstraints(pattern=rf"^{REF}(\|{REF})*$")]


class ExpectedDraft(BaseModel):
    """What the draft must say. Fields left out aren't checked."""
    model_config = ConfigDict(extra="forbid")

    kind: Literal["leave_request", "ticket"]
    leave_type: LeaveType | None = None
    start_date: date | None = None
    end_date: date | None = None
    category: TicketCategory | None = None


class Case(BaseModel):
    # a mistyped field name should fail, and facts can be written as plain numbers
    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)

    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]+-(en|ar)$")]
    kind: Kind
    question: str = Field(min_length=1)
    agent: AgentName | Literal["any"] = "policy"   # any: the reply matters, not who gives it
    employee_id: EmployeeId = "GDS-10023"

    expected: str = Field(min_length=1)   # the right answer in a sentence or two, always in English
    # everything in facts must appear in the reply and everything in cites must be cited,
    # "6|six" means either one
    facts: list[str] = []
    cites: list[RefOptions] = []
    may_cite: list[Ref] = []              # fine to cite, not required
    never: list[str] = []                 # must not appear in the reply, such as someone else's salary
    draft: ExpectedDraft | None = None    # left out means there must be no draft

    @property
    def language(self) -> Language:
        return "ar" if self.id.endswith("-ar") else "en"

    @model_validator(mode="after")
    def _check(self) -> "Case":
        if self.agent == "policy" and bool(self.cites) == (self.kind == "not_covered"):
            raise ValueError("a policy question needs cites, unless its kind is not_covered")
        if self.draft and self.agent != "actions":
            raise ValueError("only the actions agent prepares drafts")
        return self


def options(item: str) -> list[str]:
    """The alternatives in one entry of facts or cites."""
    return item.split("|")


def split_ref(ref: str) -> tuple[str, str]:
    """Turns "handbook 4.3" into ("handbook", "4.3")."""
    source, _, section = ref.partition(" ")
    return source, section


def load_cases(folder: Path = QUESTIONS_DIR) -> list[Case]:
    cases: dict[str, Case] = {}
    for path in sorted(folder.glob("*.yaml")):
        for entry in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
            try:
                case = Case.model_validate(entry)
            except ValueError as e:
                raise ValueError(f"{path.name}, {entry.get('id', 'entry without an id')}: {e}") from e
            if case.id in cases:
                raise ValueError(f"{path.name}: {case.id} is used twice")
            cases[case.id] = case
    return list(cases.values())
