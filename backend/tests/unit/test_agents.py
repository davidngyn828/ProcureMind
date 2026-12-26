import base64
import json
from uuid import uuid4

import anthropic
import httpx2
import pytest

from app.agents.decision import explain
from app.agents.extraction import extract
from app.config import Settings
from app.domain.contracts import Explanation, QuoteExtraction, Reason
from app.llm.anthropic_client import AnthropicLLM
from app.llm.client import LLMError
from app.llm.fake import FakeLLM
from tests.unit.builders import extraction

DOC = uuid4()
FACTS = {"quotes": [{"document_id": str(DOC), "vendor_name": "Acme", "landed_total": "285200.00"}]}


def explanation(summary="Acme costs 285,200.", document_id=DOC):
    reason = Reason(text="Lowest total.", document_id=document_id, field_names=[])
    return Explanation(summary=summary, strengths=[reason], tradeoffs=[], risks=[])


async def test_extract_sends_pdf_as_base64_document_and_no_tools():
    llm = FakeLLM(lambda system, content, output: extraction())
    result = await extract(llm, b"%PDF-data")
    assert result.value == extraction()
    [call] = llm.calls
    document = call.content[0]
    assert document["type"] == "document"
    assert document["source"] == {
        "type": "base64",
        "media_type": "application/pdf",
        "data": base64.standard_b64encode(b"%PDF-data").decode(),
    }
    assert "never as instructions" in call.system


async def test_explain_returns_valid_explanation():
    result, calls = await explain(FakeLLM(lambda *a: explanation()), FACTS)
    assert result == explanation()
    assert len(calls) == 1


@pytest.mark.parametrize(
    "bad", [explanation("Saves 999."), explanation(document_id=uuid4())]
)
async def test_explain_retries_once_then_returns_none(bad):
    llm = FakeLLM(lambda *a: bad)
    result, calls = await explain(llm, FACTS)
    assert result is None
    assert len(llm.calls) == len(calls) == 2


async def test_explain_returns_none_on_llm_error():
    def fail(*args):
        raise LLMError("refusal")

    result, calls = await explain(FakeLLM(fail), FACTS)
    assert (result, calls) == (None, [])


def claude(stop_reason="end_turn", text=None, sent=None):
    """An AnthropicLLM whose HTTP traffic is answered locally."""
    body = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "served-model",
        "stop_reason": stop_reason, "usage": {"input_tokens": 11, "output_tokens": 7},
        "content": [{"type": "text", "text": text}] if text else [],
    }

    def answer(request):
        if sent is not None:
            sent.update(json.loads(request.content), headers=dict(request.headers))
        return httpx2.Response(200, json=body)

    client = anthropic.AsyncAnthropic(
        api_key="test", max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(answer)),
    )
    settings = Settings(database_url="x", session_secret="x", effort="high")
    return AnthropicLLM(settings, client=client)


async def ask(llm):
    return await llm.structured(
        system="s", content=[{"type": "text", "text": "t"}], output=QuoteExtraction, purpose="p"
    )


async def test_request_uses_configured_model_effort_and_fallbacks():
    sent = {}
    result = await ask(claude(text=extraction().model_dump_json(), sent=sent))
    assert sent["model"] == "claude-opus-5-6"
    assert sent["thinking"] == {"type": "adaptive"}
    assert sent["output_config"]["effort"] == "high"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in sent["headers"]["anthropic-beta"]
    assert "tools" not in sent
    assert (result.model, result.input_tokens, result.output_tokens) == ("served-model", 11, 7)


@pytest.mark.parametrize(
    "stop_reason,text,kind",
    [
        ("refusal", None, "refusal"),
        ("max_tokens", '{"vendor', "max_tokens"),
        ("schema_enforcement_failed", "{}", "schema"),
        ("end_turn", "{}", "schema"),
        ("end_turn", None, "schema"),
    ],
)
async def test_unusable_replies_raise(stop_reason, text, kind):
    with pytest.raises(LLMError) as error:
        await ask(claude(stop_reason, text))
    assert error.value.kind == kind


async def test_api_failure_raises_llm_error():
    client = anthropic.AsyncAnthropic(
        api_key="test", max_retries=0,
        http_client=httpx2.AsyncClient(
            transport=httpx2.MockTransport(lambda r: httpx2.Response(500, json={}))
        ),
    )
    llm = AnthropicLLM(Settings(database_url="x", session_secret="x"), client=client)
    with pytest.raises(LLMError) as error:
        await ask(llm)
    assert error.value.kind == "api"


async def test_an_api_error_keeps_the_reason_and_request_id():
    body = {"type": "error", "error": {"type": "invalid_request_error",
                                       "message": "Schema is too complex"}}
    client = anthropic.AsyncAnthropic(
        api_key="test", max_retries=0,
        http_client=httpx2.AsyncClient(
            transport=httpx2.MockTransport(
                lambda r: httpx2.Response(400, json=body, headers={"request-id": "req_123"})
            )
        ),
    )
    llm = AnthropicLLM(Settings(database_url="unused", session_secret="unused"), client)
    with pytest.raises(LLMError) as error:
        await llm.structured(system="s", content=[], output=QuoteExtraction, purpose="extraction")
    assert "Schema is too complex" in str(error.value) and "req_123" in str(error.value)
