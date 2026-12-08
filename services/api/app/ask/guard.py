"""Wait on an awaitable while watching for client disconnect (shared by the ask pipeline and the analysis graph)."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

# Sentinel returned by `guard` when the client disconnected before `aw` finished.
DISCONNECTED: object = object()


async def guard(
    aw: Awaitable[Any], is_disconnected: Callable[[], Awaitable[bool]], poll_s: float
) -> Any:
    """Wait for `aw`, asking every `poll_s` seconds whether the client is still connected; if it disconnected, cancel `aw` and return `DISCONNECTED`."""
    task = asyncio.ensure_future(aw)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=poll_s)
            if done:
                return task.result()
            if await is_disconnected():
                task.cancel()
                await asyncio.wait({task})
                return DISCONNECTED
    except BaseException:
        # Cancelled from outside (or on error): do not let the child task keep running
        task.cancel()
        raise
