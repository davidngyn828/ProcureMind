import pytest
from pydantic import ValidationError

from app.domain.contracts import QuoteExtraction, SourcedText
from tests.unit.builders import extraction


def test_every_field_is_required_and_no_extras_are_allowed():
    schema = QuoteExtraction.model_json_schema()
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["additionalProperties"] is False
    with pytest.raises(ValidationError):
        SourcedText(raw_text=None, quote=None, page=None)
    with pytest.raises(ValidationError):
        QuoteExtraction(**extraction().model_dump(), surprise=1)
