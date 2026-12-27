import asyncio
import json

import httpx
import pytest

from genie.intent import interpret
from genie.planner import plan


URL = "https://model.example.test/v1/chat/completions"


def call(args, name="search_restaurants"):
    return {"type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("GENIE_MODEL", "test-model")
    monkeypatch.setenv("GENIE_MODEL_KEY", "test-key")
    monkeypatch.setenv("GENIE_MODEL_URL", URL)
    requests = []
    replies = []

    def respond(request):
        requests.append(request)
        reply = replies.pop()
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return httpx.Response(reply)
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": reply}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(
        transport=httpx.MockTransport(respond), **kwargs,
    ))
    return requests, replies


def test_only_forced_search_and_no_private_state(provider):
    requests, replies = provider
    text = "Find me chicken biryani in half an hour"
    parsed = interpret(text) | {"session": "private-session"}
    original = parsed["filters"].copy()
    replies.append([call({"food": "chicken biryani", "max_eta": 30})])
    result = asyncio.run(plan(text, parsed))
    assert result == parsed | {"filters": {"food": "chicken biryani", "max_eta": 30}}
    assert parsed["filters"] == original
    request, = requests
    assert str(request.url) == URL and request.headers["Authorization"] == "Bearer test-key"
    payload = json.loads(request.content)
    assert b"private-session" not in request.content
    assert payload["messages"][-1] == {"role": "user", "content": text}
    assert payload["model"] == "test-model"
    assert payload["parallel_tool_calls"] is False
    tool, = payload["tools"]
    assert tool["function"]["name"] == payload["tool_choice"]["function"]["name"] == "search_restaurants"
    assert tool["function"]["parameters"]["additionalProperties"] is False


def test_order_cannot_drop_constraints_or_change_action(provider):
    _, replies = provider
    parsed = {"action": "order", "filters": {
        "diet": "jain", "max_eta": 20, "max_price": 300, "quantity": 2,
        "spice": 4, "allergens": ["soy"], "food": "paneer biryani",
    }}
    replies.append([call({"diet": "nonveg", "max_eta": 50, "max_price": 999,
                          "quantity": 1, "spice": 2, "allergens": ["egg"], "food": "biryani"})])
    result = asyncio.run(plan("order paneer biryani", parsed))
    assert result == {"action": "order", "filters": parsed["filters"] | {"allergens": ["egg", "soy"]}}


@pytest.mark.parametrize("reply", [
    503, httpx.ReadTimeout("timed out"), [], [call({}), call({})],
    [call({}, "place_order")], [call({"confirmed": True})],
    [call({"max_price": "300"})], [call({"quantity": 0})],
    [call({"allergens": ["unknown"]})], [{"type": "function"}],
])
def test_failed_or_untrusted_tool_calls_use_local_parse(provider, reply):
    _, replies = provider
    replies.append(reply)
    parsed = {"action": "search", "filters": {"food": "chicken"}}
    assert asyncio.run(plan("chicken", parsed)) is parsed


def test_no_network_for_incomplete_config_or_other_actions(provider, monkeypatch):
    requests, _ = provider
    for action in ["confirm", "cancel", "add_to_cart", "preview", "track", "clarify"]:
        parsed = {"action": action}
        assert asyncio.run(plan("yes", parsed)) is parsed
    parsed = {"action": "search", "filters": {}}
    for name in ["GENIE_MODEL_KEY", "GENIE_MODEL", "GENIE_MODEL_URL"]:
        with monkeypatch.context() as patch:
            patch.delenv(name)
            assert asyncio.run(plan("chicken", parsed)) is parsed
    monkeypatch.setenv("GENIE_MODEL_URL", "http://model.example.test")
    assert asyncio.run(plan("chicken", parsed)) is parsed
    assert not requests
