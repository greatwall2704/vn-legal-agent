"""Tests for the analysis preparation graph (facts -> issues -> optional supplementary search)."""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

from app.agent.graph import MAX_CONTEXT_CHARS, AnalysisResult, run_analysis
from app.ask.codes import build_code_table, build_context
from tests.fakes import D8, FakeLLMProvider, FakeRetriever, InMemoryLedger, Script, overloaded, rate_limited
from tests.test_pipeline import HYDROGEN, LIGHT, LA, NOW, chunk, make_env, never_disconnected

from app.config import Settings
from app.llm.chain import FallbackChain
from app.llm.quota import QuotaCounter

pytestmark = pytest.mark.anyio


def issues_json(query: str | None = None) -> str:
    return json.dumps(
        {"van_de": ["Điều kiện kết hôn"], "thieu_du_kien": ["Tuổi"], "truy_van_bo_sung": query},
        ensure_ascii=False,
    )


def new_article(n: int, size: int = 50):
    return replace(D8, dieu_khoan_id=f"id-n{n}", dieu_so=str(100 + n), tieu_de=f"T{n}", noi_dung="x" * size,
                   cau_truc={"mo_dau": [], "khoan": [{"so": "1", "noi_dung": "x" * size, "diem": []}]})


class G:
    def __init__(self, facts, issues_h, issues_l=None, *, chunks=None, retriever=None, articles=None):
        s = Settings(postgres_user="u", postgres_password="p", postgres_db="d")
        env = make_env(chunks=chunks or [], retriever=retriever, threshold=-5.0)
        ledger = InMemoryLedger()
        counter = QuotaCounter(ledger, s.model_limits(), LA)
        self.light = FakeLLMProvider({LIGHT: list(facts) + list(issues_l or [])})
        self.answer = FakeLLMProvider({HYDROGEN: list(issues_h)})
        self.ledger = ledger
        kw = dict(counter=counter, ledger=ledger, buoc="phan_tich", quota_tz=LA, clock=lambda: NOW)
        facts_chain = FallbackChain(self.light, [LIGHT], kw["counter"], ledger, buoc="phan_tich", quota_tz=LA, clock=lambda: NOW)
        issues_chain = FallbackChain(self.answer, [HYDROGEN, LIGHT], kw["counter"], ledger, buoc="phan_tich",
                                     quota_tz=LA, clock=lambda: NOW, providers={LIGHT: self.light})
        by_id = {a.dieu_khoan_id: a for a in (articles or [])}
        self.deps = replace(env.deps, facts_chain=facts_chain, issues_chain=issues_chain,
                            load_articles=lambda ids: [by_id[i] for i in ids if i in by_id])
        self.retriever = env.deps.retriever

    async def run(self, is_disconnected=never_disconnected, articles=None):
        out = AnalysisResult(articles=list(articles if articles is not None else [D8]))
        evs = [e async for e in run_analysis("q", None, out.articles, 1.0, self.deps, is_disconnected, "L1", out)]
        return evs, out


def buoc(evs):
    return [(d["buoc"], d["trang_thai"]) for n, d in evs if n == "buoc"]


async def test_happy_path_events_and_result() -> None:
    g = G([Script(["- A"])], [Script([issues_json()])])
    evs, out = await g.run()
    assert buoc(evs) == [("trich_du_kien", "bat_dau"), ("trich_du_kien", "xong"), ("xac_dinh_van_de", "bat_dau"),
                         ("xac_dinh_van_de", "xong"), ("tim_bo_sung", "bo_qua")]
    assert [n for n, _ in evs].count("phan_tich") == 1
    assert out.du_kien == ["A"] and out.issues.van_de == ["Điều kiện kết hôn"]
    assert out.trang_thai_buoc == {"trich_du_kien": "xong", "xac_dinh_van_de": "xong", "tim_bo_sung": "bo_qua"}
    assert g.retriever.calls == []


async def test_facts_failure_skips_but_continues() -> None:
    g = G([Script(error_before=overloaded())], [Script([issues_json()])])
    evs, out = await g.run()
    assert out.trang_thai_buoc["trich_du_kien"] == "bo_qua" and out.du_kien is None
    assert out.trang_thai_buoc["xac_dinh_van_de"] == "xong"
    assert any(n == "thu_model" for n, _ in evs)


async def test_issues_invalid_json_skips() -> None:
    g = G([Script(["- A"])], [Script(["xin lỗi"])])
    evs, out = await g.run()
    assert out.trang_thai_buoc["xac_dinh_van_de"] == "bo_qua" and out.issues is None
    assert g.retriever.calls == []


async def test_issues_falls_back_to_light() -> None:
    g = G([Script(["- A"])], [Script(error_before=rate_limited("ngay"))], [Script([issues_json()])])
    _, out = await g.run()
    assert out.trang_thai_buoc["xac_dinh_van_de"] == "xong" and out.model_van_de == LIGHT
    assert g.answer.calls == [(HYDROGEN, "generate")]


async def test_unexpected_error_skips_step() -> None:
    class Boom:
        async def generate(self, *a, **k):
            raise RuntimeError("db check violated")

    g = G([Script(["- A"])], [])
    g.deps = replace(g.deps, issues_chain=Boom())
    _, out = await g.run()
    assert out.trang_thai_buoc["xac_dinh_van_de"] == "bo_qua" and out.issues is None


def search_chunks(scores, ids=None):
    return [chunk(s, f"id-n{i}") for i, s in enumerate(scores)]


async def test_tim_bo_sung_appends_and_keeps_codes() -> None:
    arts = [new_article(i) for i in range(4)]
    g = G([Script(["- A"])], [Script([issues_json("tìm thêm")])], chunks=search_chunks([3.0, 2.0, -9.0, 1.0]), articles=arts)
    evs, out = await g.run()
    assert out.trang_thai_buoc["tim_bo_sung"] == "xong"
    assert [a.dieu_khoan_id for a in out.articles] == ["id-d8", "id-n0", "id-n1", "id-n3"]
    t_all, t_one = build_code_table(out.articles), build_code_table([D8])
    assert all(t_all.entries[k] == v for k, v in t_one.entries.items())
    dieu = [d for n, d in evs if n == "dieu"]
    assert len(dieu) == 1 and len(dieu[0]["danh_sach"]) == 4


async def test_tim_bo_sung_nothing_new() -> None:
    g = G([Script(["- A"])], [Script([issues_json("q")])], chunks=[chunk(2.0, "id-d8")], articles=[D8])
    evs, out = await g.run()
    assert out.trang_thai_buoc["tim_bo_sung"] == "xong"
    assert not [n for n, _ in evs if n == "dieu"] and out.articles == [D8]


async def test_tim_bo_sung_context_cap() -> None:
    arts = [new_article(i, MAX_CONTEXT_CHARS * 2 // 5) for i in range(4)]
    g = G([Script(["- A"])], [Script([issues_json("q")])], chunks=search_chunks([4.0, 3.0, 2.0, 1.0]), articles=arts)
    _, out = await g.run()
    assert len(out.articles) == 3  # D8 + 2 of 40% of the cap each; a third would exceed it
    assert len(build_context(build_code_table(out.articles))) <= MAX_CONTEXT_CHARS


async def test_tim_bo_sung_search_error() -> None:
    g = G([Script(["- A"])], [Script([issues_json("q")])], retriever=FakeRetriever([], error=RuntimeError("boom")))
    _, out = await g.run()
    assert out.trang_thai_buoc["tim_bo_sung"] == "loi" and out.articles == [D8]


async def test_disconnect_during_issues() -> None:
    g = G([Script(["- A"])], [Script([issues_json("q")])])

    async def gone() -> bool:
        return len(g.light.calls) >= 1  # False during facts, True once facts is done

    evs, out = await g.run(gone)
    assert out.dung is True
    assert g.answer.calls == [] and len(g.light.calls) == 1
    assert ("tim_bo_sung", "bo_qua") not in buoc(evs) and ("xac_dinh_van_de", "xong") not in buoc(evs)


async def test_disconnect_mid_call_stops_cleanly() -> None:
    import asyncio

    g = G([Script(["- A"])], [Script([issues_json("q")])])
    orig = g.answer.generate
    # flip only once the slow issues call has started (the pre-call check must not trip)
    started = {"v": False}

    async def gone2() -> bool:
        return started["v"]

    async def slow2(*a, **k):
        started["v"] = True
        await asyncio.sleep(1)
        return await orig(*a, **k)

    g.answer.generate = slow2  # type: ignore[method-assign]
    evs, out = await g.run(gone2)
    assert out.dung is True and started["v"]
    assert not [1 for n, d in evs if n == "buoc" and d["buoc"] == "tim_bo_sung"]
    assert ("xac_dinh_van_de", "xong") not in buoc(evs)
