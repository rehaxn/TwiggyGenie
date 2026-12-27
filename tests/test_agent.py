"""Conversation regressions using an actual MCP client and the real ASGI service."""
import asyncio
import json
from pathlib import Path

import pytest

from genie.chat import connect


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("GENIE_MODEL_KEY", raising=False)


def tools(agent):
    return [entry["tool"] for entry in agent.trace]


def test_multiturn_swap_confirmation_tracking_and_cancel():
    async def run():
        async with connect(dict(city="Bengaluru", diet="nonveg", allergens=[])) as (a, _):
            assert "Which dish" in await a.reply("make it two")
            assert "spice 4/5" in await a.reply("order spicy paneer")
            assert "2 ×" in await a.reply("make it two")
            answer = await a.reply("swap the paneer for something less spicy")
            assert "2 × Paneer" in answer and "spice 2/5" in answer
            assert "place_order" not in tools(a)
            assert "placed" in await a.reply("yes")
            assert tools(a) == ["place_order"]
            assert "no pending" in await a.reply("yes")
            assert "PLACED" in await a.reply("track")
            assert "Cancel order" in await a.reply("cancel")
            assert "CANCELLED" in await a.reply("yes")
            assert "empty" in await a.reply("cart")
    asyncio.run(run())


def test_browse_select_decline_and_budget():
    async def run():
        async with connect(dict(city="Bengaluru", diet="veg", allergens=[])) as (a, _):
            assert "select 1" in await a.reply("recommend spicy paneer under 300")
            assert tools(a) == ["search_restaurants"]
            assert "preview" in await a.reply("select 1")
            assert "unchanged" in await a.reply("make it two")
            assert "no pending" in await a.reply("yes")
            assert "1 ×" in await a.reply("preview")
            await a.reply("yes but change the price")
            assert "no pending" in await a.reply("yes")
            await a.reply("preview")
            await a.reply("no")
            assert "no pending" in await a.reply("yes")
            await a.reply("clear cart")
            assert "empty" in await a.reply("preview")
    asyncio.run(run())


def test_high_value_order():
    async def run():
        async with connect(dict(city="Bengaluru", diet="veg", allergens=[], budget=5000)) as (a, _):
            assert "preview" in await a.reply("order 12 spicy paneer from Chaat House 49")
            assert "yes again" in await a.reply("yes")
            assert a.last_order is None
            assert "placed" in await a.reply("yes")
            assert a.last_order
    asyncio.run(run())


def test_catalogue_intents_first_turn():
    cases = json.loads(Path("data/intents.json").read_text(encoding="utf-8"))
    dishes = {d["id"]: d for d in json.loads(Path("data/dishes.json").read_text(encoding="utf-8"))}

    async def run():
        for case in cases:
            profile, expect = case["profile"], case["expect"]
            async with connect(profile) as (a, _):
                text = await a.reply(case["text"])
                assert "place_order" not in tools(a)
                if expect.get("asks_clarifying_question"):
                    assert "?" in text and "add_to_cart" not in tools(a)
                if case["id"] == 5:
                    assert "₹400" in text and "add_to_cart" not in tools(a)
                if case["id"] == 6:
                    assert "Spice House 7" in text and "add_to_cart" not in tools(a)
                cart = await a._call("view_cart")
                if cart["items"]:
                    assert "preview" in text
                    assert cart["total"] <= min(profile.get("budget", 500), expect.get("max_total", 500))
                    for line in cart["items"]:
                        dish = dishes[line["dish_id"]]
                        assert not set(profile["allergens"]).intersection(dish["allergens"])
                        if profile["diet"] == "jain":
                            assert dish["jain_friendly"]
                        if profile["diet"] in {"veg", "jain"}:
                            assert dish["veg_type"] == "veg"
                else:
                    assert "?" in text
    asyncio.run(run())
