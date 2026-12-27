import json
from pathlib import Path

import pytest

from genie.storage import Store


DATA = Path(__file__).resolve().parents[1] / "data"


def _read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def test_reseed_preserves_source_records_and_local_profile(tmp_path):
    path = tmp_path / "nested" / "local.sqlite"
    store = Store(path)
    assert store.profile() == {}
    store.seed(DATA)
    store.save_profile({"city": "Mumbai"})
    profile = {"city": "Delhi", "diet": "jain", "allergens": ["soy"]}
    store.save_profile(profile)
    store.close()

    reopened = Store(path)
    reopened.seed(DATA)
    restaurants, dishes = reopened.catalog()
    assert restaurants == _read("restaurants.json")
    assert dishes == _read("dishes.json")
    assert (len(restaurants), len(dishes)) == (120, 3000)
    assert (restaurants[0]["id"], dishes[0]["id"]) == ("R001", "D0001")
    assert reopened.profile() == profile
    reopened.close()


@pytest.mark.parametrize(("change", "message"), [
    ({"restaurant_id": "R999"}, "unknown restaurant"),
    ({"id": "D0001"}, "duplicate ID"),
    ({"allergens": None}, "invalid allergens"),
    ({"allergens": ["unknown"]}, "invalid allergens"),
    ({"price": True}, "invalid price"),
    ({"veg_type": "egg", "jain_friendly": True}, "inconsistent"),
])
def test_invalid_import_preserves_previous_snapshot(tmp_path, change, message):
    store = Store(":memory:")
    restaurants = _read("restaurants.json")[:1]
    dishes = _read("dishes.json")[:2]
    (tmp_path / "restaurants.json").write_text(json.dumps(restaurants))
    file = tmp_path / "dishes.json"
    file.write_text(json.dumps(dishes))
    store.seed(tmp_path)
    file.write_text(json.dumps([dishes[0], dishes[1] | change]))
    with pytest.raises(ValueError, match=message):
        store.seed(tmp_path)
    assert store.catalog() == (restaurants, dishes)
    store.close()
