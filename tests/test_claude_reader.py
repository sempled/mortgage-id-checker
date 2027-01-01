"""Runs the real Anthropic SDK against a fake HTTP server, so no key or network is needed."""

import json

import anthropic
import httpx2
import pytest

from id_checker.images import PreparedImage
from id_checker.readers import ClaudeReader, ReadingError

IMAGE = PreparedImage(jpeg=b"jpeg bytes", source_sha256="")


def reader(handler):
    client = anthropic.Anthropic(
        api_key="test",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    return ClaudeReader(client)


def message(text, stop_reason="end_turn"):
    return httpx2.Response(
        200,
        json={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        },
    )


def test_request_and_response(passport):
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return message(passport.model_dump_json())

    assert reader(handler).read(IMAGE) == passport
    assert sent["model"] == "claude-opus-5-6"
    assert sent["messages"][0]["content"][0]["type"] == "image"
    schema = sent["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False
    assert sent["output_config"]["effort"] == "medium"


@pytest.mark.parametrize(
    "response",
    [
        message("", "refusal"),
        message("", "schema_enforcement_failed"),
        message('{"document_type": "uk_pass', "max_tokens"),
        httpx2.Response(401, json={"error": {"type": "authentication_error", "message": "no"}}),
        httpx2.Response(429, json={"error": {"type": "rate_limit_error", "message": "no"}}),
        httpx2.Response(500, json={"error": {"type": "api_error", "message": "no"}}),
    ],
    ids=["refusal", "schema", "cut short", "bad key", "rate limit", "server error"],
)
def test_failures_never_produce_a_reading(response):
    with pytest.raises(ReadingError):
        reader(lambda request: response).read(IMAGE)
