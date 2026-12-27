"""Verify atomic cart edits through the public MCP transport."""

from test_mcp import call, client, token


def test_swap_preserves_other_lines_and_invalidates_preview(client):
    user = token(client, budget=1000)
    call(client, user, "add_to_cart", dish_id="D0001")
    call(client, user, "add_to_cart", dish_id="D0005")
    before = call(client, user, "preview_order")
    result = call(client, user, "add_to_cart", action="swap", replace_dish_id="D0001",
                  dish_id="D0009", quantity=2, max_price=742)
    assert result["total"] == 742
    assert {i["dish_id"]: i["quantity"] for i in result["items"]} == {"D0005": 1, "D0009": 2}
    call(client, user, "place_order", confirmation_id=before["confirmation_id"], error=True)


def test_failed_edits_preserve_cart_and_proof(client):
    user = token(client, budget=1000)
    call(client, user, "add_to_cart", dish_id="D0001")
    call(client, user, "add_to_cart", dish_id="D0005")
    original = call(client, user, "view_cart")
    proof = call(client, user, "preview_order")["confirmation_id"]
    swap = dict(action="swap", replace_dish_id="D0001", dish_id="D0009")
    for changes in (
        {"dish_id": "D0002"},  # chicken
        {"dish_id": "D0010"},  # peanut
        {"dish_id": "D0151"},  # second restaurant
        {"dish_id": "D0005"},  # destination already exists
        {"replace_dish_id": "D0011"},  # absent line
        {"replace_dish_id": None},
        {"action": "add"},
        {"quantity": 4, "max_price": 2000},  # saved limit still applies
        {"max_price": 513},  # 228 + 286
    ):
        call(client, user, "add_to_cart", error=True, **(swap | changes))
    call(client, user, "add_to_cart", dish_id="D0009", max_price=856, error=True)
    call(client, user, "add_to_cart", action="set", dish_id="D0001", quantity=2,
         max_price=971, error=True)
    assert call(client, user, "view_cart") == original
    assert call(client, user, "place_order", confirmation_id=proof)["status"] == "PLACED"


def test_only_line_can_move_to_another_restaurant(client):
    user = token(client)
    call(client, user, "add_to_cart", dish_id="D0001", max_price=343)
    cart = call(client, user, "add_to_cart", action="swap", replace_dish_id="D0001",
                dish_id="D0151", max_price=148)
    assert cart["restaurant_id"] == "R007" and cart["total"] == 148
    cart = call(client, user, "add_to_cart", action="set", dish_id="D0151",
                quantity=2, max_price=296)
    assert cart["total"] == 296
