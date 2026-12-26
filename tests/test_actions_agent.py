"""The actions agent with a scripted model and the real prepare tools."""

import json
from datetime import date

import pytest

from hr_agent.agents import actions as actions_agent
from hr_agent.db.connection import employee_session
from hr_agent.schemas import LeaveDraft, Question, TicketDraft
from hr_agent.tools import actions as actions_tools
from tests.fakes import final, make_llm, reply, tool_use

pytestmark = pytest.mark.usefixtures("db_available")

LEAVE = {"leave_type": "ANNUAL", "start_date": "2026-12-28", "end_date": "2026-12-30"}
WEEKEND = {"leave_type": "ANNUAL", "start_date": "2026-12-19", "end_date": "2026-12-20"}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(actions_tools, "_today", lambda: date(2026, 12, 15))


def ask(*tool_calls, text="I'd like some leave", answer="Here is the draft."):
    """The model makes these tool calls one after the other, then answers."""
    llm, client = make_llm([
        *(reply(tool_use(name, args), stop="tool_use") for name, args in tool_calls),
        final(answer=answer, language="en", citations=[]),
    ])
    return actions_agent.run(Question(text=text, employee_id="GDS-10023"), llm), client


def test_leave_draft_comes_back_unsaved():
    result, _ = ask(("prepare_leave_request", LEAVE))
    assert result.agent == "actions"
    assert isinstance(result.draft, LeaveDraft)
    assert result.draft.days == 3
    assert result.draft.request.employee_id == "GDS-10023"
    with employee_session("GDS-10023") as cur:
        cur.execute("SELECT count(*) AS n FROM leave_requests WHERE source = 'agent' AND start_date = '2026-12-28'")
        assert cur.fetchone()["n"] == 0


def test_ticket_draft():
    result, _ = ask(("prepare_ticket", {"category": "documents", "subject": "Salary certificate",
                                        "description": "For a bank loan"}))
    assert isinstance(result.draft, TicketDraft)
    assert result.draft.request.priority == "normal"


def test_problem_goes_to_the_model_and_leaves_no_draft():
    result, client = ask(("prepare_leave_request", LEAVE), ("prepare_leave_request", WEEKEND))
    told = json.loads(client.calls[2]["messages"][-1]["content"][0]["content"])
    assert "weekend" in told["problem"]
    assert result.draft is None


def test_no_tool_call_means_no_draft():
    result, _ = ask(answer="Your leave has been submitted!")
    assert result.draft is None


def test_drafts_are_not_shared_between_questions():
    first, _ = ask(("prepare_leave_request", LEAVE))
    second, _ = ask()
    assert first.draft is not None and second.draft is None


def test_drops_a_law_it_never_read():
    cited = [{"source": "labour_law", "reference": "Art. 31"}, {"source": "handbook", "reference": "Handbook 4.1.2"}]
    llm, _ = make_llm([final(answer="Here is the draft.", language="en", citations=cited)])
    result = actions_agent.run(Question(text="Some leave please", employee_id="GDS-10023"), llm)
    assert [c.source for c in result.answer.citations] == ["handbook"]


def test_has_no_tool_that_saves():
    _, client = ask()
    names = {t["name"] for t in client.calls[0]["tools"]}
    assert names == {"get_my_leave_balance", "prepare_leave_request", "prepare_ticket"}
