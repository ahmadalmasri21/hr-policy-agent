"""What a tool looks like, independent of any LLM provider.

The model only fills `args`. Who is asking (the employee id) travels in
`RequestContext`, which the app builds from the login, so the model can't
ask for someone else's data by putting a different id in the arguments.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel


@dataclass(frozen=True)
class RequestContext:
    employee_id: str


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    fn: Callable[[RequestContext, Any], Any]

    def run(self, ctx: RequestContext, raw_args: dict) -> Any:
        args = self.args_model.model_validate(raw_args)
        return self.fn(ctx, args)
