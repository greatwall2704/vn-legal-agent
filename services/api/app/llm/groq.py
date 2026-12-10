"""Groq adapter over its OpenAI-compatible REST API using httpx (no SDK), mirroring `gemini.py` (D-23).

Used for `openai/gpt-oss-120b`. It is a reasoning model: only `content` is kept, the separate `reasoning` field is dropped,
and `reasoning_effort` defaults to "low" to keep latency and token use (free tier: 8000 tokens/minute) down;
the answer chain uses `GROQ_REASONING_EFFORT_ANSWER` (default "medium", D-25).
The key is sent in the `Authorization` header only; error messages never contain it.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
from pydantic import SecretStr

from app.llm.gemini import _excerpt, classify_http_error
from app.llm.types import LLMError, LLMRateLimited, LLMResult, LLMTransientError, Message


def _classify(status: int, body: bytes, secret: str | None) -> LLMError:
    """Like Gemini's, but Groq's 429 says the exhausted window in its message ("... per day (RPD)")."""
    if status != 429:
        return classify_http_error(status, body, secret=secret)
    text = body.decode("utf-8", errors="replace")
    kind = "ngay" if "per day" in text else "phut" if "per minute" in text else "khong_ro"
    return LLMRateLimited(f"rate_limited:{kind}", kind=kind, status=status, body_excerpt=_excerpt(body, secret))


class GroqProvider:
    """Call Groq `chat/completions`, streaming or not."""

    name = "groq"

    def __init__(
        self,
        api_key: SecretStr,
        *,
        base_url: str,
        timeout_s: float,
        reasoning_effort: str = "low",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._key = api_key
        self._effort = reasoning_effort
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(connect=10, read=timeout_s, write=10, pool=10),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def _secret(self) -> str | None:
        return self._key.get_secret_value() or None

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key.get_secret_value()}", "Content-Type": "application/json"}

    def _body(
        self, model: str, messages: list[Message], system: str | None, temperature: float,
        max_output_tokens: int | None, stream: bool,
    ) -> dict[str, Any]:
        msgs = [{"role": "system", "content": system}] if system is not None else []
        msgs += [{"role": "assistant" if m.role == "model" else "user", "content": m.text} for m in messages]
        body: dict[str, Any] = {
            "model": model, "messages": msgs, "temperature": temperature,
            "reasoning_effort": self._effort, "stream": stream,
        }
        if max_output_tokens is not None:
            body["max_completion_tokens"] = max_output_tokens
        return body

    async def stream(
        self,
        model: str,
        messages: list[Message],
        *,
        system: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        """Yield each piece of answer text. Closing the generator disconnects."""
        body = self._body(model, messages, system, temperature, max_output_tokens, stream=True)
        emitted = False
        try:
            async with self._client.stream("POST", self._url, json=body, headers=self._headers()) as resp:
                if resp.status_code != 200:
                    raise _classify(resp.status_code, await resp.aread(), self._secret())
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[len("data:"):].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        raise LLMTransientError("json_hong") from None
                    if not isinstance(chunk, dict):
                        raise LLMTransientError("json_hong")
                    if "error" in chunk:
                        raise _classify(500, json.dumps(chunk).encode("utf-8"), self._secret())
                    choices = chunk.get("choices") or [{}]
                    text = ((choices[0] or {}).get("delta") or {}).get("content") or ""
                    if text:
                        emitted = True
                        yield text
        except httpx.HTTPError as exc:
            raise LLMTransientError(type(exc).__name__) from None
        if not emitted:
            raise LLMTransientError("rong")

    async def generate(
        self,
        model: str,
        messages: list[Message],
        *,
        system: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> LLMResult:
        """Call once, without streaming."""
        body = self._body(model, messages, system, temperature, max_output_tokens, stream=False)
        try:
            resp = await self._client.post(self._url, json=body, headers=self._headers())
        except httpx.HTTPError as exc:
            raise LLMTransientError(type(exc).__name__) from None
        if resp.status_code != 200:
            raise _classify(resp.status_code, resp.content, self._secret())
        try:
            data = resp.json()
            text = data["choices"][0]["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise LLMTransientError("json_hong") from None
        if not text:
            raise LLMTransientError("rong")
        usage = data.get("usage") or {}
        return LLMResult(
            text=text, model=str(data.get("model", model)),
            prompt_tokens=usage.get("prompt_tokens"), output_tokens=usage.get("completion_tokens"),
        )
