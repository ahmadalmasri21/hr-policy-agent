"""The questions in evals/questions, and the loader that reads them."""

import re
from datetime import date

import pytest
from pydantic import ValidationError

from evals.cases import Case, load_cases, options, split_ref
from hr_agent.rag.chunk import chunk
from hr_agent.rag.load import load_all
from hr_agent.tools import actions
from hr_agent.tools.base import RequestContext
from hr_agent.tools.records import query_records_tool


@pytest.fixture(scope="module")
def cases():
    return load_cases()


def entry(**changes):
    fields = {"id": "sick-pay-en", "kind": "better", "question": "Is it paid?",
              "expected": "Yes.", "cites": ["handbook 4.3"]}
    return fields | changes


def test_every_cited_section_exists(cases):
    sections = {(c.source, c.section) for doc in load_all() for c in chunk(doc)}
    missing = [(case.id, ref) for case in cases for item in case.cites + case.may_cite
               for ref in options(item) if split_ref(ref) not in sections]
    assert missing == []


def test_language_in_the_id_matches_the_question(cases):
    wrong = [c.id for c in cases if bool(re.search(r"[\u0600-\u06ff]", c.question)) != (c.language == "ar")]
    assert wrong == []


def test_same_question_in_both_languages_expects_the_same(cases):
    by_id = {c.id: c for c in cases}
    for case in cases:
        twin = by_id.get(case.id.removesuffix("-ar") + "-en")
        if case.language == "ar" and twin:
            assert (case.kind, case.agent, case.expected, case.cites) == (
                twin.kind, twin.agent, twin.expected, twin.cites), case.id


def test_leave_drafts_say_which_leave(cases):
    leave = [c for c in cases if c.draft and c.draft.kind == "leave_request"]
    assert leave
    assert [c.id for c in leave if not (c.draft.leave_type and c.draft.start_date and c.draft.end_date)] == []


def test_expected_leave_can_be_booked(cases, db_available, monkeypatch):
    """The dates aren't a weekend, don't overlap other leave and fit in the balance."""
    monkeypatch.setattr(actions, "_today", lambda: date(2026, 12, 15))
    for case in cases:
        if case.draft and case.draft.kind == "leave_request":
            drafts = []
            args = case.draft.model_dump(include={"leave_type", "start_date", "end_date"})
            result = actions.prepare_tools(drafts)[0].run(RequestContext(case.employee_id), args)
            assert drafts, f"{case.id}: {result}"


@pytest.mark.parametrize("case_id, sql", [
    ("own-salary-en", "SELECT basic::int FROM current_salary"),
    ("housing-allowance-ar", "SELECT housing::int FROM current_salary"),
    ("last-raise-en", """SELECT (total - lag(total) OVER (ORDER BY effective_from))::int
                         FROM salaries ORDER BY effective_from DESC LIMIT 1"""),
    ("growth-since-joining-en", "SELECT (max(total) - min(total))::int FROM salaries"),
    ("rejected-leave-ar", "SELECT extract(day FROM start_date) FROM leave_requests WHERE status = 'rejected'"),
    ("sick-days-2025-en", """SELECT sum(days)::int, count(*) FROM leave_requests
                             WHERE leave_type = 'SICK' AND extract(year FROM start_date) = 2025"""),
    ("december-leave-status-en", """SELECT extract(day FROM start_date), extract(day FROM end_date)
                                    FROM leave_requests WHERE status = 'pending'"""),
    ("head-of-hr-en", """SELECT p.name_en, p.email FROM departments d
                         JOIN directory p ON p.employee_id = d.head_id WHERE d.dept_code = 'HR'"""),
])
def test_records_say_what_the_question_expects(cases, db_available, case_id, sql):
    """Through the agent's own tool, so the employee is allowed to see the answer too."""
    [case] = [c for c in cases if c.id == case_id]
    [row] = query_records_tool.run(RequestContext(case.employee_id), {"sql": sql})["rows"]
    assert [str(value) for value in row] == [options(fact)[0] for fact in case.facts]


def test_facts_can_be_plain_numbers():
    assert Case(**entry(facts=[66000])).facts == ["66000"]


def test_either_of_two_sections():
    [item] = Case(**entry(cites=["handbook 10.3|labour_law 51"])).cites
    assert options(item) == ["handbook 10.3", "labour_law 51"]


@pytest.mark.parametrize("bad", [
    {"id": "sick-pay"},               # no language
    {"cites": ["Art. 31"]},           # which law?
    {"cites": ["handbook 4.3.1"]},    # sections stop at 4.3
    {"cites": ["handbook 4.3|Art. 31"]},
    {"cites": []},
    {"kind": "not_covered"},          # but it has cites
    {"draft": {"kind": "ticket"}},    # from the policy agent
    {"expectd": "Yes."},
])
def test_rejects(bad):
    with pytest.raises(ValidationError):
        Case(**entry(**bad))


def test_error_names_the_file_and_the_question(tmp_path):
    (tmp_path / "policy.yaml").write_text("- {id: sick-pay-en, kind: better}\n")
    with pytest.raises(ValueError, match="policy.yaml, sick-pay-en"):
        load_cases(tmp_path)


def test_same_id_twice(tmp_path):
    one = "- {id: hello-en, kind: small_talk, agent: other, question: Hello, expected: A greeting}\n"
    (tmp_path / "other.yaml").write_text(one * 2)
    with pytest.raises(ValueError, match="hello-en is used twice"):
        load_cases(tmp_path)
