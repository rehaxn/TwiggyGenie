"""Small, deterministic English request grammar for the local catalogue."""

import re


DIETS = ("veg", "nonveg", "jain", "eggetarian")
ALLERGENS = {
    "peanut": "peanut|peanuts|groundnut|groundnuts",
    "tree_nut": "tree[ _-]?nuts?",
    "egg": "eggs?",
    "dairy": "dairy|milk",
    "soy": "soy|soya",
    "gluten": "gluten",
    "shellfish": "shellfish|prawns?|shrimp|crabs?",
}
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def number(value):
    count = NUMBERS.get(value) or int(value)
    if count <= 0:
        raise ValueError("Enter a positive number.")
    return count


def allergen_names(value):
    result = set()
    for name, aliases in ALLERGENS.items():
        value, count = re.subn(rf"\b(?:{aliases})\b", " ", value)
        if count:
            result.add(name)
    value, count = re.subn(r"\bnuts?\b", " ", value)
    if count:
        result.update(("peanut", "tree_nut"))
    if re.sub(r"[\s,&]+|\band\b", "", value) or not result:
        raise ValueError("Which listed allergen should I exclude? " + ", ".join(ALLERGENS))
    return sorted(result)


def update_profile(profile, command, cities):
    key, _, value = command.casefold().partition(" ")
    value = value.strip()
    updated = profile.copy()
    if key == "city" and value in cities:
        if profile.get("city") != cities[value]:
            updated.pop("lat", None)
            updated.pop("lng", None)
        updated[key] = cities[value]
    elif key == "location" and profile.get("city"):
        try:
            lat, lng = map(float, value.split())
        except ValueError:
            raise ValueError("Use profile location LAT LNG.") from None
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError("Coordinates out of range.")
        updated.update(lat=lat, lng=lng)
    elif key == "diet" and value in DIETS:
        updated[key] = value
    elif key == "allergens":
        updated[key] = [] if value == "none" else allergen_names(value)
    elif key == "budget":
        if value == "none":
            updated.pop(key, None)
        elif value.isdigit():
            updated[key] = number(value)
        else:
            raise ValueError("Enter a positive budget or none.")
    else:
        raise ValueError("Invalid profile change. Type help for options.")
    return updated


def parse(text, cities):
    text = text.casefold().replace("i'm", "i am").replace("i’m", "i am")
    query = {}
    if re.search(r"\b(?:lunch|dinner|breakfast)\b", text):
        query["meal"] = True
    excluded = set()
    for name, aliases in ALLERGENS.items():
        pattern = rf"\b(?:{aliases})[ -]free\b"
        text, count = re.subn(pattern, " ", text)
        if count:
            excluded.add(name)
    text, count = re.subn(r"\bnuts?[ -]free\b", " ", text)
    if count:
        excluded.update(("peanut", "tree_nut"))

    def exclusions(match):
        excluded.update(allergen_names(match[1]))
        return " "

    text = re.sub(
        r"\b(?:no|without|avoid|allergic to|exclude)\s+(.+?)"
        r"(?=\s+(?:under|within|in|below|for|up to)\b|,\s*i am\b|[.!?]|$)",
        exclusions, text,
    )
    if excluded:
        query["allergens"] = sorted(excluded)

    def extract(key, pattern, transform=number):
        nonlocal text

        def found(match):
            value = transform(match[1])
            if key in query and query[key] != value:
                raise ValueError(f"Which {key} should I use?")
            query[key] = value
            return " "

        text = re.sub(pattern, found, text)

    extract("city", r"\b(" + "|".join(map(re.escape, cities)) + r")\b", cities.get)
    extract("minutes", r"\b(\d+)\s*(?:min|minute)s?\b")
    extract("budget", r"(?:\b(?:under|below|up to|within|budget|less than|max)\s*|(?=₹))"
            r"(?:₹|rs\.?|inr)?\s*(\d+(?:,\d{3})*)\b", lambda s: number(s.replace(",", "")))
    extract("quantity", r"\b(one|two|three|four|five|\d+)\b")
    extract("diet", r"\b(non[ -]?veg(?:etarian)?|veg(?:etarian)?|jain|eggetarian)\b",
            lambda s: "nonveg" if s.startswith("non") else "veg" if s.startswith("veg") else s)
    extract("spice", r"\b(very spicy|spicy|hot)\b", lambda s: 5 if s == "very spicy" else 4)
    text = re.sub(r"\bstreet food\b", "street_food", text)
    text = re.sub(
        r"\b(?:recommend|show|suggest|find|order|me|get|i|am|want|a|an|some|the|item|items|"
        r"dish|dishes|something|nice|light|food|please|in|from|for|within|that|arrives|"
        r"lunch|dinner|breakfast|and|rupees|portions?|of|office)\b|[,.!?]", " ", text)
    food = " ".join(text.split()).replace("street_food", "street food")
    if re.search(r"\b(?:vegan|allerg\w*|intoleran\w*|free|no|without|avoid|except|not|exclude|skip)\b", food):
        raise ValueError("Which listed allergen or diet should I apply? Type help for options.")
    if food:
        query["food"] = {"dessert": "desserts", "paneer biryanis": "paneer biryani"}.get(food, food)
    if not query.keys() - {"city", "quantity"}:
        raise ValueError("What dish, cuisine or budget would you like?")
    return query
