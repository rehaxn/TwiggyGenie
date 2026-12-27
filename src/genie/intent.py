"""Convert a single user turn into a proposed action. No tool calls or state."""

import re

from .parser import NUMBERS, number, parse, time_of_day_meal


_CITIES = {name.lower(): name for name in (
    "Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune",
)}
_COUNT = r"(?:\d+|" + "|".join(NUMBERS) + ")"
_COMMANDS = {
    "no": {"no", "no thanks", "stop", "never mind", "nevermind"},
    "cart": {"cart", "my cart", "show cart", "view cart", "show my cart", "what's in my cart"},
    "clear": {"clear cart", "empty cart", "clear my cart", "empty my cart"},
    "preview": {"checkout", "check out", "preview", "preview order", "preview my order",
                "place order", "place my order"},
}


def _clarify(message):
    return {"action": "clarify", "filters": {}, "message": message}


def _details(text, result):
    parsed = parse(text, _CITIES)
    for key in ("meal", "city"):
        if key in parsed:
            result[key] = parsed.pop(key)
    names = {"budget": "max_price", "minutes": "max_eta"}
    result["filters"] = {names.get(k, k): v for k, v in parsed.items()}
    return result


def interpret(text: str) -> dict:
    """Extract user constraints. Only a standalone yes can consent to checkout."""
    original = " ".join(text.split())
    if original.casefold() == "yes":
        return {"action": "yes", "filters": {}}
    line = original.casefold().rstrip("!?.").strip()
    if not line or re.match(r"^(?:yes|confirm|okay|ok|sure)\b", line):
        return _clarify("What would you like to do? To confirm a preview, reply yes.")
    for action, commands in _COMMANDS.items():
        if line in commands:
            return {"action": action, "filters": {}}

    status = re.fullmatch(
        r"(track|cancel|where is|status of)(?: (?:my |the )?order)?(?: #?([a-z0-9_-]+))?",
        original.rstrip("!?.").strip(), re.IGNORECASE)
    if status:
        action = "cancel" if status[1].casefold() == "cancel" else "track"
        result = {"action": action, "filters": {}}
        if status[2]:
            result["order_id"] = status[2]
        return result

    try:
        line_edit = re.fullmatch(r"set (d\d{4}) to (\d{1,4})", line)
        if line_edit:
            return {"action": "quantity", "dish_id": line_edit[1].upper(),
                    "filters": {"quantity": int(line_edit[2])}}
        selection = re.fullmatch(rf"(?:(?:select|choose|pick|option|add) )?#?({_COUNT})", line)
        if selection:
            return {"action": "select", "filters": {}, "index": number(selection[1])}
        edit = re.fullmatch(
            rf"(?:make (?:it|that)|(?:set|change) (?:the )?quantity(?: to)?) ({_COUNT})(?: portions?)?",
            line)
        if edit:
            return {"action": "quantity", "filters": {"quantity": number(edit[1])}}
        if line.startswith(("make it ", "change quantity", "set quantity")):
            return _clarify("How many portions would you like?")
        swap = re.fullmatch(r"(?:swap|replace) (?:the )?(.+?) (?:for|with) (.+)", line)
        if swap:
            result = {"action": "swap", "filters": {}, "target": swap[1]}
            replacement, count = re.subn(r"\b(?:less spicy|milder)\b", "", swap[2])
            if count:
                result["less_spicy"] = True
                if replacement.strip() in {"", "something", "something else", "a", "one"}:
                    return result
            return _details(replacement, result)
        if line.startswith(("swap ", "replace ")):
            return _clarify("Which dish should I replace, and with what?")

        # The supplied restaurant names end in digits. Remove the name before
        # parsing quantities, preserving it even if the restaurant doesn't exist.
        result = {"action": "order", "filters": {}}
        restaurant = re.search(r"\bfrom ([a-z][a-z'& -]*? \d+)\b", original, re.I)
        if restaurant:
            result["restaurant"] = restaurant[1]
            line = (original[:restaurant.start()] + original[restaurant.end():]).casefold()
            line = re.sub(r"\bwhatever they recommend\b", "", line).strip(", .!?")
            if line in {"order", "get me", "order something", "order food", ""}:
                return result
        if re.search(r"\b(?:what should i eat|time of day|for now|right now|suggest for now|meal for now)\b", line):
            meal = time_of_day_meal()
            return {"action": "search", "meal": True, "meal_label": meal, "filters": {}}
        if re.search(r"\b(?:recommend|recommendations?|suggest|suggestions?|find|show|search|browse|dikhao|batao)\b", line):
            result["action"] = "search"
            line = re.sub(r"\b(?:search for|search|browse|recommendations?|suggestions?|dikhao|batao)\b", "", line)
        line = re.sub(r"^(?:add|buy) | to (?:my |the )?cart$", "", line)
        return _details(line, result)
    except ValueError as error:
        return _clarify(str(error))
