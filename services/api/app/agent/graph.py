"""LangGraph preparation graph of the analysis stage: facts -> issues -> optional supplementary search."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from app.agent.parse import Issues, parse_facts, parse_issues
from app.agent.prompts import FACTS_SYSTEM, ISSUES_SYSTEM, facts_messages, issues_messages
from app.ask.codes import ArticleCtx, article_items, build_code_table, build_context, nfc, nhan_dieu, with_scores
from app.ask.guard import DISCONNECTED, guard
from app.llm.chain import Attempt, ChainExhausted, FallbackChain
from app.llm.types import LLMFatalError
from app.retrieval.types import TINH_TRANG_MAC_DINH, Filters

if TYPE_CHECKING:  # pipeline imports this module, so import it for typing only
    from app.ask.pipeline import AskDeps

Event = tuple[str, dict[str, Any]]

log = logging.getLogger(__name__)

MAX_BO_SUNG = 3
MAX_CONTEXT_CHARS = 9_000  # ~6k Groq tokens per question measured at 12,000 (08/12)


@dataclass
class AnalysisResult:
    articles: list[ArticleCtx]
    du_kien: list[str] | None = None  # None = step ②a skipped
    issues: Issues | None = None
    model_du_kien: str | None = None
    model_van_de: str | None = None
    dung: bool = False
    ms: dict[str, int | None] = field(default_factory=dict)
    trang_thai_buoc: dict[str, str] = field(default_factory=dict)


class _State(TypedDict, total=False):
    q: str
    full_question: str | None
    top: float | None
    lan_hoi_id: str
    articles: list[ArticleCtx]
    du_kien: list[str] | None
    issues: Issues | None
    model_du_kien: str | None
    model_van_de: str | None
    query: str | None
    dung: bool
    ms: dict[str, int | None]
    trang_thai_buoc: dict[str, str]


def _attempt_event(a: Attempt) -> Event:
    return "thu_model", {"buoc": a.buoc, "model": a.model, "ket_qua": a.ket_qua, "ms": a.ms}


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def build_graph(deps: AskDeps, is_disconnected: Callable[[], Awaitable[bool]]):
    def start(step: str) -> tuple[Callable[[Event], None], float]:
        write = get_stream_writer()
        write(("buoc", {"buoc": step, "trang_thai": "bat_dau", "ms": None}))
        return write, time.perf_counter()

    def finish(state: _State, write, step: str, status: str, t0: float, **upd: Any) -> _State:
        ms = _ms(t0)
        write(("buoc", {"buoc": step, "trang_thai": status, "ms": ms}))
        return {**upd, "ms": {**state.get("ms", {}), step: ms},
                "trang_thai_buoc": {**state.get("trang_thai_buoc", {}), step: status}}

    async def call(chain: FallbackChain, messages, system: str, state: _State, write):
        """Returns the LLMResult, None when the chain failed (attempts are emitted either way), or DISCONNECTED."""
        try:
            got = await guard(
                chain.generate(messages, system=system, nguon="web", lan_hoi_id=state["lan_hoi_id"]),
                is_disconnected, deps.poll_interval_s,
            )
            if got is DISCONNECTED:
                return DISCONNECTED
            result, attempts = got
        except (ChainExhausted, LLMFatalError) as exc:
            for a in getattr(exc, "attempts", []) or []:
                write(_attempt_event(a))
            return None
        except Exception:  # e.g. a ledger write failing: skip the step, the turn continues (spec 5.1/5.2)
            log.exception("analysis step failed unexpectedly")
            return None
        for a in attempts:
            write(_attempt_event(a))
        return result

    async def trich_du_kien(state: _State) -> _State:
        if await is_disconnected():
            return {"dung": True}
        assert deps.facts_chain is not None
        write, t0 = start("trich_du_kien")
        res = await call(deps.facts_chain, facts_messages(state["q"], state["full_question"]), FACTS_SYSTEM, state, write)
        if res is DISCONNECTED:
            return {"dung": True}
        facts = parse_facts(res.text) if res is not None else None
        return finish(state, write, "trich_du_kien", "bo_qua" if facts is None else "xong", t0,
                      du_kien=facts, model_du_kien=res.model if facts is not None else None)

    async def xac_dinh_van_de(state: _State) -> _State:
        if await is_disconnected():
            return {"dung": True}
        assert deps.issues_chain is not None
        write, t0 = start("xac_dinh_van_de")
        titles = [f"D{i}. {nhan_dieu(a)}: {nfc(a.tieu_de)}" for i, a in enumerate(state["articles"], 1)]
        res = await call(deps.issues_chain,
                         issues_messages(state["q"], state["full_question"], state.get("du_kien"), titles),
                         ISSUES_SYSTEM, state, write)
        if res is DISCONNECTED:
            return {"dung": True}
        issues = parse_issues(res.text) if res is not None else None
        write(("phan_tich", {
            "du_kien": state.get("du_kien"),
            "van_de": issues.van_de if issues else [],
            "thieu_du_kien": issues.thieu_du_kien if issues else [],
            "truy_van_bo_sung": issues.truy_van_bo_sung if issues else None,
        }))
        return finish(state, write, "xac_dinh_van_de", "bo_qua" if issues is None else "xong", t0,
                      issues=issues, model_van_de=res.model if issues is not None else None,
                      query=issues.truy_van_bo_sung if issues else None)

    async def tim_bo_sung(state: _State) -> _State:
        if await is_disconnected():
            return {"dung": True}
        write, t0 = start("tim_bo_sung")
        articles = list(state["articles"])
        try:
            chunks = await guard(
                asyncio.to_thread(deps.retriever.search, state["query"],
                                  Filters(tinh_trang=TINH_TRANG_MAC_DINH, linh_vuc=deps.linh_vuc), deps.top_k),
                is_disconnected, deps.poll_interval_s,
            )
            if chunks is DISCONNECTED:
                return {"dung": True}
            have = {a.dieu_khoan_id for a in articles}
            new_ids = list(dict.fromkeys(c.dieu_khoan_id for c in chunks if c.dieu_khoan_id not in have))
            new = with_scores(await asyncio.to_thread(deps.load_articles, new_ids), chunks) if new_ids else []
            new = sorted((a for a in new if a.diem_rerank is not None and a.diem_rerank >= deps.threshold),
                         key=lambda a: a.diem_rerank, reverse=True)
            added = 0
            for a in new:
                if added >= MAX_BO_SUNG or len(build_context(build_code_table(articles + [a]))) > MAX_CONTEXT_CHARS:
                    break
                articles.append(a)
                added += 1
            if added:
                write(("dieu", {"danh_sach": article_items(articles), "nguong": deps.threshold, "diem_cao_nhat": state.get("top")}))
            return finish(state, write, "tim_bo_sung", "xong", t0, articles=articles)
        except Exception:
            log.exception("supplementary search failed")
            return finish(state, write, "tim_bo_sung", "loi", t0, articles=list(state["articles"]))

    def after_facts(state: _State) -> str:
        return END if state.get("dung") else "xac_dinh_van_de"

    def after_issues(state: _State) -> str:
        return "tim_bo_sung" if state.get("query") and not state.get("dung") else END

    g = StateGraph(_State)
    g.add_node("trich_du_kien", trich_du_kien)
    g.add_node("xac_dinh_van_de", xac_dinh_van_de)
    g.add_node("tim_bo_sung", tim_bo_sung)
    g.add_edge(START, "trich_du_kien")
    g.add_conditional_edges("trich_du_kien", after_facts, ["xac_dinh_van_de", END])
    g.add_conditional_edges("xac_dinh_van_de", after_issues, ["tim_bo_sung", END])
    g.add_edge("tim_bo_sung", END)
    return g.compile()


async def run_analysis(
    q: str,
    full_question: str | None,
    articles: list[ArticleCtx],
    top: float | None,
    deps: AskDeps,
    is_disconnected: Callable[[], Awaitable[bool]],
    lan_hoi_id: str,
    out: AnalysisResult,
) -> AsyncIterator[Event]:
    assert deps.facts_chain is not None and deps.issues_chain is not None
    graph = build_graph(deps, is_disconnected)
    state: _State = {"q": q, "full_question": full_question, "top": top, "lan_hoi_id": lan_hoi_id,
                     "articles": list(articles), "dung": False, "ms": {}, "trang_thai_buoc": {}}
    final: dict[str, Any] = dict(state)
    async for mode, chunk in graph.astream(state, stream_mode=["custom", "values"]):
        if mode == "custom":
            yield chunk
        else:
            final = chunk
    out.articles = final["articles"]
    out.du_kien = final.get("du_kien")
    out.issues = final.get("issues")
    out.model_du_kien = final.get("model_du_kien")
    out.model_van_de = final.get("model_van_de")
    out.dung = bool(final.get("dung"))
    out.ms = dict(final.get("ms", {}))
    out.trang_thai_buoc = dict(final.get("trang_thai_buoc", {}))
    if not out.dung and "tim_bo_sung" not in out.trang_thai_buoc:
        out.ms["tim_bo_sung"] = None
        out.trang_thai_buoc["tim_bo_sung"] = "bo_qua"
        yield "buoc", {"buoc": "tim_bo_sung", "trang_thai": "bo_qua", "ms": None}
