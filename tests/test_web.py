"""Real ASGI chat → MCP → commerce requests in one application lifespan."""

import json
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from genie import web
from genie.api import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("GENIE_MODEL_KEY", raising=False)
    with TestClient(create_app("sqlite://", "data")) as client:
        yield client


def account(client):
    response = client.post("/api/eval/token", json={
        "city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 500,
    })
    return {"Authorization": "Bearer " + response.json()["token"]}


def send(client, auth, text):
    with client.stream("POST", "/api/chat", headers=auth, json={"text": text}) as response:
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/x-ndjson"
        assert response.headers["cache-control"] == "no-store"
        events = [json.loads(line) for line in response.iter_lines()]
    assert auth["Authorization"].split()[1] not in json.dumps(events)
    *parts, done = events
    assert set(done) == {"type", "order_id", "pending"} and done["type"] == "done"
    assert type(done["pending"]) is bool
    tools = []
    answer = ""
    for event in parts:
        if event["type"] == "tool":
            assert set(event) == {"type", "tool", "ok", "ms"}
            assert event["ms"] >= 0 and event["ok"] is True
            tools.append(event["tool"])
        else:
            assert event["type"] == "delta"
            answer += event["text"]
    return tools, answer, done


def test_chat_auth_and_validation(client):
    for headers in [{}, {"Authorization": "Bearer invalid"}]:
        assert client.post("/api/chat", headers=headers, json={"text": "cart"}).status_code == 401
    auth = account(client)
    for data in [{"text": " "}, {"text": "yes", "confirmed": True}, {"text": "x" * 2001}]:
        assert client.post("/api/chat", headers=auth, json=data).status_code == 422


def test_guest_prompts_and_cart_controls(client):
    response = client.post("/api/eval/token", json={
        "city": "Bengaluru", "budget": 500, "allergens": [], "diet": "nonveg",
    })
    auth = {"Authorization": "Bearer " + response.json()["token"]}
    for prompt in ["spicy paneer", "chicken under 300", "masala dosa", "a dessert",
                   "something under ₹200", "vegetarian food", "food in 30 minutes", "spicy"]:
        steps, answer, done = send(client, auth, "Recommend " + prompt)
        assert steps == ["search_restaurants"] and "Say select" in answer, prompt
        assert not done["pending"]
    send(client, auth, "order spicy paneer")
    dish_id = client.get("/api/cart", headers=auth).json()["items"][0]["dish_id"]
    assert "2 ×" in send(client, auth, f"set {dish_id} to 2")[1]
    assert "1 ×" in send(client, auth, f"set {dish_id} to 1")[1]
    assert "empty" in send(client, auth, f"set {dish_id} to 0")[1]
    assert "no pending" in send(client, auth, "yes")[1]


def test_chat_trace_preview_isolation_and_tracking(client):
    alice, bob = account(client), account(client)
    tools, answer, done = send(client, alice, "recommend spicy paneer under 300")
    assert tools == ["search_restaurants"] and "select 1" in answer
    assert done["order_id"] is None and not done["pending"]
    tools, answer, done = send(client, alice, "select 1")
    assert tools == ["view_cart", "add_to_cart", "preview_order"]
    assert done["pending"] and "Cart preview" in answer
    assert "empty" in send(client, bob, "cart")[1]
    assert "no pending" in send(client, bob, "yes")[1]
    tools, answer, done = send(client, alice, "yes")
    assert tools == ["place_order"] and done["order_id"] in answer and not done["pending"]
    tools, answer, tracked = send(client, alice, "track")
    assert tools == ["track_order"] and done["order_id"] in answer and tracked == done
    for item in client.app.state.conversations.values():
        assert item.agent.session is None


def test_expired_conversation_cannot_confirm_and_cache_is_bounded(client, monkeypatch):
    monkeypatch.setattr(web, "_CAPACITY", 1)
    alice, bob = account(client), account(client)
    assert send(client, alice, "order spicy paneer")[2]["pending"]
    cache = client.app.state.conversations
    next(iter(cache.values())).used -= web._TTL + 1
    assert "no pending" in send(client, alice, "yes")[1]
    assert "empty" in send(client, bob, "cart")[1]
    assert len(cache) == 1


def test_transport_failure_never_returns_secret_details(client, monkeypatch):
    async def fail(app, authorization, conversation, text):
        raise RuntimeError(authorization)

    monkeypatch.setattr(web, "_reply", fail)
    auth = account(client)
    response = client.post("/api/chat", headers=auth, json={"text": "cart"})
    assert response.json()["type"] == "error"
    assert auth["Authorization"].split()[1] not in response.text


def test_overlapping_yes_is_rejected_before_preview(client, monkeypatch):
    started, release = Event(), Event()
    original = web._reply

    async def slow_reply(*args):
        started.set()
        await asyncio.to_thread(release.wait, 5)
        return await original(*args)

    monkeypatch.setattr(web, "_reply", slow_reply)
    auth = account(client)
    with ThreadPoolExecutor(max_workers=1) as pool:
        preview = pool.submit(send, client, auth, "order spicy paneer")
        try:
            assert started.wait(5)
            during = client.post("/api/chat", headers=auth, json={"text": "yes"})
            assert during.json()["type"] == "error"
        finally:
            release.set()
        assert preview.result()[2]["pending"]
    assert client.patch("/api/profile", headers=auth, json={"city": "Pune"}).status_code == 200
    assert "no pending" in send(client, auth, "yes")[1]
