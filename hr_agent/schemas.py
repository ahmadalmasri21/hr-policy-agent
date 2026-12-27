"""Data shapes shared across the app.

Question / Answer / Citation are what goes in and out of the assistant.
LeaveBalance is what the leave tool returns. LeaveRequest and TicketRequest are
what the actions agent prepares (and, for leave, what the document agent pre-fills).
Route is the supervisor's decision, Reply is what comes back to the caller: an
answer, plus a draft when something is waiting for the employee's yes.
Chunk is one searchable piece of the law or the handbook, SearchHit is a chunk that
matched a question.
Certificate is what the document agent reads from an uploaded PDF, before any checks.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

EmployeeId = Annotated[str, StringConstraints(pattern=r"^GDS-\d{5}$")]
Language = Literal["en", "ar"]
MessageText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]

LeaveType = Literal[
    "ANNUAL", "SICK", "MATERNITY", "PARENTAL",
    "BEREAVEMENT", "STUDY", "HAJJ", "UNPAID",
]
BalanceType = Literal["ANNUAL", "SICK"]   # the only two with yearly balances

# same values as the CHECK constraints on hr.tickets
TicketCategory = Literal["payroll", "leave", "documents", "benefits", "visa", "other"]
TicketPriority = Literal["low", "normal", "high"]

PolicySource = Literal["labour_law", "executive_regulation", "handbook"]

CertificateType = Literal["sick_leave_certificate", "maternity_leave_certificate", "other"]

RoutedAgent = Literal["hr_data", "policy", "actions", "other"]
AgentName = RoutedAgent | Literal["document"]   # an uploaded file goes to document directly, nothing to route


class Question(BaseModel):
    text: MessageText
    employee_id: EmployeeId


class Citation(BaseModel):
    source: Literal["labour_law", "executive_regulation", "handbook", "hr_database"]
    reference: str = Field(description='e.g. "Art. 29", "Handbook 4.2", "leave_balances 2026"')
    quote: str | None = Field(default=None, description="Short supporting excerpt, if there is one")


class Answer(BaseModel):
    answer: str = Field(description="The reply to the employee, in their language")
    language: Language
    citations: list[Citation] = Field(default_factory=list)

    @property
    def cites_law(self) -> bool:
        return any(c.source in ("labour_law", "executive_regulation") for c in self.citations)

    def citing_only(self, *sources: str) -> "Answer":
        """Without citations of sources the agent has no way to read."""
        return self.model_copy(update={"citations": [c for c in self.citations if c.source in sources]})


class Route(BaseModel):
    agent: RoutedAgent = Field(description="Which specialist should handle the message")
    language: Language = Field(description="Language the employee wrote in")
    reason: str = Field(description="One short sentence, for the logs")


class LeaveBalance(BaseModel):
    year: int
    leave_type: BalanceType
    name_en: str
    name_ar: str
    entitled: float
    carried_forward: float
    used: float
    pending: float
    available: float


class LeaveRequest(BaseModel):
    employee_id: EmployeeId
    leave_type: LeaveType
    start_date: date
    end_date: date
    reason: Annotated[str, StringConstraints(max_length=500)] | None = None
    document_ref: str | None = None   # certificate number from an uploaded PDF

    @model_validator(mode="after")
    def _check_dates(self) -> "LeaveRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        return self


class TicketRequest(BaseModel):
    employee_id: EmployeeId
    category: TicketCategory
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    priority: TicketPriority = "normal"


class LeaveDraft(BaseModel):
    kind: Literal["leave_request"] = "leave_request"
    request: LeaveRequest
    days: float = Field(gt=0)   # what gets deducted, weekends counted or not per leave type


class TicketDraft(BaseModel):
    kind: Literal["ticket"] = "ticket"
    request: TicketRequest


Draft = Annotated[LeaveDraft | TicketDraft, Field(discriminator="kind")]


class Receipt(BaseModel):
    kind: Literal["leave_request", "ticket"]
    reference: str   # LR-2026-00042 or HRT-2026-0007
    status: Literal["pending", "open"]


class Reply(BaseModel):
    agent: AgentName
    answer: Answer
    draft: Draft | None = None   # not saved yet


class Chunk(BaseModel):
    source: PolicySource
    language: Language
    section: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]   # "29", "4.3", "Appendix A"
    title: str
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    part: int = Field(default=1, ge=1)   # long sections are split, parts count from 1

    @property
    def reference(self) -> str:
        """How the section is cited, same format as Citation.reference."""
        if self.source == "handbook":
            return f"Handbook {self.section}"
        return f"Art. {self.section}"


class SearchHit(Chunk):
    score: float   # higher is closer


class Certificate(BaseModel):
    """What is printed on the page, mistakes included. Whether it's acceptable is decided later.

    The diagnosis is left out on purpose, HR only needs the dates and who issued it.
    None of the fields has a default, so the model has to write null for what it can't find.
    """

    doc_type: CertificateType = Field(description="other if it's neither a sick leave nor a maternity certificate")
    certificate_no: str | None
    facility_name: str | None = Field(description="Clinic or hospital, in the language of the document")
    facility_license: str | None = Field(description='Licence number, e.g. "DHA-F-0047812"')
    patient_name: str | None = Field(description="In the language of the document, don't translate it")
    # plain str, a badly typed ID has to get through so the employee can be told about it
    employee_id: str | None = Field(description="Copy it exactly as printed, even if it looks wrong")
    issue_date: date | None = Field(description="Dates like 02/03/2026 are day first: 2 March 2026")
    expected_delivery_date: date | None = Field(description="Only on maternity certificates")
    start_date: date | None = Field(description="First day of leave. null if it's blank, don't work it out")
    end_date: date | None = Field(description="Last day of leave. null if it's blank, don't work it out")
    days: int | None = Field(description="Number of days as printed, even if it doesn't match the dates")
    doctor_name: str | None
    signed_or_stamped: bool = Field(description="Is there a signature or a stamp on the page")
