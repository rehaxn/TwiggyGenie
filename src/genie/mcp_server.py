"""Stateless Streamable HTTP endpoint sharing the commerce application's lifespan."""
import os

from fastapi import Request
from fastapi.security import HTTPBearer
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.concurrency import run_in_threadpool

from . import auth, mcp_catalog, mcp_commerce


class MCPTransport:
    def __init__(self):
        hosts = ["localhost", "127.0.0.1", "[::1]"]
        allowed = hosts + [f"{h}:*" for h in hosts]
        origins = [f"http://{h}" for h in allowed]
        if public := os.getenv("GENIE_MCP_HOST"):
            allowed.append(public)
            origins.append(f"https://{public}")
        security = TransportSecuritySettings(allowed_hosts=allowed, allowed_origins=origins)
        server = FastMCP(
            "Twiggy Genie", stateless_http=True, json_response=True, log_level="WARNING",
            streamable_http_path="/mcp", transport_security=security,
            instructions="Use the signed-in user's profile. Preview and wait for explicit consent before ordering.",
        )
        mcp_catalog.register(server)
        mcp_commerce.register(server)
        # Initialize the SDK's session manager. The outer app routes /mcp exactly.
        server.streamable_http_app()
        self.manager = server.session_manager
        self.bearer = HTTPBearer(auto_error=False)

    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        credentials = await self.bearer(request)
        request.state.mcp_user = await run_in_threadpool(auth.current_user, request, credentials)
        await self.manager.handle_request(scope, receive, send)
