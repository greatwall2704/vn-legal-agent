"""Server-Sent Events (SSE) formatting."""
from __future__ import annotations

import json


def format_sse(event: str, data: dict) -> bytes:
    """`event: <e>\ndata: <json>\n\n`. The JSON keeps Vietnamese text as-is (no escaping)."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")
