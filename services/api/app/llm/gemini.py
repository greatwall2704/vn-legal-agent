"""Gemini adapter over REST using httpx (no SDK).

Why httpx: it can read the whole 429 body to tell per-minute from per-day exhaustion, it does not retry automatically
(each retry would be charged against RPD), and it can be simulated with `httpx.MockTransport`.

The key is sent in the `x-goog-api-key` header and never appears in the URL. Error messages contain only the error
type name, never the `str(exc)` of httpx.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, Literal

import httpx
from pydantic import SecretStr

from app.llm.types import (
    LLMError,
    LLMFatalError,
    LLMOverloaded,
    LLMRateLimited,
    LLMResult,
    LLMTransientError,
    Message,
)

# Maximum length of the error body that is kept (stored in the DB, contains no key)
_EXCERPT_MAX = 1000

# Finish reasons meaning the model was blocked: if no text has been emitted yet, treat it as a transient error
_BLOCKED_REASONS = frozenset({"SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST"})


def _excerpt(body: bytes, secret: str | None) -> str:
    """Take at most the first 1000 characters of the body, masking the key if it happens to appear."""
    text = body.decode("utf-8", errors="replace")[:_EXCERPT_MAX]
    if secret:
        text = text.replace(secret, "***")
    return text


def parse_quota_kind(body: bytes) -> tuple[Literal["phut", "ngay", "khong_ro"], str | None]:
    """Read `google.rpc.QuotaFailure` in the 429 body to tell whether the per-minute or the per-day quota is used up.

    The body may be an object `{"error": ...}` or an array `[{"error": ...}]`. `PerDay` takes priority
    if both `PerDay` and `PerMinute` appear at the same time.
    """
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return "khong_ro", None
    items = data if isinstance(data, list) else [data]

    quota_ids: list[str] = []
    for item in items:
        err = item.get("error") if isinstance(item, dict) else None
        if not isinstance(err, dict):
            continue
        for detail in err.get("details") or []:
            if not isinstance(detail, dict):
                continue
            if not str(detail.get("@type", "")).endswith("google.rpc.QuotaFailure"):
                continue
            for violation in detail.get("violations") or []:
                qid = violation.get("quotaId") if isinstance(violation, dict) else None
                if isinstance(qid, str):
                    quota_ids.append(qid)

    per_day = [q for q in quota_ids if "PerDay" in q]
    if per_day:
        return "ngay", per_day[0]
    per_minute = [q for q in quota_ids if "PerMinute" in q]
    if per_minute:
        return "phut", per_minute[0]
    return "khong_ro", quota_ids[0] if quota_ids else None


def classify_http_error(
    status: int, body: bytes, *, secret: str | None = None
) -> LLMError:
    """Convert an HTTP status code and error body into an LLM-layer error."""
    excerpt = _excerpt(body, secret)
    if status == 503:
        return LLMOverloaded("overloaded", status=status, body_excerpt=excerpt)
    if status == 429:
        kind, quota_id = parse_quota_kind(body)
        return LLMRateLimited(
            f"rate_limited:{kind}",
            kind=kind,
            quota_id=quota_id,
            status=status,
            body_excerpt=excerpt,
        )
    if status in (400, 401, 403):
        return LLMFatalError(f"http_{status}", status=status, body_excerpt=excerpt)
    return LLMTransientError(f"http_{status}", status=status, body_excerpt=excerpt)


def extract_text(chunk: dict[str, Any]) -> str:
    """Join the text of candidates[0], dropping the thinking parts (`thought: true`)."""
    candidates = chunk.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        return ""
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    return "".join(
        str(part.get("text", ""))
        for part in parts
        if isinstance(part, dict) and not part.get("thought")
    )


def _finish_reason(chunk: dict[str, Any]) -> str | None:
    candidates = chunk.get("candidates") or []
    if candidates and isinstance(candidates[0], dict):
        reason = candidates[0].get("finishReason")
        return reason if isinstance(reason, str) else None
    return None


class GeminiProvider:
    """Call Gemini `streamGenerateContent` and `generateContent` over REST."""

    name = "gemini"

    def __init__(
        self,
        api_key: SecretStr,
        *,
        base_url: str,
        timeout_s: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._key = api_key
        self._base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(connect=10, read=timeout_s, write=10, pool=10),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def _url(self, model: str, action: str) -> str:
        return f"{self._base_url}/models/{model}:{action}"

    def _headers(self) -> dict[str, str]:
        return {
            "x-goog-api-key": self._key.get_secret_value(),
            "Content-Type": "application/json",
        }

    def _secret(self) -> str | None:
        return self._key.get_secret_value() or None

    @staticmethod
    def _body(
        messages: list[Message],
        system: str | None,
        temperature: float,
        max_output_tokens: int | None,
    ) -> dict[str, Any]:
        config: dict[str, Any] = {"temperature": temperature}
        if max_output_tokens is not None:
            config["maxOutputTokens"] = max_output_tokens
        body: dict[str, Any] = {
            "contents": [
                {"role": m.role, "parts": [{"text": m.text}]} for m in messages
            ],
            "generationConfig": config,
        }
        if system is not None:
            body["systemInstruction"] = {"parts": [{"text": system}]}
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
        """Yield each piece of text as the model generates it. Closing the generator disconnects, and the model stops generating."""
        url = self._url(model, "streamGenerateContent") + "?alt=sse"
        body = self._body(messages, system, temperature, max_output_tokens)
        emitted = False
        try:
            async with self._client.stream(
                "POST", url, json=body, headers=self._headers()
            ) as resp:
                if resp.status_code != 200:
                    raw = await resp.aread()
                    raise classify_http_error(resp.status_code, raw, secret=self._secret())
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        chunk = json.loads(line[len("data:"):].strip())
                    except ValueError:
                        raise LLMTransientError("json_hong") from None
                    if not isinstance(chunk, dict):
                        raise LLMTransientError("json_hong")
                    if "error" in chunk:
                        err = chunk["error"] if isinstance(chunk["error"], dict) else {}
                        code = err.get("code")
                        status = code if isinstance(code, int) else 500
                        raw = json.dumps({"error": err}).encode("utf-8")
                        raise classify_http_error(status, raw, secret=self._secret())
                    text = extract_text(chunk)
                    if text:
                        emitted = True
                        yield text
                    reason = _finish_reason(chunk)
                    if reason in _BLOCKED_REASONS and not emitted:
                        raise LLMTransientError(f"bi_chan:{reason}")
        except httpx.HTTPError as exc:
            # Do not put str(exc) or the URL in the message: it may contain the key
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
        """Call once, without streaming (used for rewriting the question)."""
        url = self._url(model, "generateContent")
        body = self._body(messages, system, temperature, max_output_tokens)
        try:
            resp = await self._client.post(url, json=body, headers=self._headers())
        except httpx.HTTPError as exc:
            raise LLMTransientError(type(exc).__name__) from None
        if resp.status_code != 200:
            raise classify_http_error(resp.status_code, resp.content, secret=self._secret())
        try:
            data = resp.json()
        except ValueError:
            raise LLMTransientError("json_hong") from None
        if not isinstance(data, dict):
            raise LLMTransientError("json_hong")
        text = extract_text(data)
        if not text:
            reason = _finish_reason(data)
            if reason in _BLOCKED_REASONS:
                raise LLMTransientError(f"bi_chan:{reason}")
            raise LLMTransientError("rong")
        usage = data.get("usageMetadata") or {}
        return LLMResult(
            text=text,
            model=str(data.get("modelVersion", model)),
            prompt_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount"),
        )
