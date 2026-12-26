"""The HR-data agent with a scripted model and the real leave balance tool."""

import json

import pytest

from hr_agent.agents import hr_data
from hr_agent.schemas import Question
from tests.fakes import final, make_llm, reply, tool_use

pytestmark = pytest.mark.usefixtures("db_available")

ANSWER = {
    "answer": "You have 8 annual leave days left.",
    "language": "en",
    "citations": [{"source": "hr_database", "reference": "leave_balances 2026", "quote": None}],
}


def ask(args):
    llm, client = make_llm([
        reply(tool_use("get_my_leave_balance", args), stop="tool_use"),
        final(**ANSWER),
    ])
    question = Question(text="How many annual days do I have left?", employee_id="GDS-10023")
    return hr_data.run(question, llm), client


def tool_result(client):
    return client.calls[1]["messages"][-1]["content"][0]


def test_answers_from_the_database():
    result, client = ask({"year": 2026, "leave_type": "ANNUAL"})
    [row] = json.loads(tool_result(client)["content"])
    assert row["available"] == 8.0
    assert result.agent == "hr_data"
    assert result.answer.citations[0].reference == "leave_balances 2026"
    assert result.draft is None


def test_cannot_ask_for_someone_else():
    _, client = ask({"year": 2026, "employee_id": "GDS-10001"})
    assert tool_result(client)["is_error"]
    assert "available" not in tool_result(client)["content"]


def test_drops_a_law_it_never_read():
    law = {"source": "labour_law", "reference": "Art. 31", "quote": None}
    llm, _ = make_llm([final(**ANSWER | {"citations": [*ANSWER["citations"], law]})])
    result = hr_data.run(Question(text="Sick days left?", employee_id="GDS-10023"), llm)
    assert [c.source for c in result.answer.citations] == ["hr_database"]


def test_knows_who_is_asking():
    _, client = ask({"year": 2026})
    assert "You are talking to GDS-10023." in client.calls[0]["system"]


def test_only_sees_the_balance_tool():
    _, client = ask({"year": 2026})
    assert [t["name"] for t in client.calls[0]["tools"]] == ["get_my_leave_balance"]
