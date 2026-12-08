"""Unit tests for the fake provider that runs inside the app, `DemoFakeProvider` (Task 4). No real Gemini calls.

Run: docker compose run --rm --no-deps api pytest -q tests/test_demo_fake.py
"""
from __future__ import annotations

import pytest

from app.agent.parse import parse_issues
from app.agent.prompts import FACTS_SYSTEM, ISSUES_SYSTEM
from app.llm.fake import DemoFakeProvider
from app.llm.types import Message

pytestmark = pytest.mark.anyio

async def _join(provider: DemoFakeProvider, messages: list[Message]) -> tuple[str, list[str]]:
    chunks = [t async for t in provider.stream("gemini-4-hydrogen", messages)]
    return "".join(chunks), chunks

async def test_demo_fake_cites_first_context_code():
    # The context has [N3] before [N1]: it must take the first code that appears, which is N3
    messages = [Message("user", "Tuổi kết hôn?\n\n[N3] Điều không khoản\n[N1] Nam từ đủ 20 tuổi")]
    text, _ = await _join(DemoFakeProvider(), messages)
    assert text == "Theo quy định [N3], đây là câu trả lời thử nghiệm."

async def test_demo_fake_bia_contains_invalid_code():
    messages = [Message("user", "TRICH_DAN_BIA [N1] Nam đủ 20 tuổi")]
    text, chunks = await _join(DemoFakeProvider(), messages)
    assert "[N99]" in text
    assert "Điều 999" in text
    # A token is cut between "[N" and "99]" to test the citation filter (section 6b)
    assert "[N" in chunks
    assert "99]" in chunks

async def test_demo_fake_rewrite_returns_question():
    provider = DemoFakeProvider()
    result = await provider.generate(
        "gemini-3.5-flash-lite",
        [Message("user", "Tuổi kết hôn của nam là bao nhiêu?")],
    )
    assert result.text == "Tuổi kết hôn của nam là bao nhiêu?"
    assert result.model == "gemini-3.5-flash-lite"

async def test_demo_fake_gian_doan_alternates_fail_then_ok():
    # Call 1 with the same context: emits a partial word, then cuts off; call 2: answers normally
    from app.llm.types import LLMTransientError

    provider = DemoFakeProvider()
    messages = [Message("user", "GIAN_DOAN [N1] Nam đủ 20 tuổi")]
    got: list[str] = []
    with pytest.raises(LLMTransientError):
        async for t in provider.stream("gemini-4-hydrogen", messages):
            got.append(t)
    assert "".join(got) == "Phần trả lời dở dang "
    text, _ = await _join(provider, messages)
    assert text == "Theo quy định [N1], đây là câu trả lời thử nghiệm."

async def test_fake_facts_and_issues():
    provider = DemoFakeProvider()
    facts = await provider.generate("m", [Message("user", "Câu hỏi")], system=FACTS_SYSTEM)
    assert facts.text == "KHONG_CO"
    issues = await provider.generate("m", [Message("user", "Dòng một\nDòng hai")], system=ISSUES_SYSTEM)
    assert parse_issues(issues.text).van_de == ["Dòng một"]
