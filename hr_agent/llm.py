"""The only module that talks to the model provider (Anthropic).

Callers hand over a system prompt, a question, some tools and the Pydantic model
they want back. A PDF can go along with the question. The provider's message format
(tool_use / tool_result blocks, stop reasons) stays in here, so moving to another
provider means rewriting this file and nothing else.
"""

import base64
import json
import logging
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from hr_agent.config import Settings, get_settings
from hr_agent.tools.base import RequestContext, Tool

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(RuntimeError):
    pass


def _tool_spec(tool: Tool) -> dict:
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": anthropic.transform_schema(tool.args_model),
        "strict": True,
    }


def _to_text(result: Any) -> str:
    if isinstance(result, BaseModel):
        return result.model_dump_json()
    if isinstance(result, list):
        return json.dumps([r.model_dump() if isinstance(r, BaseModel) else r for r in result],
                          ensure_ascii=False, default=str)
    return json.dumps(result, ensure_ascii=False, default=str)


def _with_pdf(text: str, pdf: bytes) -> list[dict]:
    """The API reads the text of a PDF and looks at the pages too, so scans work."""
    data = base64.standard_b64encode(pdf).decode("ascii")
    return [
        {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}},
        {"type": "text", "text": text},
    ]


class LLM:
    def __init__(self, settings: Settings | None = None, client: Any = None):
        self.settings = settings or get_settings()
        if client is None:
            key = self.settings.anthropic_api_key
            client = anthropic.Anthropic(api_key=key.get_secret_value()) if key else anthropic.Anthropic()
        self.client = client
        self.input_tokens = self.output_tokens = 0   # over all calls so far

    def _create(self, **kwargs):
        s = self.settings
        extra = {}
        if s.llm_refusal_fallback:
            # if the model declines (safety classifier), the API retries on a fallback model
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        try:
            response = self.client.beta.messages.create(
                model=s.llm_model,
                max_tokens=s.llm_max_tokens,
                **extra,
                **kwargs,
            )
        except anthropic.AnthropicError as e:
            # no credit left, too many requests, no connection, ...
            raise LLMError(f"The model provider returned an error: {e}") from e
        if response.usage:
            self.input_tokens += response.usage.input_tokens
            self.output_tokens += response.usage.output_tokens
        return response

    def run(
        self,
        *,
        system: str,
        user_message: str,
        output: type[T],
        tools: list[Tool],
        ctx: RequestContext,
        pdf: bytes | None = None,
    ) -> T:
        """Tool loop: call the model, run any tools it asks for, repeat until it
        returns a final answer matching `output`."""
        by_name = {t.name: t for t in tools}
        tool_specs = {"tools": [_tool_spec(t) for t in tools]} if tools else {}
        content = _with_pdf(user_message, pdf) if pdf else user_message
        messages: list[dict] = [{"role": "user", "content": content}]
        output_config = {
            "effort": self.settings.llm_effort,
            "format": {"type": "json_schema", "schema": anthropic.transform_schema(output)},
        }

        for step in range(self.settings.llm_max_steps):
            response = self._create(
                system=system,
                messages=messages,
                output_config=output_config,
                **tool_specs,
            )
            log.debug("step %d stop_reason=%s usage=%s", step, response.stop_reason, response.usage)

            # keep the whole content (thinking blocks included) so the next call sees it unchanged
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "refusal":
                raise LLMError("The model declined to answer this request.")
            if response.stop_reason == "max_tokens":
                raise LLMError("Reply was cut off (max_tokens). Raise LLM_MAX_TOKENS.")
            if response.stop_reason == "pause_turn":
                continue

            calls = [b for b in response.content if b.type == "tool_use"]
            if not calls:
                text = "".join(b.text for b in response.content if b.type == "text")
                try:
                    return output.model_validate_json(text)
                except ValidationError as e:
                    raise LLMError(f"Model reply didn't match {output.__name__}: {e}") from e

            results = []
            for call in calls:
                results.append(self._run_tool(by_name, call, ctx))
            messages.append({"role": "user", "content": results})

        raise LLMError(f"No final answer after {self.settings.llm_max_steps} steps.")

    def _run_tool(self, by_name: dict[str, Tool], call: Any, ctx: RequestContext) -> dict:
        tool = by_name.get(call.name)
        log.info("tool %s %s", call.name, call.input)
        if tool is None:
            content, is_error = f"Unknown tool: {call.name}", True
        else:
            try:
                content, is_error = _to_text(tool.run(ctx, call.input)), False
            except ValidationError as e:
                content, is_error = f"Invalid arguments: {e.errors(include_url=False)}", True
            except Exception as e:
                # The model gets a short message; the details go to the log.
                log.exception("tool %s failed", call.name)
                content, is_error = f"{call.name} failed: {type(e).__name__}", True
        return {"type": "tool_result", "tool_use_id": call.id, "content": content, "is_error": is_error}
