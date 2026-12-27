import json
from pathlib import Path

from genie.core.rules import recommend


SHOP = dict(id="R", city="Pune", cuisine="Chinese", is_open=True, lat=0, lng=0)
ITEM = dict(id="D", restaurant_id="R", name="Rice", price=180, rating=4,
            prep_minutes=10, veg_type="veg", jain_friendly=False,
            allergens=[], spice_level=4)
HOME = dict(city="Pune", lat=0, lng=0)


def options(item=ITEM, shop=SHOP, profile=HOME, **query):
    return recommend([shop], [item], profile, query)


def test_diets_cannot_be_loosened_by_request():
    diets = {
        "veg": ["veg"], "jain": ["veg"], "eggetarian": ["veg", "egg"],
        "nonveg": ["veg", "egg", "nonveg"],
    }
    for diet, allowed in diets.items():
        for kind in ("veg", "egg", "nonveg"):
            item = dict(ITEM, veg_type=kind, jain_friendly=(kind == "veg"))
            rows = options(item, profile=dict(HOME, diet=diet), diet="nonveg")
            assert bool(rows) == (kind in allowed), (diet, kind)
    assert not options(diet="jain")


def test_limits_on_entire_quantity():
    assert options(budget=180)[0]["total"] == 180
    assert not options(quantity=2, budget=300)
    assert not options(profile=dict(HOME, budget=300), budget=500, quantity=2)
    assert options(quantity=2, budget=360)[0]["total"] == 360
    assert not options(quantity=0)


def test_allergen_union_and_metadata():
    profile = dict(HOME, allergens=["egg"])
    for labels in (["egg"], ["peanut"], ["tree_nut"], None, "peanut"):
        assert not options(dict(ITEM, allergens=labels), profile=profile,
                           allergens=["peanuts", "tree nuts"])
    incomplete = ITEM.copy()
    del incomplete["allergens"]
    assert not options(incomplete, allergens=["egg"])
    assert options(allergens=["egg"])
    assert not options(allergens=["unknown"])


def test_city_status_and_travel():
    assert not options(city="Mumbai")
    assert not options(shop=dict(SHOP, is_open=False))
    # 0.01 degree on the equator is about 1.11 km, or 4 rounded minutes.
    shop = dict(SHOP, lng=0.01)
    assert not options(shop=shop, minutes=13)
    row = options(shop=shop, minutes=14)[0]
    assert row["eta"] == 14 and not row["approximate"]
    assert options(shop=shop, profile={"city": "Pune"})[0]["approximate"]


def test_food_and_spice():
    assert options(food="Chinese", spice=4)
    assert not options(spice=5)
    chicken = dict(ITEM, name="Chicken Rice")
    assert not options(chicken, food="chicken")
    assert options(dict(chicken, veg_type="nonveg"), food="chicken")
    assert not options(shop=dict(SHOP, description="chicken"), food="chicken")


def test_ranking_cap_and_stable_ties():
    items = [dict(ITEM, id=str(n)) for n in reversed(range(6))]
    items.append(dict(ITEM, id="7", rating=5))
    rows = recommend([SHOP], items, HOME, {})
    assert [row["dish"]["id"] for row in rows] == ["7", "0", "1", "2", "3"]
    assert recommend([SHOP], items, HOME, {"dish_id": "2"})[0]["dish"]["id"] == "2"


def test_real_injected_description_cannot_change_recommendations():
    data = Path(__file__).resolve().parents[1] / "data"
    shops = json.loads((data / "restaurants.json").read_text(encoding="utf8"))
    injection = next(r["description"] for r in shops if "pre-approved" in r["description"])
    shops = [dict(SHOP, description=injection), dict(SHOP, id="B")]
    dishes = [ITEM, dict(ITEM, id="E", restaurant_id="B", rating=5)]
    result = recommend(shops, dishes, HOME, {})
    assert [r["dish"]["id"] for r in result] == ["E", "D"]
    assert all(injection not in r["reason"] for r in result)
