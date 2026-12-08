"""Pipeline `/ask` (Task 7): rewrite the question, find Articles (Điều), apply the refusal threshold, draft the answer, save the question turn (lan_hoi).

Key invariants (see Review Focus, item 3):
- The `lan_hoi` placeholder record is created SYNCHRONOUSLY before anything else.
- Every exit path (done, out of quota, stopped, no basis, error, cancelled) updates the record in `finally`,
  with a SYNCHRONOUS call (no `await`: awaiting in `finally` under the anyio cancel scope would be cancelled again).
- If the client disconnects, the LLM is not called to draft.
- The browser only receives text that has passed through `CitationStreamFilter`; `tra_loi_goc` is only stored in the DB.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.ask.citation_filter import (
    CitationStreamFilter,
    CiteSeg,
    FilterReport,
    Segment,
    TextSeg,
    visible_text,
)
from app.agent.graph import AnalysisResult, run_analysis
from app.agent.prompts import ANALYSIS_SYSTEM, analysis_messages
from app.ask.codes import ArticleCtx, CodeTable, article_items, build_code_table, build_context, nfc, with_scores
from app.ask.guard import DISCONNECTED as _DISCONNECTED
from app.ask.guard import guard as _guard
from app.ask.conversation import LuotTruoc, build_history_block, clean_title, fallback_query
from app.ask.prompts import (
    ANSWER_SYSTEM,
    CANH_BAO_TRICH_DAN,
    LUU_Y_LUAT_SU,
    REWRITE_FOLLOWUP_SYSTEM,
    REWRITE_SYSTEM,
    TITLE_SYSTEM,
    amended_note,
    answer_messages,
    answer_messages_followup,
    refusal_text,
    rewrite_messages,
    rewrite_messages_followup,
    title_messages,
)
from app.llm.chain import (
    Attempt,
    ChainExhausted,
    FallbackChain,
    MidStreamError,
    RestartEvent,
    TokenEvent,
)
from app.llm.quota import format_reset_local, next_reset
from app.llm.types import LLMFatalError
from app.retrieval.embedder_client import EmbedderError
from app.retrieval.types import TINH_TRANG_MAC_DINH, Filters, Retriever
from app.web.normalize import normalize_question
from app.web.store import HistoryStore, LanHoiFinal, LuotMoi

logger = logging.getLogger(__name__)

Event = tuple[str, dict[str, Any]]
MAX_REWRITE_CHARS = 500
# Wait at most this many seconds for the conversation-naming task before ket_thuc (usually finished long before, while Articles are still being searched)
TITLE_WAIT_S = 10.0


@dataclass
class AskDeps:
    retriever: Retriever
    load_articles: Callable[[list[str]], list[ArticleCtx]]
    rewrite_chain: FallbackChain
    answer_chain: FallbackChain
    store: HistoryStore
    threshold: float
    top_k: int
    linh_vuc: tuple[str, ...]
    quota_tz: ZoneInfo
    display_tz: ZoneInfo
    clock: Callable[[], datetime]
    poll_interval_s: float = 1.0
    # Light model chain that names the conversation from the first question (D-22). None keeps the question as the name.
    title_chain: FallbackChain | None = None
    # Analysis chains: facts on the light model, issues on the answer model then light. None disables analysis.
    facts_chain: FallbackChain | None = None
    issues_chain: FallbackChain | None = None


@dataclass
class _State:
    """Accumulated state of one question. The default is 'loi/gian_doan' (correct if the process dies midway)."""

    id: str
    cau_hoi: str
    clock: Callable[[], datetime]
    t0: float = field(default_factory=time.perf_counter)
    trang_thai: str = "loi"
    loai_loi: str | None = "gian_doan"
    canh_bao: bool = False
    segs: list[Segment] = field(default_factory=list)
    doan: list[dict] = field(default_factory=list)
    raw: str = ""
    attempts: list[dict] = field(default_factory=list)
    model_viet_lai: str | None = None
    model_soan: str | None = None
    cau_hoi_viet_lai: str | None = None
    viet_lai_loi: str | None = None
    truy_van_tim: str | None = None  # the question actually used to find Articles when the rewrite failed in a follow-up turn
    dieu: list[dict] = field(default_factory=list)
    nguong: float = 0.0
    diem_cao_nhat: float | None = None
    ms: dict[str, int | None] = field(
        default_factory=lambda: {"hieu_cau_hoi": None, "tim_dieu": None, "soan": None, "tong": None}
    )
    report: FilterReport | None = None
    cited_ids: set[str] = field(default_factory=set)
    loi: dict | None = None
    phan_tich: dict | None = None  # data of the `phan_tich` event; None when step ② did not run
    trang_thai_buoc: dict[str, str] = field(default_factory=dict)  # status of the 3 analysis steps
    analysis: AnalysisResult | None = None
    analysis_on: bool = False
    done: bool = False  # reached ket_thuc normally: a later interruption does not change it to da_dung

    def add(self, seg: Segment) -> None:
        """Record a segment about to be sent to the browser (call BEFORE yield)."""
        self.segs.append(seg)
        if isinstance(seg, TextSeg):
            self.doan.append({"loai": "chu", "text": seg.text})
        elif isinstance(seg, CiteSeg):
            self.doan.append(
                {"loai": "trich_dan", "refs": [r.to_public() for r in seg.refs], "van_xuoi": seg.van_xuoi}
            )
            self.cited_ids.update(r.dieu_khoan_id for r in seg.refs)
        else:
            self.doan.append({"loai": "canh_bao"})

    def reset_answer(self) -> None:
        """Discard the unfinished answer (when another model rewrites it from scratch). Keeps the attempt log."""
        self.segs.clear()
        self.doan.clear()
        self.raw = ""
        self.cited_ids.clear()

    def chi_tiet(self) -> dict:
        rep = self.report
        self.ms["tong"] = round((time.perf_counter() - self.t0) * 1000)
        dieu = [{**d, "da_trich": d["dieu_khoan_id"] in self.cited_ids} for d in self.dieu]
        out: dict[str, Any] = {
            "cau_hoi_viet_lai": self.cau_hoi_viet_lai,
            "viet_lai_loi": self.viet_lai_loi,
            "truy_van_tim": self.truy_van_tim,
            "dieu": dieu,
            "nguong": self.nguong,
            "diem_cao_nhat": self.diem_cao_nhat,
            "lan_thu_model": list(self.attempts),
            "model_viet_lai": self.model_viet_lai,
            "model_soan": self.model_soan,
            "thoi_gian_ms": dict(self.ms),
            "kiem_tra_trich_dan": {
                "hop_le": rep.valid_count if rep else 0,
                "tong": rep.total if rep else 0,
                "bi_loai": list(rep.invalid) if rep else [],
            },
        }
        if self.analysis_on:
            a = self.analysis
            out["phan_tich"] = (
                {**self.phan_tich, "model_du_kien": a.model_du_kien if a else None,
                 "model_van_de": a.model_van_de if a else None}
                if self.phan_tich is not None else None
            )
            out["trang_thai_buoc"] = dict(self.trang_thai_buoc)
            out["thoi_gian_ms"].update({k: self.ms.get(k) for k in _NEW_STEPS})
        if self.loi is not None:
            out["loi"] = self.loi
        return out

    def tra_loi(self) -> str:
        van_ban = visible_text(self.segs).rstrip()
        return f"{van_ban}\n\n{LUU_Y_LUAT_SU}" if van_ban else LUU_Y_LUAT_SU

    def final(self) -> LanHoiFinal:
        return LanHoiFinal(
            id=self.id,
            trang_thai=self.trang_thai,
            loai_loi=self.loai_loi,
            canh_bao_trich_dan=self.canh_bao,
            tra_loi=self.tra_loi(),
            tra_loi_doan=list(self.doan),
            tra_loi_goc=self.raw,
            model_soan=self.model_soan,
            chi_tiet=self.chi_tiet(),
            xong_luc=self.clock(),
        )

    def ket_thuc(self) -> Event:
        rep = self.report
        return (
            "ket_thuc",
            {
                "lan_hoi_id": self.id,
                "trang_thai": self.trang_thai,
                "canh_bao_trich_dan": self.canh_bao,
                "canh_bao_text": CANH_BAO_TRICH_DAN if self.canh_bao else None,
                "luu_y": LUU_Y_LUAT_SU,
                "kiem_tra": {
                    "hop_le": rep.valid_count if rep else 0,
                    "tong": rep.total if rep else 0,
                },
                "chi_tiet": self.chi_tiet(),
            },
        )


_NEW_STEPS = ("trich_du_kien", "xac_dinh_van_de", "tim_bo_sung")


def _attempt_dict(a: Attempt) -> dict:
    return asdict(a)


def _attempt_event(a: Attempt) -> Event:
    return (
        "thu_model",
        {"buoc": a.buoc, "model": a.model, "ket_qua": a.ket_qua, "ms": a.ms},
    )


def _seg_event(seg: Segment) -> Event:
    if isinstance(seg, TextSeg):
        return "chu", {"text": seg.text}
    if isinstance(seg, CiteSeg):
        return "trich_dan", {"refs": [r.to_public() for r in seg.refs], "van_xuoi": seg.van_xuoi}
    return "canh_bao", {}


def _ms(t: float) -> int:
    return round((time.perf_counter() - t) * 1000)


async def _dat_tieu_de(q: str, deps: AskDeps, hoi_thoai_id: str, lan_hoi_id: str) -> None:
    """Name the conversation from the first question (D-22). Every error is ignored: the name stays as the question."""
    assert deps.title_chain is not None
    try:
        result, _ = await deps.title_chain.generate(
            title_messages(q), system=TITLE_SYSTEM, nguon="web", lan_hoi_id=lan_hoi_id
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - out of quota, overloaded, or config error: does not affect the question turn
        logger.warning("Could not name conversation %s: %s", hoi_thoai_id, type(exc).__name__)
        return
    tieu_de = clean_title(result.text)
    if tieu_de is None:
        return
    try:
        await asyncio.to_thread(deps.store.set_title, hoi_thoai_id, tieu_de)
    except Exception:  # noqa: BLE001
        logger.exception("Could not save conversation name %s", hoi_thoai_id)


async def _cho_tieu_de(task: asyncio.Task[None] | None) -> None:
    """Wait for the naming task at most `TITLE_WAIT_S` seconds; if it takes longer, cancel it and keep the question as the name."""
    if task is None or task.done():
        return
    await asyncio.wait({task}, timeout=TITLE_WAIT_S)
    if not task.done():
        task.cancel()


def _clean_rewrite(text: str) -> str:
    one_line = " ".join(nfc(text).split())
    return one_line[:MAX_REWRITE_CHARS].strip()


async def run_ask(
    question: str,
    deps: AskDeps,
    is_disconnected: Callable[[], Awaitable[bool]],
    hoi_thoai_id: str | None = None,
) -> AsyncIterator[Event]:
    """Run one question, yielding the events in order (name, data). See the SSE contract in the Task 7 plan."""
    q = nfc(question).strip()
    st = _State(id=str(uuid4()), cau_hoi=q, clock=deps.clock)
    # Synchronous, BEFORE anything else: if the process dies midway, the record still exists
    luot = deps.store.create_placeholder(st.id, q, normalize_question(q), deps.clock(), hoi_thoai_id)
    tieu_de_task: asyncio.Task[None] | None = None
    try:
        # Inside try: a temporary store error ends with the generic loi event, without breaking the stream
        turns = deps.store.previous_turns(luot.hoi_thoai_id, luot.thu_tu)
        if luot.thu_tu == 1 and deps.title_chain is not None:
            # Runs in parallel with the steps; finishes before ket_thuc so the browser reloads the list and sees the new name
            tieu_de_task = asyncio.ensure_future(_dat_tieu_de(q, deps, luot.hoi_thoai_id, st.id))
        async with aclosing(_steps(q, deps, st, is_disconnected, luot, turns)) as steps:
            async for ev in steps:
                yield ev
        if st.trang_thai != "da_dung":
            await _cho_tieu_de(tieu_de_task)
            st.done = True
            yield st.ket_thuc()
    except (asyncio.CancelledError, GeneratorExit):
        if not st.done:
            st.trang_thai = "da_dung"
            st.loai_loi = None
        raise
    except Exception:  # noqa: BLE001 - unexpected error: log it (without exposing details), report a generic error
        logger.exception("Unexpected error in the /ask pipeline")
        st.trang_thai, st.loai_loi = "loi", "khac"
        st.loi = {"loai": "khac", "thong_bao": "Có lỗi không mong muốn, xem log api.", "dat_lai_luc": None}
        st.done = True
        yield "loi", dict(st.loi)
        await _cho_tieu_de(tieu_de_task)
        yield st.ket_thuc()
    finally:
        # SYNCHRONOUS, NO await
        if tieu_de_task is not None and not tieu_de_task.done():
            tieu_de_task.cancel()
        try:
            deps.store.finish(st.final())
        except Exception:  # noqa: BLE001
            logger.exception("Could not save lan_hoi %s", st.id)


async def _steps(
    q: str,
    deps: AskDeps,
    st: _State,
    is_disconnected: Callable[[], Awaitable[bool]],
    luot: LuotMoi,
    turns: list[LuotTruoc],
) -> AsyncIterator[Event]:
    analysis_on = deps.facts_chain is not None and deps.issues_chain is not None
    st.analysis_on = analysis_on
    # 1. The first two events, before calling anything
    yield "lan_hoi", {"id": st.id, "cau_hoi": q, "hoi_thoai_id": luot.hoi_thoai_id, "thu_tu": luot.thu_tu}
    yield "buoc", {"buoc": "hieu_cau_hoi", "trang_thai": "bat_dau", "ms": None}

    # 2. Rewrite the question (on error, use the original question, Q5)
    t = time.perf_counter()
    query = q
    full_question: str | None = None  # full question written by the model (only exists in follow-up turns)
    if turns:
        rewrite_system = REWRITE_FOLLOWUP_SYSTEM
        rewrite_msgs = rewrite_messages_followup(q, build_history_block(turns))
    else:
        rewrite_system = REWRITE_SYSTEM
        rewrite_msgs = rewrite_messages(q)
    rewrite_attempts: list[Attempt] = []
    rewrite_err: str | None = None
    try:
        res = await _guard(
            deps.rewrite_chain.generate(
                rewrite_msgs, system=rewrite_system, nguon="web", lan_hoi_id=st.id
            ),
            is_disconnected,
            deps.poll_interval_s,
        )
    except ChainExhausted as exc:
        rewrite_attempts = exc.attempts
        rewrite_err = "Bước viết lại câu hỏi hết lượt hoặc quá tải, dùng câu hỏi gốc."
    except LLMFatalError:
        rewrite_err = "Bước viết lại câu hỏi lỗi cấu hình LLM, dùng câu hỏi gốc."
    else:
        if res is _DISCONNECTED:
            st.trang_thai, st.loai_loi = "da_dung", None
            return
        result, rewrite_attempts = res
        rewritten = _clean_rewrite(result.text)
        if rewritten:
            query = rewritten
            if turns:
                full_question = rewritten
            st.cau_hoi_viet_lai = rewritten
            st.model_viet_lai = result.model
        else:
            rewrite_err = "Model viết lại trả về rỗng, dùng câu hỏi gốc."
    if turns and full_question is None:
        # Rewrite failed: find Articles using the latest turn's question combined with the current question
        query = fallback_query(turns, q)
        st.truy_van_tim = query
        if rewrite_err:
            rewrite_err = rewrite_err.removesuffix("dùng câu hỏi gốc.") + "tìm Điều bằng câu lượt trước ghép câu hiện tại."
    st.viet_lai_loi = rewrite_err
    for a in rewrite_attempts:
        st.attempts.append(_attempt_dict(a))
        yield _attempt_event(a)
    yield "viet_lai", {
        "cau_hoi_viet_lai": st.cau_hoi_viet_lai,
        "model": st.model_viet_lai,
        "loi": rewrite_err,
    }
    st.ms["hieu_cau_hoi"] = _ms(t)
    yield "buoc", {
        "buoc": "hieu_cau_hoi",
        "trang_thai": "bo_qua" if rewrite_err else "xong",
        "ms": st.ms["hieu_cau_hoi"],
    }

    # 3. Find Articles
    st.nguong = deps.threshold
    yield "buoc", {"buoc": "tim_dieu", "trang_thai": "bat_dau", "ms": None}
    t = time.perf_counter()
    try:
        chunks = await _guard(
            asyncio.to_thread(
                deps.retriever.search,
                query,
                Filters(tinh_trang=TINH_TRANG_MAC_DINH, linh_vuc=deps.linh_vuc),
                deps.top_k,
            ),
            is_disconnected,
            deps.poll_interval_s,
        )
    except EmbedderError:
        st.trang_thai, st.loai_loi = "loi", "embedder"
        st.loi = {
            "loai": "embedder",
            "thong_bao": "Bộ tìm Điều luật chưa sẵn sàng, thử lại sau ít phút",
            "dat_lai_luc": None,
        }
        yield "loi", dict(st.loi)
        yield "buoc", {"buoc": "tim_dieu", "trang_thai": "loi", "ms": _ms(t)}
        return
    except Exception:  # noqa: BLE001
        logger.exception("Error while searching for Articles")
        st.trang_thai, st.loai_loi = "loi", "khac"
        st.loi = {"loai": "khac", "thong_bao": "Lỗi khi tìm Điều luật, xem log api.", "dat_lai_luc": None}
        yield "loi", dict(st.loi)
        yield "buoc", {"buoc": "tim_dieu", "trang_thai": "loi", "ms": _ms(t)}
        return
    if chunks is _DISCONNECTED:
        st.trang_thai, st.loai_loi = "da_dung", None
        return

    ids = [c.dieu_khoan_id for c in chunks]
    articles = await asyncio.to_thread(deps.load_articles, ids)
    articles = with_scores(articles, chunks)
    table: CodeTable = build_code_table(articles)
    reranks = [c.score_rerank for c in chunks if c.score_rerank is not None]
    top = max(reranks) if reranks else None
    st.diem_cao_nhat = top
    st.dieu = article_items(articles)
    yield "dieu", {"danh_sach": st.dieu, "nguong": deps.threshold, "diem_cao_nhat": top}
    st.ms["tim_dieu"] = _ms(t)
    yield "buoc", {"buoc": "tim_dieu", "trang_thai": "xong", "ms": st.ms["tim_dieu"]}

    # 4. Refusal threshold: do NOT call the drafting model
    if not articles or top is None or top < deps.threshold:
        st.trang_thai, st.loai_loi = "khong_can_cu", None
        seg = TextSeg(refusal_text())
        st.add(seg)
        yield _seg_event(seg)
        yield "buoc", {"buoc": "soan", "trang_thai": "bo_qua", "ms": None}
        if analysis_on:
            for step in _NEW_STEPS:
                st.trang_thai_buoc[step] = "bo_qua"
                yield "buoc", {"buoc": step, "trang_thai": "bo_qua", "ms": None}
        return

    # 5. If the client has disconnected, do not spend a drafting call
    if await is_disconnected():
        st.trang_thai, st.loai_loi = "da_dung", None
        return

    # 5b. Analysis: facts, issues, optional supplementary search (may extend the Articles)
    analysis_prompt: tuple[list[str] | None, Any] | None = None
    if analysis_on:
        out = AnalysisResult(articles=articles)
        st.analysis = out
        async for ev in run_analysis(q, full_question, articles, top, deps, is_disconnected, st.id, out):
            name, data = ev
            if name == "thu_model":
                st.attempts.append({k: data[k] for k in ("buoc", "model", "ket_qua", "ms")})
            elif name == "dieu":
                st.dieu = data["danh_sach"]
            elif name == "phan_tich":
                st.phan_tich = data
            elif name == "buoc" and data["buoc"] in _NEW_STEPS and data["trang_thai"] != "bat_dau":
                st.trang_thai_buoc[data["buoc"]] = data["trang_thai"]
                st.ms[data["buoc"]] = data["ms"]
            yield ev
        if out.dung:
            st.trang_thai, st.loai_loi = "da_dung", None
            return
        if await is_disconnected():
            st.trang_thai, st.loai_loi = "da_dung", None
            return
        articles = out.articles
        table = build_code_table(articles)
        analysis_prompt = (out.du_kien, out.issues)

    # 6. Draft the answer, filter citations token by token
    yield "buoc", {"buoc": "soan", "trang_thai": "bat_dau", "ms": None}
    t = time.perf_counter()
    filt = CitationStreamFilter(table)
    st.report = filt.report
    context = build_context(table)
    if analysis_prompt is not None:
        answer_msgs = analysis_messages(q, full_question, context, *analysis_prompt)
    elif full_question is not None:
        answer_msgs = answer_messages_followup(q, full_question, context)
    else:
        answer_msgs = answer_messages(q, context)
    stream = deps.answer_chain.stream(
        answer_msgs,
        system=ANALYSIS_SYSTEM if analysis_prompt is not None else ANSWER_SYSTEM,
        nguon="web",
        lan_hoi_id=st.id,
        restart_mid_stream=True,
    )
    try:
        async with aclosing(stream):
            async for ev in stream:
                if isinstance(ev, Attempt):
                    st.attempts.append(_attempt_dict(ev))
                    yield _attempt_event(ev)
                elif isinstance(ev, RestartEvent):
                    # The previous model was cut off midway and the new model rewrites from scratch: discard the whole unfinished part
                    filt = CitationStreamFilter(table)
                    st.report = filt.report
                    st.reset_answer()
                    yield "lam_lai", {"tu_model": ev.tu_model, "model": ev.model}
                elif isinstance(ev, TokenEvent):
                    st.raw += ev.text
                    st.model_soan = ev.model
                    for seg in filt.feed(ev.text):
                        st.add(seg)
                        yield _seg_event(seg)
        for seg in filt.finish():
            st.add(seg)
            yield _seg_event(seg)
        # If the answer cites an amended Article, say so explicitly
        amended = [a for a in articles if a.tinh_trang == "da_sua_doi" and a.dieu_khoan_id in st.cited_ids]
        if amended:
            seg = TextSeg("\n\n" + amended_note(amended))
            st.add(seg)
            yield _seg_event(seg)
        st.trang_thai, st.loai_loi = "xong", None
        st.canh_bao = bool(filt.report.invalid)
        st.ms["soan"] = _ms(t)
        yield "buoc", {"buoc": "soan", "trang_thai": "xong", "ms": st.ms["soan"]}
    except ChainExhausted as exc:
        if exc.all_day_exhausted:
            reset = format_reset_local(next_reset(deps.clock(), deps.quota_tz), deps.display_tz)
            st.trang_thai, st.loai_loi = "het_luot", "het_luot_ngay"
            st.loi = {
                "loai": "het_luot_ngay",
                "thong_bao": (
                    "Đã hết lượt hỏi trong ngày của các model. Lượt sẽ được đặt lại lúc "
                    f"{reset}. Bạn vẫn xem được các Điều luật liên quan bên dưới."
                ),
                "dat_lai_luc": reset,
            }
        elif exc.minute_limited:
            st.trang_thai, st.loai_loi = "loi", "gioi_han_phut"
            st.loi = {
                "loai": "gioi_han_phut",
                "thong_bao": "Đang vượt giới hạn số lượt trong một phút, thử lại sau ít phút.",
                "dat_lai_luc": None,
            }
        else:
            st.trang_thai, st.loai_loi = "loi", "qua_tai"
            st.loi = {
                "loai": "qua_tai",
                "thong_bao": "Các model đang quá tải, thử lại sau ít phút.",
                "dat_lai_luc": None,
            }
        st.ms["soan"] = _ms(t)
        yield "loi", dict(st.loi)
        yield "buoc", {"buoc": "soan", "trang_thai": "loi", "ms": st.ms["soan"]}
    except MidStreamError as exc:
        # The part already sent has been filtered; flush the rest still held in the filter (also filtered)
        if not exc.da_phat:
            for a in exc.attempts:
                if a.ket_qua == "loi_giua_chung":
                    st.attempts.append(_attempt_dict(a))
                    yield _attempt_event(a)
        for seg in filt.finish():
            st.add(seg)
            yield _seg_event(seg)
        st.trang_thai, st.loai_loi = "loi", "loi_giua_chung"
        st.canh_bao = bool(filt.report.invalid)
        st.loi = {
            "loai": "loi_giua_chung",
            "thong_bao": "Model bị gián đoạn khi đang trả lời, câu trả lời bên trên chưa đầy đủ.",
            "dat_lai_luc": None,
        }
        st.ms["soan"] = _ms(t)
        yield "loi", dict(st.loi)
        yield "buoc", {"buoc": "soan", "trang_thai": "loi", "ms": st.ms["soan"]}
    except LLMFatalError:
        st.trang_thai, st.loai_loi = "loi", "cau_hinh"
        st.loi = {
            "loai": "cau_hinh",
            "thong_bao": "Cấu hình LLM sai (key hoặc model), xem log api",
            "dat_lai_luc": None,
        }
        st.ms["soan"] = _ms(t)
        yield "loi", dict(st.loi)
        yield "buoc", {"buoc": "soan", "trang_thai": "loi", "ms": st.ms["soan"]}
