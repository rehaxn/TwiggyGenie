"""Interactive MCP client. Run with python -m genie.chat."""
import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import logging
import os
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .agent import Agent
from .parser import DIETS, allergen_names


@asynccontextmanager
async def connect(profile=None, *, base=None, token=None, app=None):
    """Use a disposable in-process server or an explicitly selected remote API."""
    async with AsyncExitStack() as stack:
        transport = None
        if not base:
            if token:
                raise ValueError("Provide --server when using a saved account token.")
            from .api import create_app
            app = app or create_app("sqlite://")
            await stack.enter_async_context(app.router.lifespan_context(app))
            transport = httpx.ASGITransport(app=app)
            base = "http://localhost:8000"
        endpoint = httpx.URL(base)
        local = endpoint.host in {"localhost", "127.0.0.1", "::1"}
        if endpoint.scheme != "https" and not (local and endpoint.scheme == "http"):
            raise ValueError("Use HTTPS for remote servers.")
        client = await stack.enter_async_context(httpx.AsyncClient(
            transport=transport, trust_env=False, timeout=20,
        ))
        base = base.rstrip("/")
        if not token:
            response = await client.post(base + "/api/eval/token", json=profile)
            response.raise_for_status()
            token = response.json()["token"]
        client.headers["Authorization"] = f"Bearer {token}"
        response = await client.get(base + "/api/profile")
        response.raise_for_status()
        saved = response.json()
        read, write, _ = await stack.enter_async_context(
            streamable_http_client(base + "/mcp", http_client=client)
        )
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        yield Agent(session, saved["city"], saved["budget"]), saved


async def chat(args):
    profile = dict(city=args.city, budget=args.budget, diet=args.diet,
                   allergens=allergen_names(args.exclude.casefold()) if args.exclude else [])
    token = os.getenv("GENIE_TOKEN") if args.server else None
    async with connect(profile, base=args.server, token=token) as (agent, saved):
        print(f"Twiggy Genie · Simulated orders · {saved['city']} · {saved['diet']} · ₹{saved['budget']}")
        print("Saved exclusions:", ", ".join(saved["allergens"]) or "none")
        if all(os.getenv(k) for k in ("GENIE_MODEL", "GENIE_MODEL_URL", "GENIE_MODEL_KEY")):
            print("Model enabled. Food requests may be sent to your configured endpoint.")
        else:
            print("Local English parser enabled.")
        print("Try 'recommend paneer', 'select 1', 'make it two', 'preview', 'track' or 'exit'.")
        while True:
            try:
                line = await asyncio.to_thread(input, "you> ")
            except EOFError:
                break
            if line.strip().casefold() in {"exit", "quit"}:
                break
            answer = await agent.reply(line)
            if args.trace and agent.trace:
                print(" → ".join(f"{step['tool']} ({step['ms']} ms)" for step in agent.trace))
            print(answer)


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger().setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", help="API base URL. Default is a temporary local server.")
    parser.add_argument("--city", default="Bengaluru")
    parser.add_argument("--diet", choices=DIETS, default="nonveg")
    parser.add_argument("--budget", type=int, default=500)
    parser.add_argument("--exclude", help="Comma-separated allergen tags")
    parser.add_argument("--trace", action="store_true")
    args = parser.parse_args()
    try:
        asyncio.run(chat(args))
    except KeyboardInterrupt:
        pass
    except (ValueError, httpx.HTTPError) as exc:
        parser.error(str(exc))
    except ExceptionGroup:
        parser.error("MCP session interrupted. Check credentials and cart status before retrying.")


if __name__ == "__main__":
    main()
