"""Unit tests for the LLM factory (Task 4): fake mode uses an in-memory ledger and does not touch the DB.

Run: docker compose run --rm --no-deps api pytest -q tests/test_factory.py
"""
from __future__ import annotations

import pytest

from app.config import Settings
from app.llm import factory
from app.llm.fake import DemoFakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.ledger_memory import InMemoryLedger
from app.llm.types import Message


def _settings(provider: str) -> Settings:
    return Settings(
        postgres_user="u",
        postgres_password="p",
        postgres_db="d",
        llm_provider=provider,  # type: ignore[arg-type]
    )


def test_fake_mode_uses_memory_ledger(monkeypatch: pytest.MonkeyPatch):
    # Fake mode must not open a Postgres connection, because the real log would count toward the quota
    def boom(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("chế độ fake không được kết nối Postgres")

    monkeypatch.setattr(factory.db, "connect", boom)
    s = _settings("fake")
    ledger = factory.make_ledger(s)
    assert isinstance(ledger, InMemoryLedger)
    assert factory.make_ledger(s) is ledger  # shared within one process
    assert isinstance(factory.make_provider(s), DemoFakeProvider)


def test_gemini_mode_builds_gemini_provider():
    provider = factory.make_provider(_settings("gemini"))
    assert isinstance(provider, GeminiProvider)
    assert provider.name == "gemini"


def test_fake_provider_stream_is_usable_from_factory():
    # The provider from the factory must be able to emit text (quick check of the wiring)
    import anyio  # noqa: PLC0415

    async def run() -> str:
        provider = factory.make_provider(_settings("fake"))
        return "".join(
            [t async for t in provider.stream("m", [Message("user", "[N1] Nam đủ 20 tuổi")])]
        )

    assert "[N1]" in anyio.run(run)
