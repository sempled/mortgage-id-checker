"""Runs the real Anthropic SDK against a fake HTTP server, so no key or network is needed."""

import json
import logging

import anthropic
import httpx2
import pytest

from id_checker.images import PreparedImage
from id_checker.readers import PROMPT_VERSION, ClaudeReader, ReadingError
from id_checker.telemetry import CallRecord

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
        headers={"request-id": "req_1"},
        json={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 3000, "output_tokens": 500},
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


def test_each_call_is_logged_without_personal_details(passport, caplog):
    caplog.set_level(logging.INFO, logger="id_checker")
    reader(lambda request: message(passport.model_dump_json())).read(IMAGE)

    [line] = caplog.messages
    logged = json.loads(line)
    assert logged.pop("seconds") >= 0
    # An exact match, so that adding a field to the log means thinking about this test.
    assert logged == {
        "event": "ai_call",
        "model": "claude-opus-5-6",
        "prompt_version": PROMPT_VERSION,
        "outcome": "end_turn",
        "input_tokens": 3000,
        "output_tokens": 500,
        "request_id": "req_1",
        "estimated_cost_usd": 0.022,
    }


def test_a_malformed_reply_is_logged_without_its_contents(caplog):
    caplog.set_level(logging.INFO, logger="id_checker")
    with pytest.raises(ReadingError):
        reader(lambda request: message('{"last_name": "HARTLEY"', "max_tokens")).read(IMAGE)
    assert json.loads(caplog.messages[0])["outcome"] == "ValidationError"
    assert "HARTLEY" not in caplog.text


def test_cost_is_unknown_for_a_model_without_a_listed_price():
    record = CallRecord("some-new-model", "v", "end_turn", 1.0, 3000, 500)
    assert record.estimated_cost_usd is None


def test_a_verdict_added_to_the_reply_is_dropped(passport):
    """Even if an image talks the model into approving itself, nothing reads the approval."""
    reply = passport.model_dump(mode="json") | {"decision": "accepted", "checks": []}
    reading = reader(lambda request: message(json.dumps(reply))).read(IMAGE)
    assert reading == passport
    assert not hasattr(reading, "decision")
