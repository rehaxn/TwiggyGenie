"""Run the official MCP client against a disposable loopback server."""
import argparse
import asyncio
from contextlib import contextmanager
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import threading
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import uvicorn

from genie.api import create_app


@contextmanager
def local_api():
    with TemporaryDirectory() as folder, socket.socket() as sock:
        app = create_app(f"sqlite:///{Path(folder).as_posix()}/test.db")
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("Local server failed to start")
                time.sleep(0.05)
            else:
                raise TimeoutError("Local server startup timed out")
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join()


async def check(base, inspector):
    async with httpx.AsyncClient(trust_env=False, timeout=15) as http:
        profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500)
        response = await http.post(base + "/api/eval/token", json=profile)
        response.raise_for_status()
        token = response.json()["token"]
        http.headers["Authorization"] = f"Bearer {token}"
        if inspector:
            # Only the ephemeral test account is used in this subprocess.
            for method, args in [("tools/list", []), ("tools/call", ["--tool-name", "view_cart"])]:
                result = subprocess.run([
                    "node", inspector, base + "/mcp", "--transport", "http", "--method", method,
                    *args, "--header", f"Authorization: Bearer {token}",
                ], capture_output=True, text=True, encoding="utf-8", timeout=30)
                expected = "search_restaurants" if not args else "items"
                if result.returncode or expected not in result.stdout:
                    raise RuntimeError((result.stderr + result.stdout).replace(token, "[redacted]")[:900])
                print("MCP Inspector", method, "passed")
        async with streamable_http_client(base + "/mcp", http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                info = await session.initialize()
                tools = (await session.list_tools()).tools
                assert len(tools) == 8
                print(info.serverInfo.name, info.protocolVersion, len(tools), "tools")

                async def call(name, **params):
                    result = await session.call_tool(name, params)
                    assert not result.isError and result.structuredContent, result.content
                    return result.structuredContent

                filters = dict(spice=4, max_price=300, max_eta=30)
                search = await call("search_restaurants", **filters)
                restaurant = search["restaurants"][0]
                menu = await call("get_menu", restaurant_id=restaurant["id"], **filters)
                dish = menu["dishes"][0]
                assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
                await call("add_to_cart", dish_id=dish["id"])
                cart = await call("view_cart")
                preview = await call("preview_order")
                assert cart["total"] == preview["total"] == dish["price"]
                print(dish["name"], cart["total"], "INR", preview["eta"], "minutes")
                # Simulate the test user's affirmative answer after inspecting the preview.
                placed = await call("place_order", confirmation_id=preview["confirmation_id"], confirmed=True)
                tracked = await call("track_order", order_id=placed["order_id"])
                cancelled = await call("cancel_order", order_id=placed["order_id"])
                assert tracked["status"] == "PLACED" and cancelled["status"] == "CANCELLED"
                print("All eight tools passed, including placement, tracking and cancellation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--inspector", type=Path, help="Optional path to Inspector CLI index.js")
    with local_api() as base:
        asyncio.run(check(base, parser.parse_args().inspector))
