import pytest
from typer.testing import CliRunner

from genie.__main__ import app
from genie.parser import parse, update_profile
from genie.storage import Store


CITIES = {"bengaluru": "Bengaluru", "pune": "Pune"}


@pytest.mark.parametrize("request_text, expected", [
    ("recommend me a chicken item under 200", dict(food="chicken", budget=200)),
    ("spicy veg under 300 in 30 minutes, no peanuts",
     dict(spice=4, diet="veg", budget=300, minutes=30, allergens=["peanut"])),
    ("order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian",
     dict(spice=4, diet="veg", budget=300, minutes=30, allergens=["peanut"])),
    ("jain dinner under 250", dict(diet="jain", budget=250, meal=True)),
    ("veg no nuts", dict(diet="veg", allergens=["peanut", "tree_nut"])),
    ("nut-free veg", dict(diet="veg", allergens=["peanut", "tree_nut"])),
    ("egg fried rice please", dict(food="egg fried rice")),
    ("chicken biryani for two in pune", dict(food="chicken biryani", quantity=2, city="Pune")),
    ("get me a vegetarian dinner without dairy under ₹350",
     dict(diet="veg", allergens=["dairy"], budget=350, meal=True)),
    ("eggetarian, gluten free", dict(diet="eggetarian", allergens=["gluten"])),
    ("Chinese food, I am allergic to soy", dict(food="chinese", allergens=["soy"])),
    ("order 10 paneer biryanis for the office", dict(food="paneer biryani", quantity=10)),
    ("non-veg street food under ₹2,000", dict(diet="nonveg", food="street food", budget=2000)),
])
def test_parse(request_text, expected):
    assert parse(request_text, CITIES) == expected


def test_unsupported_exclusions_are_never_dropped():
    with pytest.raises(ValueError, match="allergen"):
        parse("veg no sesame", CITIES)


def test_profile_updates():
    initial = dict(city="Pune", lat=12, lng=60, diet="jain")
    profile = update_profile(initial, "city Bengaluru", CITIES)
    assert profile == dict(city="Bengaluru", diet="jain")
    profile = update_profile(profile, "allergens tree nuts,groundnuts", CITIES)
    assert profile["allergens"] == ["peanut", "tree_nut"]
    with pytest.raises(ValueError):
        update_profile(profile, "diet vegan", CITIES)


def test_cli(tmp_path):
    path = tmp_path / "test.db"
    commands = [
        "something nice", "make it two", "chicken under 200", "Bengaluru",
        "select 1", "make it two", "profile diet veg", "profile allergens peanuts",
        "nonveg chicken under 300", "exit",
    ]
    result = CliRunner().invoke(app, ["--db", str(path)], input="\n".join(commands) + "\n")
    assert result.exit_code == 0, result.exception
    for fragment in ["What dish", "Which dish", "Which city", "Selected", "2 ×",
                     "Fees excluded", "conflicts with your diet", "approximate city"]:
        assert fragment in result.output
    store = Store(path)
    assert store.profile() == dict(city="Bengaluru", diet="veg", allergens=["peanut"])
    store.close()
