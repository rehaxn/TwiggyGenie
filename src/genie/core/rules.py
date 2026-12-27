"""Pure catalogue rules shared by the terminal and later service adapters."""

from math import asin, ceil, cos, radians, sin, sqrt
from statistics import fmean


_DIETS = {
    "nonveg": {"veg", "egg", "nonveg"},
    "eggetarian": {"veg", "egg"},
    "veg": {"veg"},
    "jain": {"veg"},
}
_ALIASES = {
    "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "eggs": "egg", "milk": "dairy", "soya": "soy", "tree_nuts": "tree_nut",
    "prawn": "shellfish", "prawns": "shellfish", "shrimp": "shellfish",
}
_KNOWN = {"peanut", "egg", "dairy", "soy", "tree_nut", "shellfish", "gluten"}


def _allergens(values):
    result = set()
    for value in values:
        key = value.casefold().strip().replace("-", "_").replace(" ", "_")
        if key in {"nut", "nuts"}:
            result.update({"peanut", "tree_nut"})
        else:
            result.add(_ALIASES.get(key, key))
    return result


def _travel_minutes(lat, lng, restaurant):
    """Great-circle distance at a simulated constant 20 km/h."""
    a, b = radians(lat), radians(restaurant["lat"])
    delta = radians(lng - restaurant["lng"])
    h = sin((b - a) / 2) ** 2 + cos(a) * cos(b) * sin(delta / 2) ** 2
    km = 2 * 6371 * asin(sqrt(min(1, h)))
    return ceil(km * 60 / 20)


def _score(dish, eta, total, spice):
    fit = 1 - abs(dish["spice_level"] - spice) / 4 if spice else 1
    return (
        0.50 * dish["rating"] / 5
        + 0.20 * max(0, 1 - eta / 90)
        + 0.15 * max(0, 1 - total / 1000)
        + 0.15 * fit
    )


def recommend(restaurants, dishes, profile, query, *, limit=5):
    """Rank eligible options. Use limit=None for full menus and catalogue search."""
    city = (query.get("city") or profile.get("city") or "").casefold()
    local = {r["id"]: r for r in restaurants if r["city"].casefold() == city}
    if not local:
        return []
    lat, lng = profile.get("lat"), profile.get("lng")
    approximate = (
        lat is None or lng is None or (profile.get("city") or "").casefold() != city
    )
    if approximate:
        lat = fmean(r["lat"] for r in local.values())
        lng = fmean(r["lng"] for r in local.values())
    travel = {
        key: _travel_minutes(lat, lng, r)
        for key, r in local.items() if r["is_open"] is True
    }

    diets = {source.get("diet") or "nonveg" for source in (profile, query)}
    excluded = _allergens(profile.get("allergens") or []) | _allergens(query.get("allergens") or [])
    if not diets <= _DIETS.keys() or not excluded <= _KNOWN:
        return []
    allowed = set.intersection(*(_DIETS[diet] for diet in diets))
    quantity = query.get("quantity", 1)
    if type(quantity) is not int or quantity <= 0:
        return []
    budgets = [s["budget"] for s in (profile, query) if s.get("budget") is not None]
    budget = min(budgets, default=float("inf"))
    food = (query.get("food") or "").casefold().strip()
    minutes, spice = query.get("minutes"), query.get("spice")
    ranked = []
    for dish in dishes:
        rid = dish["restaurant_id"]
        if rid not in travel or (query.get("dish_id") and dish["id"] != query["dish_id"]):
            continue
        restaurant = local[rid]
        if query.get("meal") and not food and restaurant["cuisine"].casefold() == "desserts":
            continue
        if dish["veg_type"] not in allowed:
            continue
        if "jain" in diets and dish.get("jain_friendly") is not True:
            continue
        if excluded:
            labels = dish.get("allergens")
            if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
                continue
            found = _allergens(labels)
            if not found <= _KNOWN or found & excluded:
                continue
        name = dish["name"].casefold()
        if food not in name and food not in restaurant["cuisine"].casefold():
            continue
        if "chicken" in food and ("chicken" not in name or dish["veg_type"] != "nonveg"):
            continue
        if spice is not None and dish["spice_level"] < spice:
            continue
        total = quantity * dish["price"]
        eta = dish["prep_minutes"] + travel[rid]
        if total > budget or (minutes is not None and eta > minutes):
            continue

        reasons = [restaurant["cuisine"], f"spice {dish['spice_level']}/5"]
        if "jain" in diets:
            reasons.append("Jain-friendly")
        if budgets:
            reasons.append("within budget")
        if minutes is not None:
            reasons.append("meets estimated time limit")
        row = dict(dish=dish, restaurant=restaurant, total=total, eta=eta,
                   reason=", ".join(reasons), approximate=approximate)
        ranked.append((-_score(dish, eta, total, spice), dish["id"], row))
    ranked.sort(key=lambda item: item[:2])
    return [row for _, _, row in ranked[:limit]]
