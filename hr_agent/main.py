"""Command line entry point.

    python -m hr_agent.main --as GDS-10023 "How many annual leave days do I have left?"
    python -m hr_agent.main --as GDS-10023 "كم يوم إجازة سنوية باقي لي؟"
    python -m hr_agent.main --as GDS-10023 "I'd like annual leave from 11 to 13 January 2027"
    python -m hr_agent.main --as GDS-10023 --pdf certificate.pdf --lang ar

If the reply comes with a draft, it's shown and only saved after a yes.
"""

import argparse
import logging
import sys
from pathlib import Path

import psycopg
from pydantic import TypeAdapter, ValidationError

from hr_agent.agents import document, supervisor
from hr_agent.config import get_settings
from hr_agent.llm import LLM, LLMError
from hr_agent.schemas import Answer, Draft, EmployeeId, Language, LeaveDraft, Question, Receipt, Reply
from hr_agent.tools.actions import ActionError, save_draft
from hr_agent.tools.base import RequestContext

log = logging.getLogger(__name__)

DISCLAIMER = {
    "en": "This is general information, not legal advice.",
    "ar": "هذه معلومات عامة وليست استشارة قانونية.",
}

TEXT = {
    "en": {
        "leave_request": "Leave request", "ticket": "HR ticket",
        "type": "Type", "from": "From", "to": "To", "days": "Days", "reason": "Reason",
        "certificate": "Certificate",
        "category": "Category", "priority": "Priority", "subject": "Subject", "description": "Description",
        "confirm": "Submit this? [y/N] ", "saved": "Submitted: {}", "dropped": "Nothing was submitted.",
    },
    "ar": {
        "leave_request": "طلب إجازة", "ticket": "تذكرة موارد بشرية",
        "type": "النوع", "from": "من", "to": "إلى", "days": "الأيام", "reason": "السبب",
        "certificate": "رقم الشهادة",
        "category": "الفئة", "priority": "الأولوية", "subject": "الموضوع", "description": "التفاصيل",
        "confirm": "هل تريد الإرسال؟ [نعم/لا] ", "saved": "تم الإرسال: {}", "dropped": "لم يتم إرسال أي شيء.",
    },
}
YES = {"y", "yes", "نعم"}


def ask(question: Question, llm: LLM | None = None) -> Reply:
    return supervisor.handle(question, llm or LLM())


def read_certificate(pdf: bytes, employee_id: str, language: Language, llm: LLM | None = None) -> Reply:
    return document.run(pdf, employee_id, language, llm or LLM())


def print_answer(answer: Answer) -> None:
    print(answer.answer)
    if answer.citations:
        print()
        for c in answer.citations:
            line = f"  [{c.source}] {c.reference}"
            if c.quote:
                line += f': "{c.quote}"'
            print(line)
    if answer.cites_law:
        print()
        print(DISCLAIMER[answer.language])


def print_draft(draft: Draft, language: Language) -> None:
    t = TEXT[language]
    req = draft.request
    if isinstance(draft, LeaveDraft):
        fields = {"type": req.leave_type, "from": req.start_date, "to": req.end_date,
                  "days": f"{draft.days:g}", "reason": req.reason, "certificate": req.document_ref}
    else:
        fields = {"category": req.category, "priority": req.priority,
                  "subject": req.subject, "description": req.description}
    print(f"\n{t[draft.kind]}")
    for name, value in fields.items():
        if value is not None:
            print(f"  {t[name]}: {value}")


def confirm_and_save(ctx: RequestContext, draft: Draft, language: Language) -> Receipt | None:
    """Anything other than a clear yes counts as no."""
    t = TEXT[language]
    print()
    try:
        said = input(t["confirm"])
    except EOFError:   # not run from a terminal
        said = ""
    if said.strip().lower() not in YES:
        print(t["dropped"])
        return None
    receipt = save_draft(ctx, draft)
    print(t["saved"].format(receipt.reference))
    return receipt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Ask the Ghaf HR assistant a question.")
    ap.add_argument("question", nargs="?", help="the question, in English or Arabic")
    ap.add_argument("--pdf", type=Path, help="a medical certificate to request leave with, instead of a question")
    ap.add_argument("--lang", choices=["en", "ar"], default="en", help="language of the reply to --pdf")
    ap.add_argument("--as", dest="employee_id", help="employee id, e.g. GDS-10023 (or DEFAULT_EMPLOYEE_ID in .env)")
    ap.add_argument("--json", action="store_true", help="print the raw Reply as JSON, never saves a draft")
    ap.add_argument("-v", "--verbose", action="count", default=0, help="-v shows routing and tool calls, -vv everything")
    args = ap.parse_args(argv)

    level = {0: logging.WARNING, 1: logging.INFO}.get(args.verbose, logging.DEBUG)
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")
    if args.verbose < 2:
        # the SDK and httpx are noisy at INFO
        for noisy in ("anthropic", "httpx", "httpcore", "httpx2"):
            logging.getLogger(noisy).setLevel(logging.WARNING)

    employee_id = args.employee_id or get_settings().default_employee_id
    if not employee_id:
        ap.error("pass --as GDS-XXXXX or set DEFAULT_EMPLOYEE_ID in .env")

    if (args.question is None) == (args.pdf is None):
        ap.error("pass a question or --pdf, one of the two")

    try:
        if args.pdf:
            TypeAdapter(EmployeeId).validate_python(employee_id)
            pdf = args.pdf.read_bytes()
        else:
            question = Question(text=args.question, employee_id=employee_id)
    except ValidationError as e:
        ap.error(e.errors(include_url=False)[0]["msg"])
    except OSError as e:
        ap.error(f"can't read {args.pdf}: {e.strerror}")

    try:
        reply = read_certificate(pdf, employee_id, args.lang) if args.pdf else ask(question)
    except LLMError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    if args.json:
        print(reply.model_dump_json(indent=2))
        return 0

    print_answer(reply.answer)
    if reply.draft:
        language = reply.answer.language
        print_draft(reply.draft, language)
        try:
            confirm_and_save(RequestContext(employee_id), reply.draft, language)
        except ActionError as e:
            print(f"error: {e.text[language]}", file=sys.stderr)
            return 1
        except psycopg.Error as e:
            log.debug("save failed", exc_info=e)
            print("error: couldn't save this, please try again later", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
