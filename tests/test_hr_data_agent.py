"""The HR-data agent with a scripted model and the real tools."""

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


def test_only_has_tools_that_read():
    _, client = ask({"year": 2026})
    assert [t["name"] for t in client.calls[0]["tools"]] == ["get_my_leave_balance", "query_my_records"]


def ask_with_sql(*queries):
    """The model tries these one after the other, then answers."""
    llm, client = make_llm([
        *(reply(tool_use("query_my_records", {"sql": sql}), stop="tool_use") for sql in queries),
        final(answer="Your basic salary is AED 14,600.", language="en",
              citations=[{"source": "hr_database", "reference": "current_salary", "quote": None}]),
    ])
    result = hr_data.run(Question(text="What is my basic salary?", employee_id="GDS-10023"), llm)
    seen = [json.loads(call["messages"][-1]["content"][0]["content"]) for call in client.calls[1:]]
    return result, seen


def test_looks_up_the_salary():
    result, [seen] = ask_with_sql("SELECT basic FROM current_salary")
    assert seen == {"columns": ["basic"], "rows": [["14600.00"]]}
    assert result.answer.citations[0].reference == "current_salary"


def test_can_fix_its_query():
    _, seen = ask_with_sql("SELECT basic_salary FROM current_salary", "SELECT basic FROM current_salary")
    assert seen[0] == {"problem": 'column "basic_salary" does not exist'}
    assert seen[1]["rows"] == [["14600.00"]]


def test_a_tricked_model_still_gets_nothing():
    _, seen = ask_with_sql("SELECT set_config('app.employee_id', 'GDS-10001', true), total FROM current_salary",
                           "SELECT total FROM current_salary WHERE employee_id = 'GDS-10001'")
    assert "isn't allowed" in seen[0]["problem"]
    assert seen[1]["rows"] == []
