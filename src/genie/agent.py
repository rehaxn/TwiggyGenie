"""One conversation per authenticated MCP session. Only exact user consent checks out."""
import asyncio
from time import monotonic

from .intent import interpret
from .planner import plan


class ToolFailure(Exception):
    pass


def cart_text(cart):
    if not cart["items"]:
        return "Your cart is empty."
    lines = []
    for item in cart["items"]:
        labels = ", ".join(item["allergens"]) or "none listed"
        lines.append(f"{item['quantity']} × {item['name']} at ₹{item['price']} each "
                     f"(allergens: {labels})")
    lines.append(f"Total ₹{cart['total']} before fees.")
    if cart.get("eta") is not None:
        source = "city estimate" if cart["approximate"] else "address estimate"
        lines.append(f"Delivery in about {cart['eta']} minutes ({source}).")
    if cart.get("blocked_reason"):
        lines.append(cart["blocked_reason"])
    return "\n".join(lines)


class Agent:
    def __init__(self, session, city, budget=500):
        self.session = session
        self.city = city
        self.budget = budget
        self.pending = None
        self.last_order = None
        self.options = []
        self.retry = None
        self.limits = {}
        self.trace = []
        self._lock = asyncio.Lock()

    async def _call(self, name, **kwargs):
        start = monotonic()
        entry = {"tool": name, "ok": False}
        self.trace.append(entry)
        try:
            result = await self.session.call_tool(name, kwargs)
            if result.isError or result.structuredContent is None:
                detail = getattr(result.content[0], "text", "") if result.content else ""
                if "budget" in detail.lower() or "max_price" in detail.lower():
                    raise ToolFailure("That would exceed the budget. Try a smaller quantity or a cheaper dish.")
                if "confirmation" in detail.lower():
                    raise ToolFailure("That confirmation is no longer valid. Ask for a new preview.")
                if "restaurant" in detail.lower():
                    raise ToolFailure("Check the restaurant, city and dietary restrictions. Try another dish.")
                raise ToolFailure("I couldn't complete that action. Check the cart or order before retrying.")
            entry["ok"] = True
            return result.structuredContent
        finally:
            entry["ms"] = round((monotonic() - start) * 1000)

    async def reply(self, text):
        async with self._lock:
            self.trace = []
            pending, self.pending = self.pending, None
            try:
                # Model output, menu text and previous messages cannot supply consent.
                if text.strip().casefold() == "yes":
                    return await self._confirm(pending)
                intent = interpret(text)
                retry, self.retry = self.retry, None
                if retry and not intent.get("dish_id") and intent["action"] in {"select", "quantity"}:
                    count = intent.get("index") or intent["filters"]["quantity"]
                    intent = {**retry, "filters": {**retry["filters"], "quantity": count}}
                if intent.get("city", self.city) != self.city:
                    return f"Your delivery city is {self.city}. Update your profile before changing cities."
                return await self._respond(text, intent)
            except (ToolFailure, ValueError) as exc:
                return str(exc)

    async def _confirm(self, pending):
        if not pending:
            return "There is no pending confirmation. What would you like to order or preview?"
        kind, key = pending
        if kind == "cancel":
            cancelled = await self._call("cancel_order", order_id=key)
            return f"Order {key} is {cancelled['status']}."
        result = await self._call("place_order", confirmation_id=key, confirmed=True)
        if result["status"] == "AWAITING_SECOND_CONFIRMATION":
            self.pending = ("order", result["confirmation_id"])
            return (f"₹{result['total']} exceeds ₹2,000. No order placed yet. "
                    "Reply yes again to confirm this total, or no to stop.")
        self.last_order = result["order_id"]
        self.options, self.limits = [], {}
        return f"Order {self.last_order} placed for ₹{result['total']}. Say track to check its status."

    async def _preview(self, *, check_empty=False):
        if check_empty and not (await self._call("view_cart"))["items"]:
            return "Your cart is empty. What would you like to order?"
        preview = await self._call("preview_order")
        if not self._fits(preview):
            return "The cart conflicts with your request. Clear or edit it before checkout."
        self.pending = ("order", preview["confirmation_id"])
        return (f"Cart preview · {preview['restaurant_id']}\n{cart_text(preview)}\n"
                "Allergen labels may be incomplete. Verify with the restaurant.\n"
                "Place this simulated order? Reply yes or no.")

    def _fits(self, cart):
        if cart["total"] > self.limits.get("max_price", float("inf")):
            return False
        if cart.get("eta") and cart["eta"] > self.limits.get("max_eta", float("inf")):
            return False
        return not any(set(self.limits.get("allergens", ())) & set(i["allergens"])
                       for i in cart["items"])

    async def _respond(self, text, intent):
        action = intent["action"]
        if action == "clarify":
            return intent["message"]
        if action == "no":
            return "Stopped. Your cart is unchanged. Say preview to review it again."
        if action in ("track", "cancel"):
            key = intent.get("order_id") or self.last_order
            if not key:
                return "Which order ID should I use?"
            order = await self._call("track_order", order_id=key)
            if action == "cancel" and order["status"] in ("PLACED", "ACCEPTED"):
                self.pending = ("cancel", key)
                return f"Cancel order {key} for ₹{order['total']}? Reply yes or no."
            return f"Order {key} is {order['status']}."
        if action == "preview":
            return await self._preview(check_empty=True)
        if action == "cart":
            return cart_text(await self._call("view_cart"))
        if action == "clear":
            await self._call("add_to_cart", action="clear")
            self.options, self.limits = [], {}
            return "Cart cleared."
        if action == "select":
            index = intent["index"]
            if not 1 <= index <= len(self.options):
                return "Which dish would you like? Ask for recommendations first."
            return await self._add(*self.options[index - 1])
        if action in ("quantity", "swap"):
            return await self._edit(intent)
        if action not in ("order", "search"):
            return "What would you like to order?"
        intent = await plan(text, intent)
        self.options = []
        filters = self._filters(intent["filters"])
        found = await self._call("search_restaurants", **filters)
        for shop in found["restaurants"]:
            if intent.get("restaurant") and shop["name"].casefold() != intent["restaurant"].casefold():
                continue
            if intent.get("meal") and not filters.get("food") and shop["cuisine"] == "Desserts":
                continue
            self.options.append((shop["best_dish"], filters, shop["name"]))
        if not self.options:
            if intent.get("restaurant"):
                return (f"I found no eligible match at {intent['restaurant']} in {self.city}. "
                        "Which other restaurant should I try?")
            if filters.get("quantity", 1) > 1:
                self.retry = intent
                cap = min(self.budget, filters.get("max_price", self.budget))
                return (f"No eligible match for {filters['quantity']} portions within ₹{cap} total. "
                        "How many portions should I search for instead?")
            return ("I couldn't find an eligible match in your city within the requested limits. "
                    "Would you like a different dish or quantity?")
        if action == "order":
            return await self._add(*self.options[0])
        lines = [f"{i}. {d['name']} at {name} · ₹{d['total']} · ~{d['eta']} min"
                 for i, (d, _, name) in enumerate(self.options[:5], 1)]
        self.options = self.options[:5]
        return "\n".join(lines + ["Prices exclude fees. Say select 1 to review the first option."])

    def _filters(self, requested):
        filters = self.limits | requested
        for key in ("max_price", "max_eta"):
            if key in self.limits:
                filters[key] = min(self.limits[key], filters[key])
        filters["allergens"] = sorted(set(self.limits.get("allergens", []))
                                      | set(requested.get("allergens", [])))
        diets = ("jain", "veg", "eggetarian", "nonveg")
        active = [d for d in diets if d in (self.limits.get("diet"), requested.get("diet"))]
        if active:
            filters["diet"] = active[0]
        return filters

    async def _add(self, dish, filters, shop, **edit):
        if not edit:
            cart = await self._call("view_cart")
            if cart["items"]:
                if cart["restaurant_id"] != dish["restaurant_id"]:
                    return "Your cart is from another restaurant. Say clear cart before switching."
                eligible = await self._call("get_menu", restaurant_id=cart["restaurant_id"],
                                            **{k: filters[k] for k in ("diet", "allergens", "max_eta")
                                               if k in filters})
                ids = {d["id"] for d in eligible["dishes"]}
                if any(i["dish_id"] not in ids for i in cart["items"]):
                    return "Your existing items conflict with this request. Clear the cart before switching."
        args = dict(dish_id=dish["id"], quantity=filters.get("quantity", 1), **edit)
        if "max_price" in filters:
            args["max_price"] = filters["max_price"]
        await self._call("add_to_cart", **args)
        self.limits = {k: filters[k] for k in ("max_price", "max_eta", "allergens", "diet")
                       if k in filters}
        self.options = []
        return f"{shop} · spice {dish['spice_level']}/5\n" + await self._preview()

    async def _edit(self, intent):
        cart = await self._call("view_cart")
        target = (intent.get("target") or "").casefold()
        items = [i for i in cart["items"] if target in i["name"].casefold()]
        if intent.get("dish_id"):
            items = [i for i in items if i["dish_id"] == intent["dish_id"]]
        if len(items) != 1:
            return "Which dish should I change?"
        old = items[0]
        filters = self._filters(intent["filters"])
        if intent["action"] == "quantity":
            count = filters["quantity"]
            if count == 0:
                remaining = await self._call("add_to_cart", action="remove", dish_id=old["dish_id"])
                if not remaining["items"]:
                    self.limits = {}
                return f"Removed {old['name']}. " + cart_text(remaining)
            total = cart["total"] + (count - old["quantity"]) * old["price"]
            cap = min(self.budget, filters.get("max_price", self.budget))
            if total > cap:
                return f"That would cost ₹{total}, above ₹{cap}. Your cart is unchanged."
            await self._call("add_to_cart", action="set", dish_id=old["dish_id"],
                             quantity=count, max_price=filters.get("max_price"))
            return await self._preview()
        menu = await self._call("get_menu", restaurant_id=cart["restaurant_id"])
        current = next((d for d in menu["dishes"] if d["id"] == old["dish_id"]), None)
        if current is None:
            return "This item is no longer available. Please review your cart."
        filters.setdefault("quantity", old["quantity"])
        if intent.get("less_spicy"):
            filters.pop("spice", None)
        choices = await self._call("get_menu", restaurant_id=cart["restaurant_id"], **filters)
        occupied = {i["dish_id"] for i in cart["items"]}
        candidates = sorted(choices["dishes"], key=lambda d: target not in d["name"].casefold())
        for dish in candidates:
            if dish["id"] in occupied:
                continue
            if not filters.get("food") and dish["veg_type"] != current["veg_type"]:
                continue
            if intent.get("less_spicy") and dish["spice_level"] >= current["spice_level"]:
                continue
            return await self._add(dish, filters, menu["restaurant"]["name"], action="swap",
                                   replace_dish_id=old["dish_id"])
        return "No suitable replacement here. Your cart is unchanged. Try another dish?"
