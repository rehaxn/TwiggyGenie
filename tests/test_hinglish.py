from datetime import datetime

from genie.intent import interpret
from genie.parser import parse, time_of_day_meal


CITIES = {"bengaluru": "Bengaluru", "mumbai": "Mumbai", "delhi": "Delhi",
          "hyderabad": "Hyderabad", "chennai": "Chennai", "pune": "Pune"}


def test_hinglish_guide_example():
    parsed = parse("Bhai ₹300 ke andar spicy veg, peanuts se allergy hai", CITIES)
    assert parsed["budget"] == 300
    assert parsed["spice"] == 4
    assert parsed["diet"] == "veg"
    assert parsed["allergens"] == ["peanut"]


def test_hinglish_bina_and_teekha_and_eta():
    parsed = parse("yaar 400 tak teekha paneer 30 min mein bina dairy chahiye", CITIES)
    assert parsed["budget"] == 400
    assert parsed["spice"] == 4
    assert parsed["minutes"] == 30
    assert parsed["allergens"] == ["dairy"]
    assert parsed["food"] == "paneer"


def test_hinglish_interpret_search():
    intent = interpret("Bhai ₹300 ke andar spicy veg dikhao")
    assert intent["action"] == "search"
    assert intent["filters"]["max_price"] == 300
    assert intent["filters"]["spice"] == 4
    assert intent["filters"]["diet"] == "veg"


def test_time_of_day_meal_labels():
    assert time_of_day_meal(datetime(2026, 12, 27, 8, 0)) == "breakfast"
    assert time_of_day_meal(datetime(2026, 12, 27, 13, 0)) == "lunch"
    assert time_of_day_meal(datetime(2026, 12, 27, 17, 0)) == "snack"
    assert time_of_day_meal(datetime(2026, 12, 27, 21, 0)) == "dinner"


def test_time_of_day_intent():
    intent = interpret("what should i eat right now")
    assert intent["action"] == "search"
    assert intent["meal"] is True
    assert intent["meal_label"] in {"breakfast", "lunch", "snack", "dinner"}
