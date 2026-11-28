"""Common data types and errors of the LLM layer (architecture.md §5).

Business logic depends only on `LLMProvider` and the errors defined here, not on Gemini.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

Role = Literal["user", "model"]


@dataclass(frozen=True)
class Message:
    """One turn of the conversation sent to the model."""

    role: Role
    text: str


@dataclass(frozen=True)
class LLMResult:
    """Result of a non-streaming call."""

    text: str
    model: str
    prompt_tokens: int | None = None
    output_tokens: int | None = None


class LLMError(Exception):
    """Base error of the LLM layer. The message never contains a key or a URL with a key."""

    def __init__(
        self,
        detail: str,
        *,
        status: int | None = None,
        body_excerpt: str | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.body_excerpt = body_excerpt


class LLMOverloaded(LLMError):
    """HTTP 503: model overloaded. The fallback chain switches model immediately, without retrying."""


class LLMRateLimited(LLMError):
    """HTTP 429. `kind` says whether the per-minute quota, the per-day quota, or neither (unclear) is used up."""

    def __init__(
        self,
        detail: str,
        *,
        kind: Literal["phut", "ngay", "khong_ro"],
        quota_id: str | None = None,
        status: int | None = 429,
        body_excerpt: str | None = None,
    ) -> None:
        super().__init__(detail, status=status, body_excerpt=body_excerpt)
        self.kind = kind
        self.quota_id = quota_id


class LLMTransientError(LLMError):
    """Transient error: timeout, network error, 5xx other than 503, 404, broken body, blocked, empty."""


class LLMFatalError(LLMError):
    """Configuration or wrong-key error (400, 401, 403). Stops the whole fallback chain."""


class LLMProvider(Protocol):
    """LLM provider interface. Every adapter (Gemini, the fake one) must satisfy it."""

    name: str

    async def generate(
        self,
        model: str,
        messages: list[Message],
        *,
        system: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> LLMResult: ...

    def stream(
        self,
        model: str,
        messages: list[Message],
        *,
        system: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> AsyncIterator[str]: ...
