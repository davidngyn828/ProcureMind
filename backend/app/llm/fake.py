"""A stand-in model for tests and for running without credentials."""

import inspect
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from app.llm.client import LLMResult


@dataclass
class Call:
    system: str
    content: list[dict]
    output: type
    purpose: str


class FakeLLM:
    model = "fake"

    def __init__(self, handler: Callable[[str, list[dict], type], BaseModel]):
        self.handler = handler
        self.calls: list[Call] = []

    async def structured(self, *, system, content, output, purpose):
        self.calls.append(Call(system, content, output, purpose))
        value = self.handler(system, content, output)
        if inspect.isawaitable(value):
            value = await value
        return LLMResult(value, self.model, 0, 0, 0)
