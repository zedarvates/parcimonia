import json

import pytest

from tiberium_ai import document_extraction
from tiberium_ai.local_chat import _request


SOURCE = "Étiquette AC-240. Réception signée le 6 mai."
FIELDS = {"reference": "Référence de l'étiquette", "date": "Date de réception"}


def test_document_request_requires_named_json_fields_and_binds_source_spans(monkeypatch):
    def complete(**kwargs):
        payload = json.loads(_request("local", kwargs["messages"], 100, 0,
                                      response_schema=kwargs["response_schema"]))
        schema = payload["response_format"]["json_schema"]["schema"]
        assert schema["required"] == list(FIELDS)
        assert schema["additionalProperties"] is False
        assert {item["type"] for item in schema["properties"]["reference"]["anyOf"]} == {"null", "object"}
        return {"status": "completed", "response_model": "local", "content": json.dumps({
            "reference": {"valeur": "AC-240", "preuve": "Étiquette AC-240."},
            "date": None,
        })}

    monkeypatch.setattr(document_extraction, "chat_completion", complete)
    report = document_extraction.extract_document_fields(SOURCE, FIELDS, model="local")
    proof = report["fields"]["reference"]["evidence"]
    assert SOURCE[slice(*proof["char_range"])] == proof["quote"]
    assert SOURCE[slice(*proof["value_char_range"])] == "AC-240"
    assert report["fields"]["date"]["reason"] == "model_abstained"
    assert report["auto_act_allowed"] is False


@pytest.mark.parametrize("value,quote", [
    ("240", "Étiquette AC-240."),
    ("AC-240", "Réception signée le 6 mai."),
    ("AC-240", "Étiquette active AC-240."),
])
def test_abstains_when_citation_or_value_is_not_literal(monkeypatch, value, quote):
    monkeypatch.setattr(document_extraction, "chat_completion", lambda **kwargs: {
        "status": "completed", "response_model": "local", "content": json.dumps({
            "reference": {"valeur": value, "preuve": quote}, "date": None,
        }),
    })
    report = document_extraction.extract_document_fields(SOURCE, FIELDS, model="local")
    assert report["fields"]["reference"] == {
        "status": "abstained", "reason": "unverified_citation", "value": None,
    }


@pytest.mark.parametrize("status,model,content,reason", [
    ("completed", "local", '{"date":null,"date":null}', "invalid_json"),
    ("completed", "local", '{"date":null}', "invalid_document_shape"),
    ("completed", "other", '{"reference":null,"date":null}', "unexpected_response_model"),
    ("truncated", "local", '{"date":', "completion_truncated"),
])
def test_abstains_on_invalid_document_response(monkeypatch, status, model, content, reason):
    monkeypatch.setattr(document_extraction, "chat_completion", lambda **kwargs: {
        "status": status, "response_model": model, "content": content,
    })
    report = document_extraction.extract_document_fields(SOURCE, FIELDS, model="local")
    assert report["status"] == "abstained"
    assert all(row["value"] is None and row["reason"] == reason for row in report["fields"].values())
