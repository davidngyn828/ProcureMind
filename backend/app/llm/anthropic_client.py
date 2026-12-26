import time

import anthropic
from pydantic import ValidationError

from app.config import Settings
from app.llm.client import LLMError, LLMResult

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicLLM:
    def __init__(self, settings: Settings, client: anthropic.AsyncAnthropic | None = None):
        self.model = settings.model
        self.effort = settings.effort
        self.client = client or anthropic.AsyncAnthropic()

    async def structured(self, *, system, content, output, purpose):
        started = time.monotonic()
        try:
            response = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": content}],
                thinking={"type": "adaptive"},
                output_config={
                    "effort": self.effort,
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(output),
                    },
                },
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APIStatusError as error:
            detail = f"HTTP {error.status_code} (request {error.request_id}): {error.message}"
            raise LLMError("api", detail[:500]) from error
        except anthropic.AnthropicError as error:  # connection, timeout, missing credentials
            raise LLMError("api", type(error).__name__) from error

        # Check why it stopped before trusting any content.
        if response.stop_reason == "refusal":
            raise LLMError("refusal")
        if response.stop_reason == "max_tokens":
            raise LLMError("max_tokens")
        if response.stop_reason != "end_turn":
            raise LLMError("schema", str(response.stop_reason))
        text = next((b.text for b in reversed(response.content) if b.type == "text"), "")
        try:
            value = output.model_validate_json(text)
        except ValidationError as error:
            raise LLMError("schema", "reply did not match the contract") from error
        return LLMResult(
            value=value,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            latency_ms=int((time.monotonic() - started) * 1000),
        )
