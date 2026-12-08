"""Unit tests for the /ask pipeline (Task 7). No real Gemini calls; no embedder or DB needed.

Run: docker compose run --rm --no-deps api pytest -q tests/test_normalize.py tests/test_pipeline.py
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import replace
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.ask.pipeline import AskDeps, run_ask
from app.ask.codes import build_code_table, build_context
from app.ask.conversation import LuotTruoc
from app.agent.prompts import ANALYSIS_SYSTEM
from app.ask.prompts import (
    ANSWER_SYSTEM,
    LUU_Y_LUAT_SU,
    REWRITE_FOLLOWUP_SYSTEM,
    REWRITE_SYSTEM,
    answer_messages,
    rewrite_messages,
)
from app.config import Settings
from app.llm.chain import FallbackChain
from app.llm.quota import QuotaCounter
from app.retrieval.embedder_client import EmbedderError
from app.retrieval.types import Chunk
from app.web.routes import get_ask_deps, router
from tests.fakes import (
    D8,
    FakeLLMProvider,
    FakeRetriever,
    InMemoryLedger,
    MemoryHistoryStore,
    Script,
    overloaded,
)

UTC = timezone.utc
LA = ZoneInfo("America/Los_Angeles")
VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)

LIGHT = "gemini-3.5-flash-lite"
HYDROGEN = "gemini-4-hydrogen"
FLASH_36 = "gemini-3.6-flash"
FLASH_38 = "gemini-3.8-flash"
ANSWER_MODELS = [HYDROGEN, FLASH_36, FLASH_38]
QUESTION = "Nam bao nhiêu tuổi thì được kết hôn?"


def chunk(score_rerank: float | None = 2.0, dieu_id: str = "id-d8") -> Chunk:
    return Chunk(
        chunk_id="c1", dieu_khoan_id=dieu_id, van_ban_id=1, so_hieu="52/2014/QH13", dieu_so="8",
        khoan_so=None, trich_dan="Điều 8", tinh_trang="con_hieu_luc", noi_dung="x", rerank_text="x",
        score=score_rerank or 0.0, score_retrieval=0.5, score_rerank=score_rerank,
    )


class Env:
    """Bundles the fake components of one run so the tests can read them back."""

    def __init__(self, deps: AskDeps, store: MemoryHistoryStore, retriever: FakeRetriever,
                 rewrite_p: FakeLLMProvider, answer_p: FakeLLMProvider, ledger: InMemoryLedger) -> None:
        self.deps, self.store, self.retriever = deps, store, retriever
        self.rewrite_p, self.answer_p, self.ledger = rewrite_p, answer_p, ledger


def make_env(
    answer_tokens: list[str] | None = None,
    *,
    answer_scripts: dict[str, list[Script]] | None = None,
    rewrite_scripts: dict[str, list[Script]] | None = None,
    chunks: list[Chunk] | None = None,
    retriever: FakeRetriever | None = None,
    article=D8,
    threshold: float = -5.0,
    ledger: InMemoryLedger | None = None,
    analysis: bool = False,
    issues_json: str | None = None,
) -> Env:
    s = Settings(postgres_user="u", postgres_password="p", postgres_db="d")
    ledger = ledger if ledger is not None else InMemoryLedger()
    counter = QuotaCounter(ledger, s.model_limits(), LA)
    rewrite_p = FakeLLMProvider(
        rewrite_scripts if rewrite_scripts is not None else {LIGHT: [Script(["nam bao nhiêu tuổi kết hôn"])]}
    )
    if answer_scripts is None:
        answer_scripts = {HYDROGEN: [Script(answer_tokens or ["Nam đủ 20 tuổi ", "[N1", "a]."])]}
    if analysis:
        # facts reply goes on the light fake after the rewrite script; the issues reply precedes the drafting script
        rewrite_p._scripts.setdefault(LIGHT, []).append(Script(["KHONG_CO"]))
        issues = issues_json or json.dumps(
            {"van_de": ["Điều kiện kết hôn"], "thieu_du_kien": [], "truy_van_bo_sung": None}, ensure_ascii=False
        )
        answer_scripts = {**answer_scripts, HYDROGEN: [Script([issues]), *answer_scripts.get(HYDROGEN, [])]}
    answer_p = FakeLLMProvider(answer_scripts)
    rewrite_chain = FallbackChain(rewrite_p, [LIGHT], counter, ledger, buoc="viet_lai", quota_tz=LA,
                                  clock=lambda: NOW)
    answer_chain = FallbackChain(answer_p, ANSWER_MODELS, counter, ledger, buoc="soan", quota_tz=LA,
                                 clock=lambda: NOW)
    store = MemoryHistoryStore()
    retr = retriever or FakeRetriever(chunks if chunks is not None else [chunk()])
    deps = AskDeps(
        retriever=retr,
        load_articles=lambda ids: [article] if ids else [],
        rewrite_chain=rewrite_chain,
        answer_chain=answer_chain,
        store=store,
        threshold=threshold,
        top_k=5,
        linh_vuc=("hon_nhan_gia_dinh",),
        quota_tz=LA,
        display_tz=VN,
        clock=lambda: NOW,
        poll_interval_s=0.01,
    )
    if analysis:
        deps.facts_chain = FallbackChain(rewrite_p, [LIGHT], counter, ledger, buoc="phan_tich", quota_tz=LA,
                                         clock=lambda: NOW)
        deps.issues_chain = FallbackChain(answer_p, [HYDROGEN, LIGHT], counter, ledger, buoc="phan_tich",
                                          quota_tz=LA, clock=lambda: NOW, providers={LIGHT: rewrite_p})
    return Env(deps, store, retr, rewrite_p, answer_p, ledger)


async def never_disconnected() -> bool:
    return False


async def collect(agen) -> list[tuple[str, dict]]:
    return [ev async for ev in agen]


def names(events: list[tuple[str, dict]]) -> list[str]:
    return [n for n, _ in events]


def chu_text(events: list[tuple[str, dict]]) -> str:
    return "".join(d["text"] for n, d in events if n == "chu")


pytestmark = pytest.mark.anyio


async def test_happy_path_event_order() -> None:
    env = make_env()
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    ns = names(events)
    assert ns[0:2] == ["lan_hoi", "buoc"]
    assert ns.index("dieu") < ns.index("chu")
    assert ns[-1] == "ket_thuc"
    assert events[-1][1]["trang_thai"] == "xong"
    rec = env.store.finished[0]
    assert "[điểm a khoản 1 Điều 8, Luật Hôn nhân và gia đình 2014]" in rec.tra_loi
    assert "không thay thế tư vấn luật sư" in rec.tra_loi
    assert "[N1a]" in rec.tra_loi_goc
    assert rec.trang_thai == "xong"
    assert rec.model_soan == HYDROGEN
    assert any(n == "trich_dan" for n in ns)


async def test_first_event_is_immediate() -> None:
    env = make_env(retriever=FakeRetriever([chunk()], delay_s=0.5))
    agen = run_ask(QUESTION, env.deps, never_disconnected)
    t0 = time.perf_counter()
    e1 = await agen.__anext__()
    e2 = await agen.__anext__()
    assert time.perf_counter() - t0 < 0.2
    assert (e1[0], e2[0]) == ("lan_hoi", "buoc")
    assert env.retriever.calls == []
    assert env.rewrite_p.calls == [] and env.answer_p.calls == []
    await agen.aclose()


async def test_placeholder_created_before_work() -> None:
    env = make_env()
    seen: list[int] = []
    inner = env.retriever.search

    def probe(query, filters, k):
        seen.append(len(env.store.created))
        return inner(query, filters, k)

    env.retriever.search = probe  # type: ignore[method-assign]
    await collect(run_ask(QUESTION, env.deps, never_disconnected))
    assert env.store.order[0] == "create"
    assert seen == [1]
    assert env.store.order == ["create", "finish"]


async def test_invalid_citation_never_in_chu_events() -> None:
    env = make_env(["Kết hôn [", "N", "9] và Điều ", "99 nhé"])
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    for n, d in events:
        if n == "chu":
            t = d["text"]
            assert "N9" not in t and "[N" not in t and "99" not in t
    assert names(events).count("canh_bao") >= 2
    kt = events[-1][1]
    assert kt["canh_bao_trich_dan"] is True
    assert kt["chi_tiet"]["kiem_tra_trich_dan"]["bi_loai"] == ["N9", "Điều 99"]
    assert env.store.finished[0].trang_thai == "xong"
    assert env.store.finished[0].canh_bao_trich_dan is True


async def test_no_raw_code_in_browser_events() -> None:
    env = make_env(["Kết hôn [", "N", "9] và Điều ", "99 nhé. Nam đủ 20 tuổi [N1", "a]."])
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    cleaned = []
    for n, d in events:
        d = json.loads(json.dumps(d))
        if n == "ket_thuc":
            d["chi_tiet"]["kiem_tra_trich_dan"].pop("bi_loai")
        cleaned.append((n, d))
    blob = json.dumps(cleaned, ensure_ascii=False)
    assert not re.search(r"(?<!\w)N\d+[a-zđ]?(?!\w)", blob)
    assert '"code"' not in blob
    assert "tra_loi_goc" not in blob


async def test_below_threshold_refuses_without_answer_llm() -> None:
    env = make_env(chunks=[chunk(score_rerank=-9.0)])
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    rec = env.store.finished[0]
    assert rec.trang_thai == "khong_can_cu"
    assert env.answer_p.calls == []
    assert rec.chi_tiet["diem_cao_nhat"] == -9.0
    assert rec.chi_tiet["nguong"] == -5.0
    assert chu_text(events).startswith("Không tìm thấy quy định")
    assert events[-1][1]["trang_thai"] == "khong_can_cu"


async def test_empty_retrieval_refuses() -> None:
    env = make_env(chunks=[])
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    assert env.store.finished[0].trang_thai == "khong_can_cu"
    assert env.answer_p.calls == []
    assert events[-1][1]["chi_tiet"]["diem_cao_nhat"] is None


async def test_all_answer_models_exhausted() -> None:
    ledger = InMemoryLedger()
    for m in ANSWER_MODELS:
        for _ in range(20):
            ledger.add(m, "thanh_cong", NOW)
    env = make_env(answer_scripts={}, ledger=ledger)
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    ns = names(events)
    assert "dieu" in ns
    loi = [d for n, d in events if n == "loi"][0]
    assert loi["loai"] == "het_luot_ngay"
    assert loi["dat_lai_luc"] == "15:00 ngày 29/11/2026"
    assert env.store.finished[0].trang_thai == "het_luot"
    assert env.answer_p.calls == []
    assert events[-1][1]["trang_thai"] == "het_luot"


async def test_fallback_recorded_in_chi_tiet() -> None:
    env = make_env(
        answer_scripts={
            HYDROGEN: [Script(error_before=overloaded())],
            FLASH_36: [Script(["Nam đủ 20 tuổi [N1]."])],
        }
    )
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    ct = env.store.finished[0].chi_tiet
    soan = [(a["model"], a["ket_qua"]) for a in ct["lan_thu_model"] if a["buoc"] == "soan"]
    assert soan == [(HYDROGEN, "loi_503"), (FLASH_36, "thanh_cong")]
    assert ct["model_soan"] == FLASH_36
    assert [d["model"] for n, d in events if n == "thu_model" and d["buoc"] == "soan"] == [HYDROGEN, FLASH_36]


async def test_stop_before_answer_no_llm_call() -> None:
    env = make_env()
    agen = run_ask(QUESTION, env.deps, never_disconnected)
    async for n, _ in agen:
        if n == "dieu":
            break
    await agen.aclose()
    assert env.store.finished[0].trang_thai == "da_dung"
    assert env.answer_p.calls == []


async def test_stop_mid_stream_saves_partial() -> None:
    env = make_env(["Nam đủ 20 tuổi ", "kết hôn ", "được."])
    agen = run_ask(QUESTION, env.deps, never_disconnected)
    emitted = ""
    async for n, d in agen:
        if n == "chu":
            emitted += d["text"]
            break
    await agen.aclose()
    rec = env.store.finished[0]
    assert rec.trang_thai == "da_dung"
    assert emitted and rec.tra_loi.startswith(emitted.rstrip())
    assert LUU_Y_LUAT_SU in rec.tra_loi
    assert env.ledger.rows[-1]["ket_qua"] == "bi_huy"


async def test_is_disconnected_checked_before_answer() -> None:
    env = make_env()

    async def disconnected() -> bool:
        return bool(env.retriever.calls)

    events = await collect(run_ask(QUESTION, env.deps, disconnected))
    assert env.store.finished[0].trang_thai == "da_dung"
    assert env.answer_p.calls == []
    assert "ket_thuc" not in names(events)


async def test_disconnect_during_retrieval() -> None:
    env = make_env(retriever=FakeRetriever([chunk()], delay_s=0.3))

    async def disconnected() -> bool:
        return bool(env.retriever.calls)

    agen = run_ask(QUESTION, env.deps, disconnected)
    t_start = None
    async for n, d in agen:
        if n == "buoc" and d["buoc"] == "tim_dieu" and d["trang_thai"] == "bat_dau":
            t_start = time.perf_counter()
    assert t_start is not None
    assert time.perf_counter() - t_start < 0.2
    assert env.store.finished[0].trang_thai == "da_dung"
    assert env.answer_p.calls == []


async def test_rewrite_failure_falls_back_to_original_question() -> None:
    env = make_env(rewrite_scripts={LIGHT: [Script(error_before=overloaded())]})
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    assert env.retriever.calls == [QUESTION]
    rec = env.store.finished[0]
    assert rec.chi_tiet["viet_lai_loi"] is not None
    assert rec.trang_thai == "xong"
    assert events[-1][1]["trang_thai"] == "xong"


async def test_rewrite_used_as_search_query() -> None:
    env = make_env()
    await collect(run_ask(QUESTION, env.deps, never_disconnected))
    assert env.retriever.calls == ["nam bao nhiêu tuổi kết hôn"]
    assert env.store.finished[0].chi_tiet["cau_hoi_viet_lai"] == "nam bao nhiêu tuổi kết hôn"


async def test_mid_stream_error_saves_partial_as_loi() -> None:
    # Cut off midway and all later models overloaded: no one can rewrite it, keep the unfinished part
    env = make_env(
        answer_scripts={
            HYDROGEN: [Script(["Nam đủ 20 tuổi ", "[N1a]"], error_after=1)],
            FLASH_36: [Script(error_before=overloaded())],
            FLASH_38: [Script(error_before=overloaded())],
        }
    )
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    rec = env.store.finished[0]
    assert rec.trang_thai == "loi" and rec.loai_loi == "loi_giua_chung"
    assert "Nam đủ 20 tuổi" in rec.tra_loi
    assert [d["loai"] for n, d in events if n == "loi"] == ["loi_giua_chung"]
    assert not any(n == "lam_lai" for n, _ in events)
    # A mid-stream cut-off is reported only once
    giua_chung = [d for n, d in events if n == "thu_model" and d["ket_qua"] == "loi_giua_chung"]
    assert len(giua_chung) == 1
    assert events[-1][1]["trang_thai"] == "loi"


async def test_mid_stream_error_restarts_with_next_model() -> None:
    # hydrogen cuts off after "Câu dở dang ", 3.6-flash rewrites from the start: only the rewritten version is saved and shown
    env = make_env(
        answer_scripts={
            HYDROGEN: [Script(["Câu dở dang ", "[N1]", " tiếp"], error_after=1)],
            FLASH_36: [Script(["Nam đủ 20 tuổi ", "[N1", "a]."])],
        }
    )
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    names = [n for n, _ in events]
    assert ("lam_lai", {"tu_model": HYDROGEN, "model": FLASH_36}) in events
    # The lam_lai event comes after the unfinished text and before the new model's text
    i = names.index("lam_lai")
    truoc = "".join(d["text"] for n, d in events[:i] if n == "chu")
    sau = "".join(d["text"] for n, d in events[i:] if n == "chu")
    assert "dở dang" in truoc and "dở dang" not in sau
    assert "Nam đủ 20 tuổi" in sau
    rec = env.store.finished[0]
    assert rec.trang_thai == "xong" and rec.loai_loi is None
    assert "dở dang" not in rec.tra_loi and "Nam đủ 20 tuổi" in rec.tra_loi
    assert "dở dang" not in rec.tra_loi_goc
    assert rec.model_soan == FLASH_36
    ket_qua = [a["ket_qua"] for a in rec.chi_tiet["lan_thu_model"] if a["buoc"] == "soan"]
    assert ket_qua == ["loi_giua_chung", "thanh_cong"]
    assert rec.chi_tiet["kiem_tra_trich_dan"] == {"hop_le": 1, "tong": 1, "bi_loai": []}


async def test_embedder_error() -> None:
    env = make_env(retriever=FakeRetriever([], error=EmbedderError("down")))
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    rec = env.store.finished[0]
    assert rec.trang_thai == "loi" and rec.loai_loi == "embedder"
    assert [d["loai"] for n, d in events if n == "loi"] == ["embedder"]
    assert env.answer_p.calls == []


@pytest.mark.parametrize("case", ["xong", "khong_can_cu", "het_luot"])
async def test_disclaimer_always_present(case: str) -> None:
    if case == "xong":
        env = make_env()
    elif case == "khong_can_cu":
        env = make_env(chunks=[chunk(-9.0)])
    else:
        ledger = InMemoryLedger()
        for m in ANSWER_MODELS:
            for _ in range(20):
                ledger.add(m, "thanh_cong", NOW)
        env = make_env(answer_scripts={}, ledger=ledger)
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    kt = events[-1][1]
    assert kt["trang_thai"] == case
    assert kt["luu_y"] == LUU_Y_LUAT_SU
    assert "không thay thế tư vấn luật sư" in env.store.finished[0].tra_loi


async def test_amended_article_noted() -> None:
    env = make_env(["Nam đủ 20 tuổi [N1]."], article=replace(D8, tinh_trang="da_sua_doi"))
    await collect(run_ask(QUESTION, env.deps, never_disconnected))
    assert "đã được sửa đổi" in env.store.finished[0].tra_loi


async def test_cancel_after_ket_thuc_keeps_xong() -> None:
    env = make_env()
    agen = run_ask(QUESTION, env.deps, never_disconnected)
    async for n, _ in agen:
        if n == "ket_thuc":
            break
    await agen.aclose()
    assert env.store.finished[0].trang_thai == "xong"


def _client(env: Env) -> TestClient:
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_ask_deps] = lambda: env.deps
    return TestClient(app)


def test_route_rejects_blank_question() -> None:
    client = _client(make_env())
    r = client.post("/ask", json={"cau_hoi": " ?? "})
    assert r.status_code == 422


def test_route_streams_sse() -> None:
    env = make_env()
    client = _client(env)
    with client.stream("POST", "/ask", json={"cau_hoi": "tuổi kết hôn"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        assert r.headers["x-accel-buffering"] == "no"
        lines = list(r.iter_lines())
    assert lines[0] == "event: lan_hoi"
    assert "event: ket_thuc" in lines
    assert env.store.finished[0].trang_thai == "xong"


# ---------- Conversation context (Task 4) ----------


FOLLOWUP = "Còn nữ thì sao?"
FULL_Q = "Nữ bao nhiêu tuổi thì được kết hôn?"


def _prev_turn() -> LuotTruoc:
    return LuotTruoc(
        1, QUESTION, "Tuổi kết hôn của nam", "xong",
        "Nam từ đủ 20 tuổi [điểm a khoản 1 Điều 8].\n\n" + LUU_Y_LUAT_SU,
    )


def _seed(env: Env) -> str:
    hid = "hoi-thoai-1"
    env.store.conversations[hid] = QUESTION
    env.store.turns[hid] = [_prev_turn()]
    return hid


def _context() -> str:
    return build_context(build_code_table([D8]))


async def test_first_turn_prompts_unchanged() -> None:
    env = make_env()
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    first = dict(events[:1])["lan_hoi"]
    assert isinstance(first["hoi_thoai_id"], str) and first["thu_tu"] == 1
    _, rsys, rmsgs = env.rewrite_p.requests[0]
    assert rsys == REWRITE_SYSTEM and rmsgs == rewrite_messages(QUESTION)
    _, asys, amsgs = env.answer_p.requests[0]
    assert asys == ANSWER_SYSTEM and amsgs == answer_messages(QUESTION, _context())


async def test_followup_uses_history_and_full_question() -> None:
    env = make_env(rewrite_scripts={LIGHT: [Script([FULL_Q])]})
    hid = _seed(env)
    events = await collect(run_ask(FOLLOWUP, env.deps, never_disconnected, hoi_thoai_id=hid))
    lh = events[0][1]
    assert lh["hoi_thoai_id"] == hid and lh["thu_tu"] == 2
    _, rsys, rmsgs = env.rewrite_p.requests[0]
    assert rsys == REWRITE_FOLLOWUP_SYSTEM
    assert "Hỏi: Nam bao nhiêu tuổi" in rmsgs[0].text
    assert env.retriever.calls == [FULL_Q]
    _, _, amsgs = env.answer_p.requests[0]
    assert f"CÂU HỎI CẦN TRẢ LỜI: {FULL_Q}" in amsgs[0].text
    assert "Nam từ đủ 20 tuổi [điểm a khoản 1 Điều 8]" not in amsgs[0].text
    assert events[-1][1]["chi_tiet"]["cau_hoi_viet_lai"] == FULL_Q


async def test_followup_rewrite_failure_uses_fallback_query() -> None:
    env = make_env(rewrite_scripts={LIGHT: [Script(error_before=overloaded())]})
    hid = _seed(env)
    events = await collect(run_ask(FOLLOWUP, env.deps, never_disconnected, hoi_thoai_id=hid))
    assert env.retriever.calls == ["Tuổi kết hôn của nam Còn nữ thì sao?"]
    _, _, amsgs = env.answer_p.requests[0]
    assert amsgs == answer_messages(FOLLOWUP, _context())
    chi_tiet = events[-1][1]["chi_tiet"]
    assert chi_tiet["viet_lai_loi"] is not None
    assert "câu hỏi gốc" not in chi_tiet["viet_lai_loi"]
    assert "lượt trước" in chi_tiet["viet_lai_loi"]
    assert chi_tiet["truy_van_tim"] == "Tuổi kết hôn của nam Còn nữ thì sao?"


async def test_first_turn_has_no_truy_van_tim() -> None:
    env = make_env(rewrite_scripts={LIGHT: [Script(error_before=overloaded())]})
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    chi_tiet = events[-1][1]["chi_tiet"]
    assert "câu hỏi gốc" in chi_tiet["viet_lai_loi"]
    assert chi_tiet.get("truy_van_tim") is None


async def test_previous_turns_error_ends_with_loi_and_finishes_placeholder() -> None:
    env = make_env()

    def boom(*_a: object, **_k: object) -> list:
        raise RuntimeError("db tạm thời lỗi")

    env.store.previous_turns = boom  # type: ignore[method-assign]
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    names = [n for n, _ in events]
    assert names[-2:] == ["loi", "ket_thuc"]
    assert events[-1][1]["trang_thai"] == "loi"
    assert len(env.store.finished) == 1


async def test_no_finished_previous_turn_treated_as_first() -> None:
    env = make_env()
    hid = "hoi-thoai-2"
    env.store.conversations[hid] = "x"
    await collect(run_ask(QUESTION, env.deps, never_disconnected, hoi_thoai_id=hid))
    _, rsys, rmsgs = env.rewrite_p.requests[0]
    assert rsys == REWRITE_SYSTEM and rmsgs == rewrite_messages(QUESTION)
    _, asys, amsgs = env.answer_p.requests[0]
    assert asys == ANSWER_SYSTEM and amsgs == answer_messages(QUESTION, _context())


# ---- analysis (②) ----

NEW_STEPS = ["trich_du_kien", "xac_dinh_van_de", "tim_bo_sung"]


def _buoc(events):
    return [(d["buoc"], d["trang_thai"]) for n, d in events if n == "buoc"]


async def test_analysis_event_order() -> None:
    env = make_env(analysis=True)
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    assert _buoc(events) == [
        ("hieu_cau_hoi", "bat_dau"), ("hieu_cau_hoi", "xong"), ("tim_dieu", "bat_dau"), ("tim_dieu", "xong"),
        ("trich_du_kien", "bat_dau"), ("trich_du_kien", "xong"), ("xac_dinh_van_de", "bat_dau"),
        ("xac_dinh_van_de", "xong"), ("tim_bo_sung", "bo_qua"), ("soan", "bat_dau"), ("soan", "xong"),
    ]
    ns = names(events)
    assert ns.index("phan_tich") < ns.index("chu")
    ct = events[-1][1]["chi_tiet"]
    assert ct["phan_tich"]["van_de"] == ["Điều kiện kết hôn"] and ct["phan_tich"]["model_van_de"] == HYDROGEN
    assert ct["trang_thai_buoc"] == {"trich_du_kien": "xong", "xac_dinh_van_de": "xong", "tim_bo_sung": "bo_qua"}
    assert all(k in ct["thoi_gian_ms"] for k in NEW_STEPS)
    assert env.store.finished[0].chi_tiet["phan_tich"] is not None


async def test_analysis_uses_analysis_prompt() -> None:
    env = make_env(analysis=True)
    await collect(run_ask(QUESTION, env.deps, never_disconnected))
    _, system, msgs = env.answer_p.requests[-1]
    assert system == ANALYSIS_SYSTEM
    assert "DỮ KIỆN: Không có dữ kiện riêng." in msgs[0].text


async def test_at_most_two_answer_model_calls() -> None:
    env = make_env(analysis=True)
    await collect(run_ask(QUESTION, env.deps, never_disconnected))
    assert env.answer_p.calls == [(HYDROGEN, "generate"), (HYDROGEN, "stream")]


async def test_refusal_skips_analysis() -> None:
    env = make_env(chunks=[chunk(score_rerank=-9.0)], analysis=True)
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    assert env.answer_p.calls == []
    assert [c for c in env.ledger.rows if c.get("buoc") == "phan_tich"] == []
    assert _buoc(events)[-4:] == [(s, "bo_qua") for s in ["soan", *NEW_STEPS]]
    ct = events[-1][1]["chi_tiet"]
    assert ct["phan_tich"] is None and ct["trang_thai_buoc"] == {s: "bo_qua" for s in NEW_STEPS}


async def test_disconnect_during_issues_no_answer_call() -> None:
    env = make_env(analysis=True)

    async def gone() -> bool:
        return any(c[1] == "generate" for c in env.answer_p.calls)  # issues call done

    events = await collect(run_ask(QUESTION, env.deps, gone))
    assert env.store.finished[0].trang_thai == "da_dung"
    assert [c for c in env.answer_p.calls if c[1] == "stream"] == []
    assert not [r for r in env.ledger.rows if r.get("buoc") == "soan"]
    assert "ket_thuc" not in names(events)


async def test_restart_uses_extended_table() -> None:
    x = replace(D8, dieu_khoan_id="id-x", dieu_so="200", tieu_de="X", noi_dung="x",
                cau_truc={"mo_dau": [], "khoan": [{"so": "1", "noi_dung": "x", "diem": []}]})
    by_id = {"id-d8": D8, "id-x": x}
    both = build_code_table([D8, x])
    code_x = next(k for k, r in both.entries.items() if r.dieu_khoan_id == "id-x")
    issues = json.dumps({"van_de": ["v"], "thieu_du_kien": [], "truy_van_bo_sung": "them"}, ensure_ascii=False)

    class R(FakeRetriever):
        def search(self, query, filters, k):
            self.calls.append(query)
            return [chunk(2.0, "id-d8")] if len(self.calls) == 1 else [chunk(3.0, "id-x")]

    env = make_env(
        analysis=True, issues_json=issues, retriever=R([]),
        answer_scripts={
            HYDROGEN: [Script(["dở ", "dang"], error_after=1)],
            FLASH_36: [Script([f"Theo [{code_x}]."])],
        },
    )
    env.deps.load_articles = lambda ids: [by_id[i] for i in ids]
    events = await collect(run_ask(QUESTION, env.deps, never_disconnected))
    refs = [r for n, d in events if n == "trich_dan" for r in d["refs"]]
    assert refs and refs[0]["dieu_khoan_id"] == "id-x"
    assert "canh_bao" not in names(events)
    assert env.store.finished[0].canh_bao_trich_dan is False


async def test_followup_analysis_gets_full_question() -> None:
    env = make_env(rewrite_scripts={LIGHT: [Script([FULL_Q])]}, analysis=True)
    hid = _seed(env)
    await collect(run_ask(FOLLOWUP, env.deps, never_disconnected, hoi_thoai_id=hid))
    facts_req = [r for r in env.rewrite_p.requests if r[1] != REWRITE_FOLLOWUP_SYSTEM][-1]
    assert f"CÂU HỎI CẦN TRẢ LỜI: {FULL_Q}" in facts_req[2][0].text
