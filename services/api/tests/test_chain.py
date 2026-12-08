"""Unit tests for the `FallbackChain` fallback chain (Task 4). No real Gemini calls, no DB needed.

Run: docker compose run --rm --no-deps api pytest -q tests/test_chain.py
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app.config import Settings
from app.llm.chain import (
    Attempt,
    ChainExhausted,
    FallbackChain,
    MidStreamError,
    RestartEvent,
    TokenEvent,
)
from app.llm.quota import QuotaCounter
from app.llm.types import LLMFatalError, LLMResult, LLMTransientError, Message
from tests.fakes import FakeLLMProvider, InMemoryLedger, Script, overloaded, rate_limited

pytestmark = pytest.mark.anyio

UTC = timezone.utc
LA = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)

HYDROGEN = "gemini-4-hydrogen"
FLASH_36 = "gemini-3.6-flash"
FLASH_38 = "gemini-3.8-flash"
MODELS = [HYDROGEN, FLASH_36, FLASH_38]

def _limits():
    """RPD/RPM limits come from the default config (D-15)."""
    s = Settings(postgres_user="u", postgres_password="p", postgres_db="d")
    return s.model_limits()

def build(scripts, ledger=None, now=NOW, buoc="soan"):
    """Build the chain with a fake provider, an in-memory log and a fixed clock."""
    provider = FakeLLMProvider(scripts)
    ledger = ledger if ledger is not None else InMemoryLedger()
    counter = QuotaCounter(ledger, _limits(), LA)
    chain = FallbackChain(
        provider, MODELS, counter, ledger, buoc=buoc, quota_tz=LA, clock=lambda: now
    )
    return chain, provider, ledger

async def collect(chain):
    """Collect the text from the TokenEvents and the Attempt list from all other events."""
    parts: list[str] = []
    attempts: list[Attempt] = []
    async for ev in chain.stream([Message("user", "q")], system=None, nguon="web"):
        if isinstance(ev, TokenEvent):
            parts.append(ev.text)
        else:
            attempts.append(ev)
    return "".join(parts), attempts

async def test_chain_switches_on_503_without_retrying_same_model():
    chain, p, _ = build(
        {
            HYDROGEN: [Script(error_before=overloaded())],
            FLASH_36: [Script(tokens=["Xin ", "chào"])],
        }
    )
    text, attempts = await collect(chain)
    assert text == "Xin chào"
    assert p.calls == [(HYDROGEN, "stream"), (FLASH_36, "stream")]
    assert [a.ket_qua for a in attempts] == ["loi_503", "thanh_cong"]

async def test_chain_429_minute_does_not_mark_day():
    chain, _, ledger = build(
        {
            HYDROGEN: [Script(error_before=rate_limited("phut"))],
            FLASH_36: [Script(tokens=["ok"])],
        }
    )
    _, attempts = await collect(chain)
    assert attempts[0].ket_qua == "loi_429_phut"
    # Running out of the per-minute quota must not mark the day as used up: hydrogen is still not skipped for a daily reason
    counter = QuotaCounter(ledger, _limits(), LA)
    assert counter.status(HYDROGEN, NOW).day_flag is False
    assert counter.status(HYDROGEN, NOW).skip_reason is None

async def test_chain_429_day_marks_model_exhausted_until_reset():
    ledger = InMemoryLedger()
    chain, p, _ = build(
        {
            HYDROGEN: [Script(error_before=rate_limited("ngay"))],
            FLASH_36: [Script(tokens=["A"]), Script(tokens=["B"])],
        },
        ledger=ledger,
    )
    # Call 1: hydrogen returns a daily 429, switch to 3.6
    _, attempts = await collect(chain)
    assert attempts[0].ket_qua == "loi_429_ngay"

    # Call 2 at the same time: hydrogen is skipped, not called, and no extra row is written
    rows_before = len(ledger.rows)
    chain2, p2, _ = build(
        {FLASH_36: [Script(tokens=["B"])]}, ledger=ledger, now=NOW
    )
    _, attempts2 = await collect(chain2)
    assert attempts2[0].model == HYDROGEN
    assert attempts2[0].ket_qua == "bo_qua_het_ngay"
    assert (HYDROGEN, "stream") not in p2.calls
    assert len(ledger.rows) == rows_before + 1  # only 1 row, for 3.6

    # Call 3 on a new LA day (08:00:01 UTC = 00:00:01 PST): hydrogen is called again
    new_day = datetime(2026, 11, 29, 8, 0, 1, tzinfo=UTC)
    chain3, p3, _ = build({HYDROGEN: [Script(tokens=["C"])]}, ledger=ledger, now=new_day)
    _, attempts3 = await collect(chain3)
    assert (HYDROGEN, "stream") in p3.calls
    assert attempts3[-1].ket_qua == "thanh_cong"

async def test_chain_skips_model_when_counter_exhausted():
    ledger = InMemoryLedger()
    for _ in range(20):
        ledger.add(HYDROGEN, "thanh_cong", NOW.replace(hour=9))
    chain, p, _ = build({FLASH_36: [Script(tokens=["ok"])]}, ledger=ledger)
    _, attempts = await collect(chain)
    assert attempts[0].ket_qua == "bo_qua_het_ngay"
    assert (HYDROGEN, "stream") not in p.calls

async def test_chain_skips_model_at_rpm():
    # 5 calls in the last 59 seconds: the RPM limit is reached, so skip
    ledger = InMemoryLedger()
    from datetime import timedelta  # noqa: PLC0415

    for _ in range(5):
        ledger.add(HYDROGEN, "thanh_cong", NOW - timedelta(seconds=59))
    chain, p, _ = build({FLASH_36: [Script(tokens=["ok"])]}, ledger=ledger)
    _, attempts = await collect(chain)
    assert attempts[0].ket_qua == "bo_qua_du_rpm"
    assert (HYDROGEN, "stream") not in p.calls

    # 5 calls 61 seconds apart: they are outside the window, so hydrogen is called
    ledger2 = InMemoryLedger()
    for _ in range(5):
        ledger2.add(HYDROGEN, "thanh_cong", NOW - timedelta(seconds=61))
    chain2, p2, _ = build({HYDROGEN: [Script(tokens=["ok"])]}, ledger=ledger2)
    _, attempts2 = await collect(chain2)
    assert (HYDROGEN, "stream") in p2.calls
    assert attempts2[-1].ket_qua == "thanh_cong"

async def test_chain_no_fallback_after_first_token():
    chain, p, ledger = build(
        {
            HYDROGEN: [Script(tokens=["A", "B"], error_after=1)],
            FLASH_36: [Script(tokens=["X"])],
        }
    )
    got: list[str] = []
    with pytest.raises(MidStreamError):
        async for ev in chain.stream([Message("user", "q")], system=None, nguon="web"):
            if isinstance(ev, TokenEvent):
                got.append(ev.text)
    assert got == ["A"]
    assert (FLASH_36, "stream") not in p.calls
    assert ledger.rows[-1]["ket_qua"] == "loi_giua_chung"

async def test_chain_restart_mid_stream_switches_model():
    chain, p, ledger = build(
        {
            HYDROGEN: [Script(tokens=["A", "B"], error_after=1)],
            FLASH_36: [Script(tokens=["X", "Y"])],
        }
    )
    evs = [
        ev
        async for ev in chain.stream(
            [Message("user", "q")], system=None, nguon="web", restart_mid_stream=True
        )
    ]
    kinds = [
        (type(ev).__name__, getattr(ev, "text", None) or getattr(ev, "ket_qua", None) or getattr(ev, "model", None))
        for ev in evs
    ]
    assert kinds == [
        ("TokenEvent", "A"),
        ("Attempt", "loi_giua_chung"),
        ("RestartEvent", FLASH_36),
        ("TokenEvent", "X"),
        ("TokenEvent", "Y"),
        ("Attempt", "thanh_cong"),
    ]
    restart = evs[2]
    assert isinstance(restart, RestartEvent) and restart.tu_model == HYDROGEN
    assert [r["ket_qua"] for r in ledger.rows] == ["loi_giua_chung", "thanh_cong"]


async def test_chain_restart_mid_stream_no_model_left_keeps_partial():
    # After hydrogen cuts off, the remaining models are all overloaded before the first word: no RestartEvent
    chain, _, _ = build(
        {
            HYDROGEN: [Script(tokens=["A", "B"], error_after=1)],
            FLASH_36: [Script(error_before=overloaded())],
            FLASH_38: [Script(error_before=overloaded())],
        }
    )
    evs: list = []
    with pytest.raises(MidStreamError) as ei:
        async for ev in chain.stream(
            [Message("user", "q")], system=None, nguon="web", restart_mid_stream=True
        ):
            evs.append(ev)
    assert not any(isinstance(ev, RestartEvent) for ev in evs)
    assert ei.value.model == HYDROGEN and ei.value.da_phat is True
    assert [a.ket_qua for a in ei.value.attempts] == ["loi_giua_chung", "loi_503", "loi_503"]


async def test_chain_empty_output_falls_back():
    # Model returns empty before the first token: the chain switches model
    chain, p, _ = build(
        {
            HYDROGEN: [Script(tokens=[])],
            FLASH_36: [Script(tokens=["ok"])],
        }
    )
    text, attempts = await collect(chain)
    assert text == "ok"
    assert [a.ket_qua for a in attempts] == ["loi_khac", "thanh_cong"]

async def test_chain_all_day_exhausted_flag():
    chain, _, _ = build(
        {m: [Script(error_before=rate_limited("ngay"))] for m in MODELS}
    )
    with pytest.raises(ChainExhausted) as info:
        await collect(chain)
    assert info.value.all_day_exhausted is True

async def test_chain_all_503_not_day_exhausted():
    chain, _, _ = build({m: [Script(error_before=overloaded())] for m in MODELS})
    with pytest.raises(ChainExhausted) as info:
        await collect(chain)
    assert info.value.all_day_exhausted is False
    assert info.value.minute_limited is False

async def test_chain_fatal_error_stops():
    chain, p, _ = build(
        {
            HYDROGEN: [Script(error_before=LLMFatalError("http_401", status=401))],
            FLASH_36: [Script(tokens=["ok"])],
        }
    )
    with pytest.raises(LLMFatalError):
        await collect(chain)
    assert (FLASH_36, "stream") not in p.calls

async def test_chain_cancel_marks_bi_huy():
    chain, _, ledger = build({HYDROGEN: [Script(tokens=["A", "B"])]})
    gen = chain.stream([Message("user", "q")], system=None, nguon="web")
    first = await gen.__anext__()
    assert isinstance(first, TokenEvent)
    await gen.aclose()
    assert ledger.rows[-1]["ket_qua"] == "bi_huy"

async def test_chain_ledger_counts_every_real_call():
    chain, _, ledger = build(
        {
            HYDROGEN: [Script(error_before=overloaded())],
            FLASH_36: [Script(tokens=["ok"])],
        }
    )
    await collect(chain)
    # Both calls that sent a request (503 and success) are recorded; there is no row for the skipped step
    assert len(ledger.rows) == 2
    assert [r["ket_qua"] for r in ledger.rows] == ["loi_503", "thanh_cong"]

async def test_chain_generate_same_rules():
    chain, p, _ = build(
        {
            HYDROGEN: [Script(error_before=overloaded())],
            FLASH_36: [Script(tokens=["ok"])],
        },
        buoc="viet_lai",
    )
    result, attempts = await chain.generate(
        [Message("user", "q")], system=None, nguon="web"
    )
    assert isinstance(result, LLMResult)
    assert result.text == "ok"
    assert [a.ket_qua for a in attempts] == ["loi_503", "thanh_cong"]
    assert p.calls == [(HYDROGEN, "generate"), (FLASH_36, "generate")]

async def test_chain_generate_transient_error_then_exhausted():
    chain, _, _ = build(
        {m: [Script(error_before=LLMTransientError("http_500", status=500))] for m in MODELS}
    )
    with pytest.raises(ChainExhausted) as info:
        await chain.generate([Message("user", "q")], system=None, nguon="web")
    assert all(a.ket_qua == "loi_khac" for a in info.value.attempts)


async def test_chain_routes_model_to_its_override_provider():
    """D-23: a model in `providers` goes to that provider; the others use the default provider."""
    groq = "openai/gpt-oss-120b"
    default = FakeLLMProvider({HYDROGEN: [Script(error_before=overloaded())]})
    other = FakeLLMProvider({groq: [Script(["Xin ", "chào"])]})
    other.name = "groq"
    ledger = InMemoryLedger()
    providers_seen: list[str] = []
    orig = ledger.begin_call
    ledger.begin_call = lambda **kw: providers_seen.append(kw["provider"]) or orig(**kw)  # type: ignore[method-assign]
    chain = FallbackChain(
        default, [HYDROGEN, groq], QuotaCounter(ledger, _limits(), LA), ledger,
        buoc="soan", quota_tz=LA, clock=lambda: NOW, providers={groq: other},
    )
    text, _ = await collect(chain)
    assert text == "Xin chào"
    assert [m for m, _ in default.calls] == [HYDROGEN]
    assert [m for m, _ in other.calls] == [groq]
    assert providers_seen == ["fake", "groq"]
