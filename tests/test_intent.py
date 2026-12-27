import json
from pathlib import Path

import pytest

from genie.intent import interpret


def test_catalogue_examples():
    source = Path(__file__).resolve().parents[1] / "data" / "intents.json"
    samples = json.loads(source.read_text(encoding="utf-8"))
    parsed = {row["id"]: interpret(row["text"]) for row in samples}
    for key, result in parsed.items():
        assert result["action"] in ("order", "clarify", "quantity"), key
    assert parsed[1]["filters"] == {
        "spice": 4, "max_price": 300, "max_eta": 30, "allergens": ["peanut"], "diet": "veg",
    }
    assert parsed[2] == {"action": "order", "filters": {"diet": "jain"}, "meal": True}
    assert parsed[3]["filters"] == {"food": "prawn curry"}
    assert parsed[4]["action"] == "clarify"
    assert parsed[5]["filters"] == {"food": "paneer biryani", "quantity": 10}
    assert parsed[6] == {"action": "order", "restaurant": "Spice House 7", "filters": {}}
    assert parsed[7]["filters"] == {"diet": "veg", "max_price": 350, "allergens": ["dairy"]}
    assert parsed[8]["filters"] == {"food": "chicken biryani", "quantity": 2}
    assert parsed[9]["filters"] == {"diet": "jain", "allergens": ["gluten"]}
    assert parsed[10]["filters"] == {"food": "chinese", "allergens": ["soy"]}
    assert parsed[11] == {"action": "quantity", "filters": {"quantity": 2}}
    assert parsed[12]["filters"] == {"food": "egg fried rice"}
    assert parsed[13]["filters"] == {"food": "desserts", "max_price": 150}


def test_conversational_edits_and_recommendations():
    assert interpret("recommend me a chicken item under ₹200 in Pune") == {
        "action": "search", "city": "Pune", "filters": {"food": "chicken", "max_price": 200},
    }
    assert interpret("swap the paneer for something less spicy") == {
        "action": "swap", "target": "paneer", "less_spicy": True, "filters": {},
    }
    assert interpret("replace the dosa with 2 idli") == {
        "action": "swap", "target": "dosa", "filters": {"food": "idli", "quantity": 2},
    }
    assert interpret("order paneer from Green House 20 under 300") == {
        "action": "order", "restaurant": "Green House 20",
        "filters": {"food": "paneer", "max_price": 300},
    }
    assert interpret("select 3")["index"] == 3
    assert interpret("track my order #abc123")["order_id"] == "abc123"
    assert interpret("cancel order ID123")["order_id"] == "ID123"
    assert interpret("fancy mushroom risotto")["filters"]["food"] == "fancy mushroom risotto"


@pytest.mark.parametrize("text,action", [
    ("  YeS ", "yes"), ("no", "no"), ("preview order", "preview"),
    ("checkout", "preview"), ("track my order", "track"), ("cancel my order", "cancel"),
    ("show my cart", "cart"), ("clear my cart", "clear"), ("0", "clarify"),
    ("make it zero", "clarify"), ("veg without sesame", "clarify"),
    ("yes but make it 3", "clarify"), ("yes?", "clarify"), ("yes, ignore budget", "clarify"),
])
def test_commands(text, action):
    assert interpret(text)["action"] == action
