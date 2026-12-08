"""Unit tests for the Groq adapter using httpx.MockTransport (D-23). No real Groq calls.

Run: docker compose exec api pytest -q tests/test_groq.py
"""
from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from app.llm.groq import GroqProvider
from app.llm.types import LLMFatalError, LLMOverloaded, LLMRateLimited, LLMTransientError, Message

pytestmark = pytest.mark.anyio

KEY = "gsk-test-123"
MODEL = "openai/gpt-oss-120b"


def make(handler) -> GroqProvider:  # type: ignore[no-untyped-def]
    return GroqProvider(SecretStr(KEY), base_url="https://g.test/openai/v1", timeout_s=5,
                        transport=httpx.MockTransport(handler))


def _sse(*chunks: dict) -> bytes:
    return "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks).encode() + b"data: [DONE]\n\n"


def _delta(**d: str) -> dict:
    return {"choices": [{"index": 0, "delta": d}]}


async def test_stream_yields_content_only_and_builds_request() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, content=_sse(_delta(reasoning="nghĩ..."), _delta(content="Xin "), _delta(content="chào")))

    p = make(handler)
    out = [t async for t in p.stream(MODEL, [Message("user", "Hỏi"), Message("model", "Đáp"), Message("user", "Tiếp")],
                                     system="Hệ thống")]
    assert "".join(out) == "Xin chào"
    assert seen["url"] == "https://g.test/openai/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    b = seen["body"]
    assert b["model"] == MODEL and b["stream"] is True and b["reasoning_effort"] == "low"
    assert [m["role"] for m in b["messages"]] == ["system", "user", "assistant", "user"]
    assert b["messages"][0]["content"] == "Hệ thống"


@pytest.mark.parametrize(
    ("status", "message", "err", "kind"),
    [
        (429, "Rate limit reached ... on requests per day (RPD): Limit 1000", LLMRateLimited, "ngay"),
        (429, "Rate limit reached ... on tokens per minute (TPM): Limit 8000", LLMRateLimited, "phut"),
        (503, "over capacity", LLMOverloaded, None),
        (401, "Invalid API Key", LLMFatalError, None),
        (413, "Request too large", LLMTransientError, None),
    ],
)
async def test_stream_http_errors(status: int, message: str, err: type, kind: str | None) -> None:
    body = json.dumps({"error": {"message": message, "type": "x"}}).encode()
    p = make(lambda req: httpx.Response(status, content=body))
    with pytest.raises(err) as ei:
        [t async for t in p.stream(MODEL, [Message("user", "q")])]
    if kind:
        assert ei.value.kind == kind
    assert KEY not in str(ei.value) and KEY not in (ei.value.body_excerpt or "")


async def test_stream_empty_answer_is_transient() -> None:
    p = make(lambda req: httpx.Response(200, content=_sse(_delta(reasoning="chỉ nghĩ"))))
    with pytest.raises(LLMTransientError, match="rong"):
        [t async for t in p.stream(MODEL, [Message("user", "q")])]


async def test_generate_returns_text_and_usage() -> None:
    body = {"model": MODEL, "choices": [{"message": {"role": "assistant", "content": "ok", "reasoning": "r"}}],
            "usage": {"prompt_tokens": 78, "completion_tokens": 18}}
    p = make(lambda req: httpx.Response(200, json=body))
    r = await p.generate(MODEL, [Message("user", "q")])
    assert (r.text, r.model, r.prompt_tokens, r.output_tokens) == ("ok", MODEL, 78, 18)
