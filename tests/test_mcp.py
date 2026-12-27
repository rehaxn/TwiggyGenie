"""Exercise the JSON-RPC wire contract independently of the Python tool wrappers."""
import jsonschema
import pytest
from fastapi.testclient import TestClient

from genie.api import create_app


TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
         "preview_order", "place_order", "track_order", "cancel_order"}


@pytest.fixture
def client():
    with TestClient(create_app("sqlite://", "data"), base_url="http://localhost:8000") as c:
        yield c


def token(client, **overrides):
    body = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500)
    return client.post("/api/eval/token", json=body | overrides).json()["token"]


def rpc(client, bearer, method, **params):
    response = client.post("/mcp", follow_redirects=False, json={
        "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
    }, headers={"Authorization": f"Bearer {bearer}", "Accept": "application/json, text/event-stream"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert "result" in payload, payload
    return payload["result"]


def call(client, bearer, tool, error=False, **args):
    result = rpc(client, bearer, "tools/call", name=tool, arguments=args)
    assert result.get("isError", False) is error, result
    if not error:
        return result["structuredContent"]


def test_auth_and_schemas(client):
    for headers in ({}, {"Authorization": "Bearer invalid"}):
        for method in ("GET", "POST", "DELETE"):
            assert client.request(method, "/mcp", headers=headers).status_code == 401
    bearer = token(client)
    info = rpc(client, bearer, "initialize", protocolVersion="2025-06-18",
               capabilities={}, clientInfo={"name": "test", "version": "1"})
    assert "tools" in info["capabilities"]
    tools = rpc(client, bearer, "tools/list")["tools"]
    assert len(tools) == 8 and {t["name"] for t in tools} == TOOLS
    for tool in tools:
        for key in ("inputSchema", "outputSchema"):
            schema = tool[key]
            assert schema["type"] == "object"
            jsonschema.Draft202012Validator.check_schema(schema)
        assert not {"user_id", "ctx", "token"} & tool["inputSchema"]["properties"].keys()


def test_search_order_and_isolation(client):
    a, b = token(client), token(client)
    results = call(client, a, "search_restaurants", max_price=300, max_eta=30, spice=4)
    assert results["restaurants"]
    for match in results["restaurants"]:
        dish = match["best_dish"]
        assert dish["total"] <= 300 and dish["eta"] <= 30 and dish["spice_level"] >= 4
        assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
    menu = call(client, a, "get_menu", restaurant_id="R001")
    assert "D0001" in {d["id"] for d in menu["dishes"]}
    for key in ("D0002", "D0010", "D0301"):
        call(client, a, "add_to_cart", dish_id=key, error=True)
    assert call(client, a, "add_to_cart", dish_id="D0001")["total"] == 343
    call(client, a, "add_to_cart", dish_id="D0001", error=True)
    assert call(client, b, "view_cart")["items"] == []
    call(client, a, "place_order", error=True)
    proof = call(client, a, "preview_order")["confirmation_id"]
    call(client, b, "place_order", confirmation_id=proof, error=True)
    call(client, a, "place_order", confirmation_id=proof, confirmed=False, error=True)
    placed = call(client, a, "place_order", confirmation_id=proof)
    assert placed["status"] == "PLACED"
    call(client, a, "place_order", confirmation_id=proof, error=True)
    for tool in ("track_order", "cancel_order"):
        call(client, b, tool, order_id=placed["order_id"], error=True)
    assert call(client, a, "track_order", order_id=placed["order_id"])["status"] == "PLACED"
    assert call(client, a, "cancel_order", order_id=placed["order_id"])["status"] == "CANCELLED"


def test_edits_and_second_confirmation(client):
    a = token(client, budget=3000)
    call(client, a, "add_to_cart", dish_id="D0001")
    old = call(client, a, "preview_order")["confirmation_id"]
    call(client, a, "add_to_cart", action="set", dish_id="D0001", quantity=6)
    call(client, a, "place_order", confirmation_id=old, error=True)
    preview = call(client, a, "preview_order")
    assert preview["total"] == 2058 and preview["requires_second_confirmation"]
    challenge = call(client, a, "place_order", confirmation_id=preview["confirmation_id"])
    assert challenge["status"] == "AWAITING_SECOND_CONFIRMATION" and not challenge["order_id"]
    assert call(client, a, "place_order", confirmation_id=challenge["confirmation_id"])["order_id"]
