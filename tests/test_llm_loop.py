"""The tool loop in llm.py, with a fake client instead of the real API."""

import base64

import anthropic
import pytest

from hr_agent.llm import LLMError
from hr_agent.schemas import Answer
from hr_agent.tools.base import RequestContext, Tool
from hr_agent.tools.leave import LeaveBalanceArgs
from tests.fakes import make_llm, reply, text, tool_use


@pytest.fixture
def seen():
    return []


@pytest.fixture
def fake_tool(seen):
    def fn(ctx, args):
        seen.append((ctx.employee_id, args))
        return {"available": 8.0}
    return Tool("get_my_leave_balance", "test", LeaveBalanceArgs, fn)


FINAL = '{"answer": "You have 8 days.", "language": "en", "citations": [{"source": "hr_database", "reference": "leave_balances 2026", "quote": null}]}'


def test_tool_then_answer(fake_tool, seen):
    llm, client = make_llm([
        reply(tool_use("get_my_leave_balance", {"year": 2026, "leave_type": "ANNUAL"}), stop="tool_use"),
        reply(text(FINAL)),
    ])
    answer = llm.run(system="s", user_message="q", output=Answer, tools=[fake_tool],
                     ctx=RequestContext("GDS-10023"))
    assert answer.answer == "You have 8 days."
    assert seen[0][0] == "GDS-10023"
    # second call carries the tool result back
    last = client.calls[1]["messages"][-1]["content"][0]
    assert last["type"] == "tool_result" and not last["is_error"]


def test_bad_args_go_back_as_error(fake_tool, seen):
    llm, client = make_llm([
        reply(tool_use("get_my_leave_balance", {"employee_id": "GDS-10001"}), stop="tool_use"),
        reply(text(FINAL)),
    ])
    llm.run(system="s", user_message="q", output=Answer, tools=[fake_tool], ctx=RequestContext("GDS-10023"))
    assert seen == []
    assert client.calls[1]["messages"][-1]["content"][0]["is_error"]


def test_unknown_tool(fake_tool):
    llm, client = make_llm([reply(tool_use("drop_tables", {}), stop="tool_use"), reply(text(FINAL))])
    llm.run(system="s", user_message="q", output=Answer, tools=[fake_tool], ctx=RequestContext("GDS-10023"))
    assert client.calls[1]["messages"][-1]["content"][0]["is_error"]


def test_refusal_raises(fake_tool):
    llm, _ = make_llm([reply(stop="refusal")])
    with pytest.raises(LLMError):
        llm.run(system="s", user_message="q", output=Answer, tools=[fake_tool], ctx=RequestContext("GDS-10023"))


def test_step_limit(fake_tool):
    loop = [reply(tool_use("get_my_leave_balance", {}), stop="tool_use") for _ in range(20)]
    llm, _ = make_llm(loop)
    with pytest.raises(LLMError, match="No final answer"):
        llm.run(system="s", user_message="q", output=Answer, tools=[fake_tool], ctx=RequestContext("GDS-10023"))


def test_pdf_goes_before_the_question():
    llm, client = make_llm([reply(text(FINAL))])
    llm.run(system="s", user_message="q", output=Answer, tools=[], ctx=RequestContext("GDS-10023"), pdf=b"%PDF-1.7 test")
    document, question = client.calls[0]["messages"][0]["content"]
    assert document["type"] == "document"
    assert document["source"]["media_type"] == "application/pdf"
    assert base64.b64decode(document["source"]["data"]) == b"%PDF-1.7 test"
    assert question == {"type": "text", "text": "q"}


def test_without_a_pdf_the_message_is_plain_text():
    llm, client = make_llm([reply(text(FINAL))])
    llm.run(system="s", user_message="q", output=Answer, tools=[], ctx=RequestContext("GDS-10023"))
    assert client.calls[0]["messages"][0]["content"] == "q"


def test_provider_errors_become_ours():
    llm, client = make_llm([])

    def fail(**kwargs):
        raise anthropic.AnthropicError("credit balance is too low")
    client.beta.messages.create = fail
    with pytest.raises(LLMError, match="credit balance"):
        llm.run(system="s", user_message="q", output=Answer, tools=[], ctx=RequestContext("GDS-10023"))
