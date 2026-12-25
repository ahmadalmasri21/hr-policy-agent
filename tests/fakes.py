"""A stand-in for the Anthropic client that plays back scripted replies."""

import json
from types import SimpleNamespace as NS

from hr_agent.llm import LLM


def text(s):
    return NS(type="text", text=s)


def tool_use(name, args, id_="tu_1"):
    return NS(type="tool_use", id=id_, name=name, input=args)


def reply(*blocks, stop="end_turn"):
    return NS(content=list(blocks), stop_reason=stop, usage=None)


def final(**fields):
    """The model's last message: the output schema as JSON."""
    return reply(text(json.dumps(fields, ensure_ascii=False)))


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kwargs):
        # copy, the loop keeps appending to the same list
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.replies.pop(0)


def make_llm(replies):
    client = FakeClient(replies)
    return LLM(client=client), client
