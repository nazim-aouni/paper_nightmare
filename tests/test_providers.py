"""Adapters against fake servers: request shape, parsing, retries and repair."""

import json
import threading
import time

import httpx
import pytest

from paper_nightmare import providers
from paper_nightmare.config import models
from paper_nightmare.providers import (
    Cancelled,
    Paper,
    ProviderError,
    Reply,
    Request,
    UsageLimit,
    complete,
    parse_json,
)

SCHEMA = {"type": "object", "properties": {"answer": {"type": "integer"}}, "required": ["answer"], "additionalProperties": False}
GOOD = '{"answer": 4}'
M = models()


@pytest.fixture
def http(monkeypatch):
    for name in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setenv(name, "test-key")
    calls, answers = [], []

    def post(url, headers, json, timeout):
        calls.append((url, headers, json))
        status, body = answers.pop(0) if len(answers) > 1 else answers[0]
        return httpx.Response(status, json=body)

    monkeypatch.setattr(providers.httpx, "post", post)
    monkeypatch.setattr(threading.Event, "wait", lambda self, timeout=None: self.is_set())
    return calls, answers


@pytest.fixture
def paper(tmp_path):
    path = tmp_path / "p.pdf"
    path.write_bytes(b"%PDF-1.4 fake")
    return Paper("Text of the paper", path)


ANSWERS = {
    "gemini:gemini-4-hydrogen": {"steps": [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": GOOD}]}],
                                 "usage": {"total_input_tokens": 10, "total_output_tokens": 3, "total_thought_tokens": 4}},
    "openai:gpt-6.3-astra": {"model": "gpt-6.3-astra", "output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": GOOD}]}],
                             "usage": {"input_tokens": 10, "output_tokens": 7}},
    "openrouter:z-ai/glm-5.3:free": {"model": "z-ai/glm-5.3:free", "choices": [{"message": {"content": f"```json\n{GOOD}\n```"}}],
                                     "usage": {"prompt_tokens": 10, "completion_tokens": 7}},
    "ollama:qwen3.5:4b": {"message": {"content": GOOD}, "prompt_eval_count": 10, "eval_count": 7},
}


@pytest.mark.parametrize("model_id", ANSWERS)
def test_adapter(http, paper, model_id):
    calls, answers = http
    answers.append((200, ANSWERS[model_id]))
    reply = complete(M[model_id], Request("Question?", SCHEMA, paper))
    assert (reply.data, reply.tokens_in, reply.tokens_out) == ({"answer": 4}, 10, 7)
    sent = json.dumps(calls[0][2])
    assert ("Text of the paper" in sent) != M[model_id].pdf  # the PDF or the text, never both
    assert "Question?" in sent and "test-key" not in calls[0][0]


def test_retry_then_limit(http):
    calls, answers = http
    answers[:] = [(503, {}), (200, ANSWERS["ollama:qwen3.5:4b"])]
    assert complete(M["ollama:qwen3.5:4b"], Request("Q", SCHEMA)).data == {"answer": 4}
    answers[:] = [(429, {"error": "slow down"})]
    with pytest.raises(UsageLimit):
        complete(M["openrouter:z-ai/glm-5.3:free"], Request("Q", SCHEMA))
    answers[:] = [(400, {"error": "bad"})]
    before = len(calls)
    with pytest.raises(ProviderError):
        complete(M["gemini:gemini-4-hydrogen"], Request("Q", SCHEMA))
    assert len(calls) == before + 1  # a wrong request is not repeated


def test_cancel(http):
    http[1].append((503, {}))
    request = Request("Q", SCHEMA)
    request.cancel.set()
    with pytest.raises(Cancelled):
        complete(M["ollama:qwen3.5:4b"], request)


def test_missing_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ProviderError, match="GEMINI_API_KEY"):
        complete(M["gemini:gemini-4-hydrogen"], Request("Q", SCHEMA))


def test_repair_and_redaction(monkeypatch):
    monkeypatch.setattr(providers, "_operator_emails", lambda: ["person@example.org"])
    seen, replies = [], [{"answer": "four"}, {"answer": 4}]

    def adapter(model, request):
        seen.append(request.prompt)
        return Reply(replies.pop(0), cost=1.0)

    monkeypatch.setitem(providers.ADAPTERS, "ollama", adapter)
    reply = complete(M["ollama:qwen3.5:4b"], Request("Q", SCHEMA))
    assert reply.data == {"answer": 4} and reply.cost == 2.0 and "could not be used" in seen[1]
    assert providers._redact({"a": ["Written by PERSON@example.org"]}) == {"a": ["Written by [removed]"]}


def test_small_slips_are_forgiven():
    schema = {"type": "object", "properties": {"items": {"type": "array", "maxItems": 2, "items": SCHEMA}}}
    value = {"items": [{"answer": 1, "extra": "x"}, {"answer": 2}, {"answer": 3}], "note": "hi"}
    assert providers.fit(value, schema) == {"items": [{"answer": 1}, {"answer": 2}]}


def test_parse_json():
    assert parse_json('Here it is:\n{"a": "x } y"} thanks') == {"a": "x } y"}
    with pytest.raises(ValueError):
        parse_json("no json")


def test_subscription_guard(monkeypatch):
    monkeypatch.setattr(providers, "_usage", {"seven_day": (0.95, 1), "five_hour": (0.9, time.time() + 1000)})
    with pytest.raises(UsageLimit, match="five hour"):
        providers._check_subscription()
    assert "seven_day" not in providers._usage  # that window has already reset
