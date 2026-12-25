"""Routing with a scripted model. No database needed, the agents answer without tools."""

import pytest

from hr_agent.agents import supervisor
from hr_agent.llm import LLMError
from hr_agent.schemas import Question
from tests.fakes import final, make_llm, reply


def routed(agent, language="en"):
    return final(agent=agent, language=language, reason="test")


def handle(text, *replies):
    llm, client = make_llm(replies)
    return supervisor.handle(Question(text=text, employee_id="GDS-10023"), llm), client


def tool_names(call):
    return {t["name"] for t in call.get("tools", [])}


@pytest.mark.parametrize("agent, tools", [
    ("hr_data", {"get_my_leave_balance"}),
    ("actions", {"get_my_leave_balance", "prepare_leave_request", "prepare_ticket"}),
])
def test_passes_the_question_to_the_chosen_agent(agent, tools):
    result, client = handle("some question", routed(agent), final(answer="ok", language="en", citations=[]))
    assert result.agent == agent
    routing_call, agent_call = client.calls
    assert tool_names(routing_call) == set()
    assert tool_names(agent_call) == tools
    assert agent_call["messages"][0]["content"] == "some question"


@pytest.mark.parametrize("text, language", [
    ("What is the notice period?", "en"),
    ("ما هي مدة الإشعار؟", "ar"),
])
def test_policy_says_not_yet_without_calling_the_model(text, language):
    result, client = handle(text, routed("policy", language))
    assert result.agent == "policy"
    assert result.answer.language == language
    assert result.answer.citations == []
    assert len(client.calls) == 1   # only the routing call


def test_other_gets_a_fixed_reply():
    result, client = handle("مرحبا", routed("other", "ar"))
    assert result.agent == "other"
    assert result.answer.answer == supervisor.OTHER["ar"]
    assert len(client.calls) == 1


def test_unknown_agent_is_an_error():
    with pytest.raises(LLMError, match="didn't match Route"):
        handle("hi", routed("salary_admin"))


def test_refusal_stops_before_any_agent():
    with pytest.raises(LLMError):
        handle("hi", reply(stop="refusal"))
