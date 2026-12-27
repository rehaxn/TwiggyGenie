import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from genie.api import create_app
from genie.auth import tokens, users


PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Delhi", "budget": 500}


@pytest.fixture
def client():
    with TestClient(create_app("sqlite://", "data")) as client:
        yield client


def issue(client, profile):
    response = client.post("/api/eval/token", json=profile)
    assert response.status_code == 200
    assert set(response.json()) == {"token"}
    token = response.json()["token"]
    assert isinstance(token, str) and token
    return {"Authorization": f"Bearer {token}"}


def test_identical_eval_requests_create_independent_accounts(client):
    first, second = (issue(client, PROFILE) for _ in range(2))
    assert first != second
    change = {"budget": 600, "address": "First delivery"}
    assert client.patch("/api/profile", headers=first, json=change).status_code == 200
    assert client.get("/api/profile", headers=first).json()["budget"] == 600
    assert client.get("/api/profile", headers=second).json() == PROFILE | {"address": ""}


def test_eval_profile_validation_and_defaults(client):
    for diet in ("veg", "jain", "nonveg", "eggetarian"):
        auth = issue(client, {"diet": diet, "city": "delhi", "allergens": ["peanuts"]})
        assert client.get("/api/profile", headers=auth).json() == PROFILE | {
            "diet": diet, "address": "",
        }
    for bad in [{"diet": "other"}, {"budget": -1}, {"allergens": ["unknown"]}, {"id": "R001"}]:
        assert client.post("/api/eval/token", json=PROFILE | bad).status_code == 422


def test_eval_expiry_and_password_login_disabled(client):
    auth = issue(client, PROFILE)
    with client.app.state.engine.begin() as conn:
        email = conn.scalar(select(users.c.email))
        conn.execute(tokens.update().values(expires_at=0))
    assert client.get("/api/profile", headers=auth).status_code == 401
    assert client.post("/api/login", json={"email": email, "password": "not-a-password"}).status_code == 401
