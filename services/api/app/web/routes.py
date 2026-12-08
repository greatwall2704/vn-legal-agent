"""Web routes: `POST /ask` as SSE (Task 7) and the read endpoints (Task 8)."""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import AbstractContextManager, aclosing
from datetime import datetime, timezone
from functools import lru_cache
from typing import Annotated, Protocol
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StringConstraints

from app.ask.pipeline import AskDeps, run_ask
from app.ask.prompts import CANH_BAO_TRICH_DAN, LUU_Y_LUAT_SU
from app.ask.sse import format_sse
from app.config import get_settings
from app.llm.factory import make_analysis_chains, make_chains, make_counter, make_ledger
from app.llm.quota import QuotaCounter
from app.retrieval import db
from app.retrieval.factory import make_retriever
from app.retrieval.types import Retriever
from app.web.history import describe_corpus, group_history
from app.web.normalize import normalize_question
from app.web.store import PgHistoryStore, PgReadStore, load_articles

router = APIRouter()

QueryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class AskRequest(BaseModel):
    cau_hoi: QueryText
    # None: create a new conversation; with an id: add a turn to that conversation
    hoi_thoai_id: uuid.UUID | None = None


@lru_cache(maxsize=1)
def _retriever(dedup_dieu: bool) -> Retriever:
    """Hybrid + rerank + merge-by-Article retriever (D-13), reused across requests."""
    return make_retriever(get_settings(), "hybrid_rerank", dedup_dieu=dedup_dieu)


def get_ask_deps() -> AskDeps:
    """Build the pipeline dependencies from Settings. Tests override this function."""
    s = get_settings()
    rewrite_chain, answer_chain = make_chains(s)
    facts_chain, issues_chain = make_analysis_chains(s)

    def _load(ids: list[str]):
        with db.connect(s) as conn:
            return load_articles(conn, ids)

    return AskDeps(
        retriever=_retriever(s.retrieval_dedup_dieu),
        load_articles=_load,
        rewrite_chain=rewrite_chain,
        answer_chain=answer_chain,
        store=PgHistoryStore(lambda: db.connect(s)),
        threshold=s.ask_refusal_threshold,
        top_k=s.ask_context_top_k,
        linh_vuc=tuple(x.strip() for x in s.ask_linh_vuc.split(",") if x.strip()),
        quota_tz=ZoneInfo(s.llm_quota_timezone),
        display_tz=ZoneInfo(s.app_timezone),
        clock=lambda: datetime.now(timezone.utc),
        poll_interval_s=s.ask_poll_interval_s,
        title_chain=rewrite_chain,  # same light model as the rewrite step (D-22)
        facts_chain=facts_chain,
        issues_chain=issues_chain,
    )


@router.post("/ask")
async def ask(req: AskRequest, request: Request, deps: AskDeps = Depends(get_ask_deps)) -> StreamingResponse:
    if normalize_question(req.cau_hoi) == "":
        raise HTTPException(status_code=422, detail="Câu hỏi trống")
    # Check BEFORE streaming, so that a real 404 can be returned
    hoi_thoai_id = str(req.hoi_thoai_id) if req.hoi_thoai_id is not None else None
    if hoi_thoai_id is not None and not deps.store.conversation_exists(hoi_thoai_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại")

    async def body() -> AsyncIterator[bytes]:
        async with aclosing(run_ask(req.cau_hoi, deps, request.is_disconnected, hoi_thoai_id)) as events:
            async for name, data in events:
                yield format_sse(name, data)

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------------
# Read endpoints (Task 8). Every route is a synchronous `def`: DB queries run in the FastAPI threadpool.
# ---------------------------------------------------------------------------


class ReadStore(Protocol):
    """The read functions of the web page. The real one is `PgReadStore`; the test one is a fake store."""

    def list_hoi_thoai(self, limit: int = 200) -> list: ...

    def get_hoi_thoai(self, hoi_thoai_id: str) -> dict | None:
        """`{"id", "tieu_de", "luot": [...]}` in thu_tu order, or None if there is no such conversation."""

    def delete_hoi_thoai(self, hoi_thoai_id: str) -> int: ...

    def get_article(self, dieu_khoan_id: str) -> dict | None: ...

    def corpus_rows(self) -> list[dict]: ...


def get_read_store() -> ReadStore:
    """Read store backed by Postgres. Tests override this dependency."""
    s = get_settings()
    return PgReadStore(lambda: db.connect(s))


def get_quota_counter() -> QuotaCounter:
    """Quota counter. When `LLM_PROVIDER=fake`, the ledger is in memory (Task 4). Tests override this dependency."""
    s = get_settings()
    return make_counter(s, make_ledger(s))


def _lan_hoi_public(r: dict) -> dict:
    """One question returned through the API. Selects only safe fields, with NO tra_loi_goc."""
    canh_bao = bool(r["canh_bao_trich_dan"])
    return {
        "id": r["id"],
        "tao_luc": r["tao_luc"].isoformat(),
        "trang_thai": r["trang_thai"],
        "loai_loi": r["loai_loi"],
        "canh_bao_trich_dan": canh_bao,
        "canh_bao_text": CANH_BAO_TRICH_DAN if canh_bao else None,
        "tra_loi_doan": r["tra_loi_doan"],
        "luu_y": LUU_Y_LUAT_SU,
        "model_soan": r["model_soan"],
        "chi_tiet": r["chi_tiet"],
    }


def _luot_public(r: dict) -> dict:
    """One turn in a conversation: the turn's safe fields, plus its question and turn number."""
    return {**_lan_hoi_public(r), "cau_hoi": r["cau_hoi"], "thu_tu": r["thu_tu"]}


@router.get("/history")
def lay_lich_su(store: ReadStore = Depends(get_read_store)) -> dict:
    s = get_settings()
    return {"nhom": group_history(store.list_hoi_thoai(), datetime.now(timezone.utc), ZoneInfo(s.app_timezone))}


@router.get("/history/{hoi_thoai_id}")
def lay_muc(hoi_thoai_id: uuid.UUID, store: ReadStore = Depends(get_read_store)) -> dict:
    hoi_thoai = store.get_hoi_thoai(str(hoi_thoai_id))
    if hoi_thoai is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại")
    return {
        "id": hoi_thoai["id"],
        "tieu_de": hoi_thoai["tieu_de"],
        "luot": [_luot_public(r) for r in hoi_thoai["luot"]],
    }


@router.delete("/history/{hoi_thoai_id}")
def xoa_muc(hoi_thoai_id: uuid.UUID, store: ReadStore = Depends(get_read_store)) -> dict:
    n = store.delete_hoi_thoai(str(hoi_thoai_id))
    if n == 0:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại")
    return {"da_xoa": n}


@router.get("/articles/{dieu_khoan_id}")
def lay_dieu(dieu_khoan_id: uuid.UUID, store: ReadStore = Depends(get_read_store)) -> dict:
    art = store.get_article(str(dieu_khoan_id))
    if art is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Điều")
    return art


@router.get("/quota")
def lay_quota(counter: QuotaCounter = Depends(get_quota_counter)) -> dict:
    s = get_settings()
    return counter.summary(s.answer_models(), s.llm_model_light, datetime.now(timezone.utc), ZoneInfo(s.app_timezone))


@router.get("/meta")
def lay_meta(store: ReadStore = Depends(get_read_store)) -> dict:
    s = get_settings()
    return {"mo_ta_du_lieu": describe_corpus(store.corpus_rows()), "cau_hoi_mau": s.sample_questions()}
