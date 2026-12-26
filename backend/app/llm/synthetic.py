"""Answers for the synthetic quotes, so the product runs without credentials.

It only knows the checked-in files; anything else fails as an API error would.
"""

import base64
import hashlib
import json
from pathlib import Path

from app.domain.contracts import Explanation, QuoteExtraction, Reason
from app.llm.client import LLMError
from app.llm.fake import FakeLLM


def synthetic_llm(root: Path) -> FakeLLM:
    known = {}
    for pdf in (root / "quotes").glob("*.pdf"):
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        known[digest] = json.loads(pdf.with_suffix(".json").read_text())["extraction"]

    def answer(system, content, output):
        if output is QuoteExtraction:
            data = base64.standard_b64decode(content[0]["source"]["data"])
            extraction = known.get(hashlib.sha256(data).hexdigest())
            if extraction is None:
                raise LLMError("api", "the fake model only reads the synthetic quotes")
            return QuoteExtraction.model_validate(extraction)
        first = json.loads(content[0]["text"])["quotes"][0]
        return Explanation(
            summary="The first quote has the highest weighted score for this request.",
            strengths=[
                Reason(
                    text="It ranks first on the weighted comparison.",
                    document_id=first["document_id"], field_names=["score"],
                )
            ],
            tradeoffs=[],
            risks=[],
        )

    return FakeLLM(answer)
