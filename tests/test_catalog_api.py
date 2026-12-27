import pytest
from fastapi.testclient import TestClient

from genie.api import create_app


def _signup(client, email="catalog@example.com", **changes):
    profile = dict(city="Bengaluru", address="Test Street", diet="nonveg", allergens=[],
                   budget=5000, lat=13.04221, lng=77.61355)
    profile.update(changes)
    result = client.post("/api/signup", json={
        "email": email, "password": "catalog-demo-only", "profile": profile,
    })
    assert result.is_success, result.text
    return {"Authorization": "Bearer " + result.json()["token"]}


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app("sqlite://", "data")) as api:
        api.headers.update(_signup(api))
        yield api


def test_search_requires_authentication(client):
    for path in ["/api/restaurants", "/api/restaurants/R001/menu"]:
        assert client.get(path, headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_search_grouping_and_full_menu(client):
    results = client.get("/api/restaurants").json()["restaurants"]
    assert len(results) == len({r["id"] for r in results}) == 18
    assert all(r["city"] == "Bengaluru" and r["is_open"] and "description" not in r
               for r in results)
    first = next(r for r in results if r["id"] == "R001")
    menu = client.get("/api/restaurants/R001/menu").json()
    assert len(menu["dishes"]) == first["matching_count"] == 25
    assert first["best_dish"] == menu["dishes"][0]
    assert "description" not in menu["restaurant"]


def test_inclusive_combined_filters(client):
    filters = dict(cuisine="south indian", veg=True, price=686, quantity=2, rating=4.7,
                   eta=10, food="mysore masala dosa", spice=4)
    rows = client.get("/api/restaurants", params=filters).json()["restaurants"]
    assert [r["id"] for r in rows] == ["R001"]
    dish = rows[0]["best_dish"]
    assert dish["id"] == "D0001" and dish["eta"] == 10 and not dish["approximate"]
    assert dish["total"] == 686
    for change in [{"price": 685}, {"eta": 9}, {"rating": 4.8}, {"veg": False},
                   {"cuisine": "Chinese"}, {"spice": 5}]:
        assert client.get("/api/restaurants", params=filters | change).json()["restaurants"] == []


def test_profile_cannot_be_loosened(client):
    headers = _signup(client, "safe@example.com", diet="jain", allergens=["gluten"],
                      budget=300, lat=None, lng=None)
    params = {"diet": "nonveg", "price": 5000, "allergens": ["peanuts", "dairy,soy"]}
    dishes = client.get("/api/restaurants/R001/menu", params=params, headers=headers).json()["dishes"]
    assert dishes
    for dish in dishes:
        assert dish["approximate"] and dish["veg_type"] == "veg" and dish["jain_friendly"]
        assert dish["total"] <= 300
        assert not set(dish["allergens"]) & {"gluten", "peanut", "dairy", "soy"}
    assert client.get("/api/restaurants?veg=false", headers=headers).json()["restaurants"] == []


def test_unavailable_menus_and_validation(client):
    for rid in ["R013", "R002"]:
        assert client.get(f"/api/restaurants/{rid}/menu").json()["dishes"] == []
    assert client.get("/api/restaurants/R999/menu").status_code == 404
    for invalid in ["quantity=0", "spice=7", "price=-1", "diet=invalid"]:
        assert client.get("/api/restaurants?" + invalid).status_code == 422
