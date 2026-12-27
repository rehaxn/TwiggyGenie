"""Exercise an isolated test database, including a restart and simultaneous checkout."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from genie.api import create_app


def check(url):
    credentials = {"email": f"{secrets.token_hex(8)}@example.org",
                   "password": secrets.token_urlsafe(18)}
    with TestClient(create_app(url)) as client:
        assert client.get("/health").json()["dishes"] == 3000
        result = client.post("/api/signup", json={
            **credentials, "profile": {"city": "Bengaluru", "diet": "veg",
                                       "allergens": ["peanut"], "address": "Test Road"},
        })
        assert result.status_code == 201, result.status_code
        client.headers["Authorization"] = "Bearer " + result.json()["token"]
        match = client.get("/api/restaurants?price=300&eta=30&spice=4").json()["restaurants"][0]
        menu = client.get(f"/api/restaurants/{match['id']}/menu").json()["dishes"]
        dish = match["best_dish"]
        assert dish["id"] in {d["id"] for d in menu} and "peanut" not in dish["allergens"]
        cart = client.post("/api/cart/items", json={"dish_id": dish["id"]}).json()
        assert cart["total"] == dish["price"]
        proof = client.post("/api/orders/preview").json()["confirmation_id"]

        def confirm(_):
            return client.post("/api/orders", json={"confirmation_id": proof, "confirmed": True})

        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(confirm, range(2)))
        assert sorted(r.status_code for r in responses) == [200, 409]
        order = next(r.json() for r in responses if r.status_code == 200)
        assert order["status"] == "PLACED"
        print(dish["name"], cart["total"], "PLACED, duplicate rejected")

    with TestClient(create_app(url)) as client:
        token = client.post("/api/login", json=credentials).json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        assert len(client.get("/api/orders").json()) == 1
        assert not client.get("/api/cart").json()["items"]
        path = f"/api/orders/{order['order_id']}"
        assert client.get(path).json()["total"] == dish["price"]
        assert client.post(path + "/cancel").json()["status"] == "CANCELLED"
        print("Restart, login, tracking and cancellation passed")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check(os.getenv("GENIE_TEST_DATABASE_URL") or f"sqlite:///{Path(folder) / 'check.db'}")
