"""Check end-to-end parsing and eligibility on the supplied snapshot."""
import json
from pathlib import Path

from genie.core.rules import recommend
from genie.parser import parse


def test_real_city_results_obey_restrictions():
    data = Path(__file__).resolve().parents[1] / "data"
    restaurants, dishes = [
        json.loads((data / name).read_text(encoding="utf8"))
        for name in ("restaurants.json", "dishes.json")
    ]
    cities = {r["city"].casefold(): r["city"] for r in restaurants}
    for city in cities.values():
        for text in ("recommend me a chicken item under 200",
                     "spicy veg under 300 in 30 minutes, no peanuts",
                     "jain dinner under 250"):
            query = parse(text, cities)
            rows = recommend(restaurants, dishes, {"city": city}, query)
            assert 0 < len(rows) <= 5
            for row in rows:
                dish = row["dish"]
                assert row["restaurant"]["city"] == city
                assert row["restaurant"]["is_open"]
                assert row["total"] <= query["budget"]
                if "chicken" in text:
                    assert "chicken" in dish["name"].casefold()
                    assert dish["veg_type"] == "nonveg"
                elif "spicy" in text:
                    assert dish["veg_type"] == "veg" and dish["spice_level"] >= 4
                    assert "peanut" not in dish["allergens"] and row["eta"] <= 30
                else:
                    assert dish["jain_friendly"] and dish["veg_type"] == "veg"
                    assert row["restaurant"]["cuisine"] != "Desserts"
