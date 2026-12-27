"""Authenticated NDJSON conversation stream over the same MCP endpoint as the CLI."""

import asyncio
import hashlib
import json
from dataclasses import dataclass, field
from time import monotonic
from typing import Annotated

import httpx
from anyio import CancelScope
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, ConfigDict, Field

from .agent import Agent
from .auth import current_user


router = APIRouter(prefix="/api", tags=["chat"])
_TTL = 30 * 60
_CAPACITY = 256


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=2000)


@dataclass
class _Conversation:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    used: float = field(default_factory=monotonic)
    agent: Agent | None = None
    profile_digest: bytes = b""


def _conversation(app, authorization):
    # This lookup and the lock acquisition run on one ASGI worker's event loop
    # without yielding. Only idle conversations are eligible for eviction.
    if not hasattr(app.state, "conversations"):
        app.state.conversations = {}
    cache = app.state.conversations
    cutoff = monotonic() - _TTL
    for key, item in list(cache.items()):
        if not item.lock.locked() and item.used < cutoff:
            del cache[key]
    key = hashlib.sha256(authorization.split(None, 1)[1].encode()).digest()
    if key not in cache:
        if len(cache) >= _CAPACITY:
            idle = [k for k, v in cache.items() if not v.lock.locked()]
            if not idle:
                return None
            del cache[min(idle, key=lambda k: cache[k].used)]
        cache[key] = _Conversation()
    return cache[key]


async def _reply(app, authorization, conversation, text):
    # The MCP context managers enter and exit in the same task. The in-process
    # transport shares the active server lifespan and still authenticates tools.
    async with asyncio.timeout(45), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000",
        headers={"Authorization": authorization}, trust_env=False, timeout=20,
    ) as client:
        response = await client.get("/api/profile")
        response.raise_for_status()
        profile = response.json()
        digest = hashlib.sha256(response.content).digest()
        if conversation.agent is None or conversation.profile_digest != digest:
            conversation.agent = Agent(None, profile["city"], profile["budget"])
            conversation.profile_digest = digest
        agent = conversation.agent
        async with streamable_http_client("http://localhost:8000/mcp", http_client=client) as streams:
            async with ClientSession(*streams[:2]) as session:
                await session.initialize()
                agent.session = session
                try:
                    return await agent.reply(text)
                finally:
                    agent.session = None


def _event(kind, **data):
    return json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n"


async def _stream(app, authorization, text):
    conversation = _conversation(app, authorization)
    if conversation is None or conversation.lock.locked():
        yield _event("error", text="Another request is in progress. Wait before trying again.")
        return
    async with conversation.lock:
        if conversation.agent:
            conversation.agent.trace = []
        task = asyncio.create_task(_reply(app, authorization, conversation, text))
        sent = 0
        completed = False
        try:
            while True:
                await asyncio.wait([task], timeout=0.025)
                agent = conversation.agent
                while agent and sent < len(agent.trace) and "ms" in agent.trace[sent]:
                    step = agent.trace[sent]
                    sent += 1
                    yield _event("tool", tool=step["tool"], ms=step["ms"], ok=step["ok"])
                if task.done():
                    break
            answer = task.result()
            for start in range(0, len(answer), 32):
                yield _event("delta", text=answer[start:start + 32])
                await asyncio.sleep(0)
            yield _event("done", order_id=agent.last_order, pending=bool(agent.pending))
            completed = True
        except Exception:
            # A failed transport can leave a write committed. Never replay it.
            yield _event("error", text="Chat was interrupted. Check your cart or orders before retrying.")
        finally:
            # A disconnected browser may never have seen the preview. Discard
            # its pending confirmation and finish closing the MCP transport.
            if not completed:
                if not task.done():
                    task.cancel()
                with CancelScope(shield=True):
                    await asyncio.gather(task, return_exceptions=True)
                conversation.agent = None
            conversation.used = monotonic()


@router.post("/chat", response_class=StreamingResponse)
async def chat(request: Request, body: Message, user_id: Annotated[str, Depends(current_user)]):
    return StreamingResponse(
        _stream(request.app, request.headers["authorization"], body.text),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
