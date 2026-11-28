"""Tests naming a conversation from its first question (D-22)."""
from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from app.ask import pipeline
from app.ask.conversation import MAX_KY_TU_TIEU_DE, LuotTruoc, clean_title
from app.ask.pipeline import run_ask
from app.ask.prompts import REWRITE_SYSTEM, TITLE_SYSTEM
from app.llm.chain import FallbackChain
from app.llm.quota import QuotaCounter
from app.llm.types import LLMResult, Message
from app.config import Settings
from tests.fakes import FakeLLMProvider, InMemoryLedger, Script, overloaded
from tests.test_pipeline import LA, LIGHT, NOW, QUESTION, chunk, collect, make_env, never_disconnected

pytestmark = pytest.mark.anyio


# ---- clean_title (pure function) ----

@pytest.mark.parametrize(
    ("raw", "mong_doi"),
    [
        ("Tuổi kết hôn của nam", "Tuổi kết hôn của nam"),
        ('"Tuổi kết hôn của nam."', "Tuổi kết hôn của nam"),
        ("“Quyền nuôi con khi ly hôn”", "Quyền nuôi con khi ly hôn"),
        ("Tên: Tuổi kết hôn", "Tuổi kết hôn"),
        ("Tiêu đề: **Tuổi kết hôn**", "Tuổi kết hôn"),
        ("Tuổi kết hôn\ncủa nam", "Tuổi kết hôn của nam"),
        ("   ", None),
        ('""', None),
    ],
)
def test_clean_title(raw: str, mong_doi: str | None) -> None:
    assert clean_title(raw) == mong_doi


def test_clean_title_cuts_long_at_word_boundary() -> None:
    dai = " ".join(["quyền"] * 40)
    t = clean_title(dai)
    assert t is not None and len(t) <= MAX_KY_TU_TIEU_DE
    assert t.endswith("…") and not t.endswith(" …")
    assert t.removesuffix("…").split(" ")[-1] == "quyền"  # does not cut in the middle of a word


def test_clean_title_nfc() -> None:
    import unicodedata

    assert clean_title(unicodedata.normalize("NFD", "Tuổi kết hôn")) == "Tuổi kết hôn"


# ---- pipeline ----

def _title_chain(scripts: list[Script]) -> tuple[FallbackChain, FakeLLMProvider]:
    s = Settings(postgres_user="u", postgres_password="p", postgres_db="d")
    ledger = InMemoryLedger()
    provider = FakeLLMProvider({LIGHT: scripts})
    chain = FallbackChain(provider, [LIGHT], QuotaCounter(ledger, s.model_limits(), LA), ledger,
                          buoc="viet_lai", quota_tz=LA, clock=lambda: NOW)
    return chain, provider


async def test_first_turn_sets_title_before_ket_thuc() -> None:
    env = make_env()
    chain, provider = _title_chain([Script(["Tuổi kết hôn của nam."])])
    deps = replace(env.deps, title_chain=chain)
    ten_luc_ket_thuc: str | None = None
    hid: str | None = None
    async for name, data in run_ask(QUESTION, deps, never_disconnected):
        if name == "lan_hoi":
            hid = data["hoi_thoai_id"]
        if name == "ket_thuc":
            ten_luc_ket_thuc = env.store.conversations[hid]
    assert ten_luc_ket_thuc == "Tuổi kết hôn của nam"
    model, system, messages = provider.requests[0]
    assert system == TITLE_SYSTEM
    assert messages == [Message("user", QUESTION)]
    # The rewrite step still uses the same old prompt
    assert env.rewrite_p.requests[0][1] == REWRITE_SYSTEM
    assert env.store.finished[0].trang_thai == "xong"


async def test_followup_turn_does_not_rename() -> None:
    env = make_env(rewrite_scripts={LIGHT: [Script(["câu viết lại"])]})
    chain, provider = _title_chain([])
    hid = "11111111-1111-1111-1111-111111111111"
    env.store.conversations[hid] = "Tên cũ"
    env.store.turns[hid] = [LuotTruoc(1, "Câu 1", None, "xong", "Trả lời 1")]
    deps = replace(env.deps, title_chain=chain)
    await collect(run_ask("Còn nữ thì sao?", deps, never_disconnected, hid))
    assert provider.calls == []
    assert env.store.conversations[hid] == "Tên cũ"


async def test_title_failure_keeps_question_and_turn_ok() -> None:
    env = make_env()
    chain, _ = _title_chain([Script(error_before=overloaded())])
    deps = replace(env.deps, title_chain=chain)
    events = await collect(run_ask(QUESTION, deps, never_disconnected))
    hid = events[0][1]["hoi_thoai_id"]
    assert env.store.conversations[hid] == QUESTION
    assert events[-1][1]["trang_thai"] == "xong"


async def test_title_set_on_refused_turn() -> None:
    env = make_env(chunks=[chunk(score_rerank=-9.0)])
    chain, _ = _title_chain([Script(["Phạt vượt đèn đỏ"])])
    deps = replace(env.deps, title_chain=chain)
    events = await collect(run_ask("Ô tô vượt đèn đỏ bị phạt bao nhiêu?", deps, never_disconnected))
    hid = events[0][1]["hoi_thoai_id"]
    assert events[-1][1]["trang_thai"] == "khong_can_cu"
    assert env.store.conversations[hid] == "Phạt vượt đèn đỏ"


class _SlowProvider:
    name = "fake"

    def __init__(self) -> None:
        self.cancelled = False

    async def generate(self, model: str, messages: list[Message], **_: object) -> LLMResult:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return LLMResult(text="Không bao giờ tới", model=model)

    async def stream(self, *a: object, **k: object):  # pragma: no cover - not used
        raise NotImplementedError
        yield ""


async def test_slow_title_is_cancelled_and_does_not_block(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "TITLE_WAIT_S", 0.05)
    env = make_env()
    s = Settings(postgres_user="u", postgres_password="p", postgres_db="d")
    ledger = InMemoryLedger()
    slow = _SlowProvider()
    chain = FallbackChain(slow, [LIGHT], QuotaCounter(ledger, s.model_limits(), LA), ledger,
                          buoc="viet_lai", quota_tz=LA, clock=lambda: NOW)
    deps = replace(env.deps, title_chain=chain)
    events = await asyncio.wait_for(collect(run_ask(QUESTION, deps, never_disconnected)), timeout=5)
    hid = events[0][1]["hoi_thoai_id"]
    await asyncio.sleep(0)  # let the cancelled task run up to the except
    assert slow.cancelled
    assert env.store.conversations[hid] == QUESTION
    assert events[-1][1]["trang_thai"] == "xong"
