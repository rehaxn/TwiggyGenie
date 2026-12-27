"""Bind the MCP transport's authenticated request to the existing route logic."""
import logging

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

log = logging.getLogger(__name__)


async def run_tool(ctx, function, **kwargs):
    request = ctx.request_context.request
    if request is None or not getattr(request.state, "mcp_user", None):
        raise ValueError("Authentication required")
    try:
        return await run_in_threadpool(
            function, request=request, user=request.state.mcp_user, **kwargs
        )
    except HTTPException as exc:
        raise ValueError(str(exc.detail)) from None
    except Exception as exc:
        log.error("Tool %s failed (%s)", function.__name__, type(exc).__name__)
        raise ValueError("Commerce operation failed. Check state before retrying.") from None
