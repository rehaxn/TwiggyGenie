import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from genie.api import create_app
from genie.auth import tokens, users


@pytest.fixture
def client():
    with TestClient(create_app("sqlite://", "data")) as client:
        yield client


def register(client, email="alice@example.com"):
    response = client.post("/api/signup", json={
        "email": email, "password": "test password",
        "profile": {"city": "Delhi", "address": "Test address", "lat": 28.6, "lng": 77.2},
    })
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_login_and_expiring_tokens(client):
    initial = register(client)
    credentials = {"email": "Alice@EXAMPLE.com", "password": "test password"}
    assert client.post("/api/signup", json={
        **credentials, "profile": {"city": "Delhi"},
    }).status_code == 409
    for invalid in [{"password": "wrong password"}, {"email": "unknown@example.com"}]:
        assert client.post("/api/login", json=credentials | invalid).status_code == 401

    token = client.post("/api/login", json=credentials).json()["token"]
    headers = {"Authorization": "Bearer " + token}
    assert headers != initial
    assert client.get("/api/profile", headers=headers).status_code == 200
    with client.app.state.engine.begin() as conn:
        assert all(digest != token.encode() for digest in conn.scalars(select(tokens.c.digest)))
        assert conn.scalar(select(users.c.password_hash)) != credentials["password"].encode()
        conn.execute(tokens.update().values(expires_at=0))
    for auth in [{}, {"Authorization": "Bearer invalid"}, headers, initial]:
        assert client.get("/api/profile", headers=auth).status_code == 401
        assert client.patch("/api/profile", headers=auth, json={"diet": "veg"}).status_code == 401


def test_invalid_signup_never_echoes_password(client):
    response = client.post("/api/signup", json={
        "email": "alice@example.com", "password": "private", "profile": {"city": "Delhi"},
    })
    assert response.status_code == 422
    assert "private" not in response.text


def test_isolated_profiles_and_location_reset(client):
    first = register(client)
    second = register(client, "bob@example.com")
    baseline = client.get("/api/profile", headers=second).json()
    assert baseline["budget"] == 500
    updated = client.patch("/api/profile", headers=first, json={
        "diet": "eggetarian", "allergens": ["peanuts", "soy", "peanut"], "budget": 400,
    }).json()
    assert updated == baseline | {
        "diet": "eggetarian", "allergens": ["peanut", "soy"], "budget": 400,
    }
    moved = client.patch("/api/profile", headers=first, json={"city": "pune"}).json()
    assert moved["city"] == "Pune" and "lat" not in moved and "lng" not in moved
    assert client.get("/api/profile", headers=second).json() == baseline
    assert client.get("/api/profile", headers=first).json() == moved


def test_invalid_profile_updates_are_atomic(client):
    headers = register(client)
    before = client.get("/api/profile", headers=headers).json()
    for invalid in [
        {"city": "Unknown"}, {"lat": 19.1}, {"lng": -200, "lat": 19},
        {"budget": 0}, {"allergens": ["unknown"]}, {"diet": "unknown"}, {"user_id": "bob"},
    ]:
        result = client.patch("/api/profile", headers=headers, json=invalid)
        assert result.status_code == 422
    assert client.get("/api/profile", headers=headers).json() == before
