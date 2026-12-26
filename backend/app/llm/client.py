from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
ErrorKind = Literal["refusal", "max_tokens", "schema", "api"]


@dataclass
class LLMResult[T]:
    value: T
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class LLMError(Exception):
    def __init__(self, kind: ErrorKind, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind


class LLMClient(Protocol):
    model: str

    async def structured(
        self, *, system: str, content: list[dict], output: type[T], purpose: str
    ) -> LLMResult[T]: ...
