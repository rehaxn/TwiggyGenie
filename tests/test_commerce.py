from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from genie import commerce
from genie.api import create_app


def signup(client, name="alice", **constraints):
    profile = {"city": "Bengaluru", "address": "1 Park Lane", "diet": "nonveg",
               "allergens": [], "budget": 5000, **constraints}
    result = client.post("/api/signup", json={
        "email": f"{name}@example.com", "password": "sample-password", "profile": profile,
    })
    return {"Authorization": "Bearer " + result.json()["token"]}


@pytest.fixture
def client():
    with TestClient(create_app("sqlite://", "data")) as c:
        c.headers.update(signup(c))
        yield c


def add(client, key="D0001", count=1):
    return client.post("/api/cart/items", json={"dish_id": key, "quantity": count})


def preview(client):
    return client.post("/api/orders/preview").json()["confirmation_id"]


def place(client, proof, **kwargs):
    return client.post("/api/orders", json={"confirmation_id": proof, "confirmed": True}, **kwargs)


def test_cart_filters_and_totals(client):
    assert client.patch("/api/profile", json={
        "diet": "veg", "allergens": ["peanut"], "budget": 600,
    }).is_success
    assert add(client, "D0002").status_code == 409  # Chicken
    assert add(client, "D0010").status_code == 409  # Peanut
    assert add(client, "D0301").status_code == 409  # Closed
    assert add(client, "D0026").status_code == 409  # Mumbai
    assert add(client, "D0001", True).status_code == 422
    assert add(client, "D0001", 0).status_code == 422
    assert add(client).json()["total"] == 343
    assert add(client, "D0151").status_code == 409  # Different restaurant
    assert add(client, "D0005").status_code == 409  # Combined total
    assert add(client).status_code == 409
    assert client.get("/api/cart").json()["total"] == 343
    assert client.delete("/api/cart/items/D0001").json()["items"] == []
    assert client.post("/api/orders/preview").status_code == 409


def test_cart_mutation_invalidates_even_when_restored(client):
    add(client)
    token = preview(client)
    assert add(client).json()["total"] == 686
    assert client.patch("/api/cart/items/D0001", json={"quantity": 1}).json()["total"] == 343
    assert place(client, token).status_code == 409
    token = preview(client)
    assert client.delete("/api/cart").is_success
    add(client)
    assert place(client, token).status_code == 409


def test_profile_catalog_recheck(client):
    add(client, "D0010")
    token = preview(client)
    client.patch("/api/profile", json={"address": "A new location"})
    assert place(client, token).status_code == 409
    token = preview(client)
    client.patch("/api/profile", json={"allergens": ["peanut"]})
    assert client.get("/api/cart").json()["blocked_reason"]
    assert client.post("/api/orders/preview").status_code == 409
    assert place(client, token).status_code == 409
    client.delete("/api/cart")
    add(client)
    token = preview(client)
    shop = next(r for r in client.app.state.catalog[0] if r["id"] == "R001")
    shop["is_open"] = False
    assert place(client, token).status_code == 409


def test_profile_roundtrip_still_revokes_preview(client):
    add(client)
    proof = preview(client)
    for budget in [1000, 5000]:
        assert client.patch("/api/profile", json={"budget": budget}).is_success
    assert place(client, proof).status_code == 409


def test_confirmation_expiry_and_explicit_answer(client, monkeypatch):
    add(client)
    token = preview(client)
    assert client.post("/api/orders", json={"confirmed": True}).status_code == 422
    assert client.post("/api/orders", json={"confirmation_id": token, "confirmed": False}).status_code == 409
    assert place(client, "invented").status_code == 409
    later = commerce.time() + 601
    monkeypatch.setattr(commerce, "time", lambda: later)
    assert place(client, token).status_code == 409
    assert client.get("/api/orders").json() == []


def test_above_2000_needs_second_confirmation(client):
    add(client, count=6)
    first = preview(client)
    second = place(client, first).json()
    assert second["status"] == "AWAITING_SECOND_CONFIRMATION"
    assert second["total"] == 2058
    assert second["confirmation_id"] != first
    assert place(client, first).status_code == 409
    assert client.get("/api/orders").json() == []
    assert place(client, second["confirmation_id"]).json()["status"] == "PLACED"
    assert place(client, second["confirmation_id"]).status_code == 409
    assert len(client.get("/api/orders").json()) == 1
    assert client.get("/api/cart").json()["items"] == []


def test_isolation_and_cancel(client):
    other = signup(client, "bob")
    add(client)
    proof = preview(client)
    assert client.get("/api/cart", headers=other).json()["items"] == []
    assert place(client, proof, headers=other).status_code == 409
    order = place(client, proof).json()
    url = f"/api/orders/{order['order_id']}"
    assert client.get("/api/orders", headers=other).json() == []
    assert client.get(url, headers=other).status_code == 404
    assert client.post(url + "/cancel", headers=other).status_code == 404
    assert client.post(url + "/cancel").json()["status"] == "CANCELLED"
    assert client.get(url).json()["status"] == "CANCELLED"


def test_simulator(client, monkeypatch):
    add(client)
    order = place(client, preview(client)).json()
    url = f"/api/orders/{order['order_id']}"
    for i, stage in enumerate(["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]):
        monkeypatch.setattr(commerce, "time", lambda: order["created_at"] + i * 30)
        assert client.get(url).json()["status"] == stage
    assert client.post(url + "/cancel").status_code == 409


def test_exactly_2000_and_concurrent_checkout(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path.as_posix()}/cart.db", "data")) as client:
        client.headers.update(signup(client))
        assert add(client, "D1354", 20).json()["total"] == 2000
        proof = preview(client)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: place(client, proof), range(2)))
        assert sorted(r.status_code for r in responses) == [200, 409]
        assert len(client.get("/api/orders").json()) == 1
