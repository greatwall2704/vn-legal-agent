"""Unit tests for the Gemini adapter using httpx.MockTransport. No real Gemini calls, no DB needed.

Run: docker compose run --rm --no-deps api pytest -q tests/test_gemini.py
"""
from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from app.llm.gemini import GeminiProvider
from app.llm.types import (
    LLMError,
    LLMFatalError,
    LLMOverloaded,
    LLMRateLimited,
    LLMTransientError,
    Message,
)

KEY = "test-key-123"

SSE_OK = (
    'data: {"candidates":[{"content":{"parts":[{"text":"nghi...","thought":true}]}}]}\n\n'
    'data: {"candidates":[{"content":{"parts":[{"text":"Xin "}]}}]}\n\n'
    'data: {"candidates":[{"content":{"parts":[{"text":"chào"}]},"finishReason":"STOP"}]}\n\n'
).encode("utf-8")

PER_DAY_ID = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
PER_MIN_ID = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"


def make(handler) -> GeminiProvider:  # type: ignore[no-untyped-def]
    return GeminiProvider(
        SecretStr(KEY),
        base_url="https://g.test/v1beta",
        timeout_s=5,
        transport=httpx.MockTransport(handler),
    )


def quota_body(quota_id: str) -> bytes:
    """A 429 body in the style of google.rpc.QuotaFailure (a sample; must be verified against a real response)."""
    return json.dumps(
        {
            "error": {
                "code": 429,
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": quota_id}],
                    }
                ],
            }
        }
    ).encode()


async def collect(provider: GeminiProvider) -> list[str]:
    return [t async for t in provider.stream("m", [Message("user", "hi")])]


@pytest.mark.anyio
async def test_stream_yields_text_parts_and_skips_thoughts() -> None:
    p = make(lambda req: httpx.Response(200, content=SSE_OK))
    assert await collect(p) == ["Xin ", "chào"]


@pytest.mark.anyio
async def test_request_uses_header_not_query_for_key() -> None:
    seen: dict[str, str] = {}

    def h(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["key"] = req.headers.get("x-goog-api-key", "")
        return httpx.Response(200, content=SSE_OK)

    await collect(make(h))
    assert KEY not in seen["url"]
    assert seen["key"] == KEY
    assert seen["url"].endswith("/models/m:streamGenerateContent?alt=sse")


@pytest.mark.anyio
async def test_503_raises_overloaded() -> None:
    p = make(lambda req: httpx.Response(503, json={"error": {"code": 503}}))
    with pytest.raises(LLMOverloaded):
        await collect(p)


@pytest.mark.anyio
async def test_429_per_day_quota() -> None:
    p = make(lambda req: httpx.Response(429, content=quota_body(PER_DAY_ID)))
    with pytest.raises(LLMRateLimited) as ei:
        await collect(p)
    assert ei.value.kind == "ngay"
    assert ei.value.quota_id == PER_DAY_ID


@pytest.mark.anyio
async def test_429_per_minute() -> None:
    p = make(lambda req: httpx.Response(429, content=quota_body(PER_MIN_ID)))
    with pytest.raises(LLMRateLimited) as ei:
        await collect(p)
    assert ei.value.kind == "phut"


@pytest.mark.anyio
async def test_429_unknown_body() -> None:
    p = make(lambda req: httpx.Response(429, content=b"oops"))
    with pytest.raises(LLMRateLimited) as ei:
        await collect(p)
    assert ei.value.kind == "khong_ro"
    assert ei.value.quota_id is None


@pytest.mark.anyio
async def test_429_list_body() -> None:
    body = json.dumps([json.loads(quota_body(PER_DAY_ID))]).encode()
    p = make(lambda req: httpx.Response(429, content=body))
    with pytest.raises(LLMRateLimited) as ei:
        await collect(p)
    assert ei.value.kind == "ngay"


@pytest.mark.anyio
async def test_401_raises_fatal() -> None:
    p = make(lambda req: httpx.Response(401, json={"error": {"code": 401}}))
    with pytest.raises(LLMFatalError):
        await collect(p)


@pytest.mark.anyio
async def test_404_is_transient() -> None:
    p = make(lambda req: httpx.Response(404, json={"error": {"code": 404}}))
    with pytest.raises(LLMTransientError):
        await collect(p)


@pytest.mark.anyio
async def test_midstream_error_event() -> None:
    body = (
        b'data: {"candidates":[{"content":{"parts":[{"text":"A"}]}}]}\n\n'
        b'data: {"error":{"code":500,"status":"INTERNAL","message":"boom"}}\n\n'
    )
    p = make(lambda req: httpx.Response(200, content=body))
    got: list[str] = []
    with pytest.raises(LLMTransientError):
        async for t in p.stream("m", [Message("user", "hi")]):
            got.append(t)
    assert got == ["A"]


@pytest.mark.anyio
async def test_blocked_finish_reason_is_transient() -> None:
    body = b'data: {"candidates":[{"finishReason":"SAFETY"}]}\n\n'
    p = make(lambda req: httpx.Response(200, content=body))
    with pytest.raises(LLMTransientError) as ei:
        await collect(p)
    assert str(ei.value) == "bi_chan:SAFETY"


@pytest.mark.anyio
async def test_generate_returns_text() -> None:
    body = {
        "candidates": [{"content": {"parts": [{"text": "Xin chào"}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2},
    }
    p = make(lambda req: httpx.Response(200, json=body))
    result = await p.generate("m", [Message("user", "hi")])
    assert result.text == "Xin chào"
    assert result.prompt_tokens == 7
    assert result.output_tokens == 2


@pytest.mark.anyio
async def test_error_message_never_contains_key() -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"fail {req.url} key={KEY}", request=req)

    handlers = (
        boom,
        lambda r: httpx.Response(503, json={"error": {"code": 503}}),
        lambda r: httpx.Response(429, content=b"x"),
    )
    for handler in handlers:
        with pytest.raises(LLMError) as ei:
            await collect(make(handler))
        assert KEY not in str(ei.value)
        assert KEY not in (ei.value.body_excerpt or "")
