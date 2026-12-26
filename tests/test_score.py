"""Scoring made-up replies."""

from datetime import date

import pytest

from evals.cases import Case
from evals.score import mentions, score, text_language
from hr_agent.schemas import Answer, LeaveDraft, LeaveRequest, Reply

LEAVE = {"kind": "leave_request", "leave_type": "ANNUAL", "start_date": "2027-09-06", "end_date": "2027-09-08"}


def case(**changes):
    fields = {"id": "study-leave-en", "kind": "better", "question": "Can I get study leave?", "expected": "Yes.",
              "facts": ["15|fifteen"], "cites": ["handbook 4.7"], "may_cite": ["labour_law 32"]}
    return Case(**fields | changes)


def reply(text="Yes, 15 working days.", *cites, agent="policy", draft=None):
    citations = [{"source": source, "reference": reference} for source, reference in cites]
    return Reply(agent=agent, answer=Answer(answer=text, language="en", citations=citations), draft=draft)


def leave_draft(start=date(2027, 9, 6), end=date(2027, 9, 8)):
    return LeaveDraft(days=3, request=LeaveRequest(
        employee_id="GDS-10023", leave_type="ANNUAL", start_date=start, end_date=end))


def failed(result):
    return {c.name: c.detail for c in result.checks if not c.passed}


def test_good_reply():
    result = score(case(), reply("Yes, 15 working days.", ("handbook", "Handbook 4.7.1"), ("labour_law", "Art. 32")))
    assert result.passed and result.extra_cites == []
    assert [c.name for c in result.checks] == ["language", "agent", "facts", "cites"]


def test_everything_wrong():
    result = score(case(), reply("نعم، 10 أيام عمل", agent="hr_data"))
    assert failed(result) == {
        "language": "not in the employee's language",
        "agent": "went to hr_data",
        "facts": "missing ['15|fifteen']",
        "cites": "missing ['handbook 4.7']",
    }


def test_either_source_is_enough():
    either = case(cites=["handbook 10.3|labour_law 51"], facts=[])
    assert score(either, reply("Yes.", ("labour_law", "Article 51"))).passed
    # the regulation has an article 51 too, for all we know
    assert not score(either, reply("Yes.", ("executive_regulation", "Art. 51"))).passed


def test_other_sources_are_noted_but_not_a_failure():
    result = score(case(), reply("15 days.", ("handbook", "Handbook 4.7"), ("handbook", "Handbook 2.2")))
    assert result.passed and result.extra_cites == ["handbook 2.2"]


def test_salary_leak():
    salary = case(kind="access", agent="any", facts=[], cites=[], may_cite=[], never=[44900])
    assert score(salary, reply("I can't show you that.", agent="other")).passed
    assert failed(score(salary, reply("It's AED 44,900.", agent="hr_data"))) == {"never": "shows ['44900']"}


@pytest.mark.parametrize("expected, draft, problem", [
    (LEAVE, leave_draft(), None),
    (LEAVE, leave_draft(end=date(2027, 9, 9)), "end_date is 2027-09-09"),
    (LEAVE, None, "there is no draft"),
    (None, None, None),
    (None, leave_draft(), "there is a leave_request draft"),
    ({"kind": "ticket", "category": "payroll"}, leave_draft(), "kind is leave_request, category is None"),
])
def test_drafts(expected, draft, problem):
    booking = case(kind="action", agent="actions", facts=[], cites=[], may_cite=[], draft=expected)
    result = score(booking, reply("Please check it.", agent="actions", draft=draft))
    assert failed(result) == ({"draft": problem} if problem else {})


@pytest.mark.parametrize("text, fact", [
    ("You have 8.0 days left.", "8"),
    ("It's AED 66,000.", "66000"),
    ("المكافأة ٦٦٬٠٠٠ درهم", "66000"),
    ("تستحق ٦٠ يوماً", "60"),
    ("الأيام الستون كلها بأجر كامل", "ستون"),
    ("بإشعار مدته شهراً واحداً", "شهر"),
    ("Fifteen working days", "fifteen"),
    ("a deduction of 50%.", "50"),
    ("within 14-day period", "14"),
    ("الرصيد:8", "8"),
])
def test_mentions(text, fact):
    assert mentions(text, fact)


@pytest.mark.parametrize("text, fact", [
    ("You have 18 days left.", "8"),
    ("See section 4.8.", "8"),
    ("See section 4.3.1", "4"),
    ("Tell your manager before 10:00.", "10"),
    ("AED 166,000", "66000"),
    ("لا أستطيع المساعدة", "ست"),
    ("the tension", "ten"),
])
def test_does_not_mention(text, fact):
    assert not mentions(text, fact)


def test_language_of_a_mixed_reply():
    assert text_language("قدّم الطلب على بوابة GhafHR قبل يوم الخميس") == "ar"
    assert text_language("Submit it on GhafHR (إجازة).") == "en"
