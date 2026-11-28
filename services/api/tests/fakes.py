"""Fakes for unit tests (no real server needed).

The classes here are only used in tests. The fake provider that runs inside the app (e2e) is in `app/llm/fake.py`.
`InMemoryLedger` was moved to `app/llm/ledger_memory.py` (Task 4) so fake mode can use it,
and is re-exported here so older tests can still import from `tests.fakes`.
"""
from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime

from app.ask.codes import ArticleCtx
from app.ask.conversation import MAX_LUOT_NGU_CANH, LuotTruoc
from app.llm.ledger_memory import InMemoryLedger
from app.retrieval.types import Chunk, Filters
from app.web.store import HoiThoaiKhongTonTai, LanHoiFinal, LuotMoi
from app.llm.types import (
    LLMError,
    LLMOverloaded,
    LLMRateLimited,
    LLMResult,
    LLMTransientError,
    Message,
)

__all__ = [
    "D8",
    "D8_CAU_TRUC",
    "FakeLLMProvider",
    "FakeRetriever",
    "MemoryHistoryStore",
    "InMemoryLedger",
    "Script",
    "overloaded",
    "rate_limited",
]


@dataclass
class Script:
    """Script for one model call.

    - `tokens`: the text pieces to emit, in order.
    - `error_before`: raise the error right when the stream opens or generate is called.
    - `error_after`: emit N tokens, then raise `LLMTransientError` (a mid-stream error).
    """

    tokens: list[str] = field(default_factory=list)
    error_before: LLMError | None = None
    error_after: int | None = None


class FakeLLMProvider:
    """Fake provider that satisfies `LLMProvider`. Each model has a queue of scripts; each call takes one script."""

    name = "fake"

    def __init__(self, scripts: dict[str, list[Script]]) -> None:
        self._scripts = {model: list(queue) for model, queue in scripts.items()}
        self.calls: list[tuple[str, str]] = []
        # (model, system, messages) of each call, so tests can check the prompt
        self.requests: list[tuple[str, str | None, list[Message]]] = []

    def _next(self, model: str) -> Script:
        queue = self._scripts.get(model)
        if not queue:
            raise AssertionError(f"Hết kịch bản cho model {model}")
        return queue.pop(0)

    async def stream(
        self,
        model: str,
        messages: list[Message],
        *,
        system: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        self.calls.append((model, "stream"))
        self.requests.append((model, system, list(messages)))
        script = self._next(model)
        if script.error_before is not None:
            raise script.error_before
        for i, tok in enumerate(script.tokens):
            if script.error_after is not None and i >= script.error_after:
                raise LLMTransientError("giua_chung")
            yield tok
        if script.error_after is not None:
            raise LLMTransientError("giua_chung")

    async def generate(
        self,
        model: str,
        messages: list[Message],
        *,
        system: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> LLMResult:
        self.calls.append((model, "generate"))
        self.requests.append((model, system, list(messages)))
        script = self._next(model)
        if script.error_before is not None:
            raise script.error_before
        return LLMResult(text="".join(script.tokens), model=model)


def overloaded() -> LLMOverloaded:
    return LLMOverloaded("overloaded", status=503)


def rate_limited(kind: str) -> LLMRateLimited:
    """`kind` is "phut", "ngay" or "khong_ro"."""
    return LLMRateLimited(f"rate_limited:{kind}", kind=kind, status=429)  # type: ignore[arg-type]


# Điều (Article) 8 of Luật HN&GĐ (Law on Marriage and Family) 2014, shared by the code-table and citation-filter tests.
D8_CAU_TRUC = {
    "mo_dau": [],
    "khoan": [
        {
            "so": "1",
            "prov_id": "faf565ee-df57-11f0-9461-6d72f9c86319",
            "noi_dung": (
                "1. Nam, nữ kết hôn với nhau phải tuân theo các điều kiện sau đây:\n"
                "a) Nam từ đủ 20 tuổi trở lên, nữ từ đủ 18 tuổi trở lên;\n"
                "b) Việc kết hôn do nam và nữ tự nguyện quyết định;\n"
                "c) Không bị mất năng lực hành vi dân sự;\n"
                "d) Việc kết hôn không thuộc một trong các trường hợp cấm kết hôn theo quy định tại "
                "các điểm a, b, c và d khoản 2 Điều 5 của Luật này."
            ),
            "diem": [
                {"so": "a", "noi_dung": "a) Nam từ đủ 20 tuổi trở lên, nữ từ đủ 18 tuổi trở lên;"},
                {"so": "b", "noi_dung": "b) Việc kết hôn do nam và nữ tự nguyện quyết định;"},
                {"so": "c", "noi_dung": "c) Không bị mất năng lực hành vi dân sự;"},
                {
                    "so": "d",
                    "noi_dung": (
                        "d) Việc kết hôn không thuộc một trong các trường hợp cấm kết hôn theo quy định tại "
                        "các điểm a, b, c và d khoản 2 Điều 5 của Luật này."
                    ),
                },
            ],
        },
        {
            "so": "2",
            "prov_id": "faf56620-df57-11f0-be97-056dee66b9d4",
            "noi_dung": "2. Nhà nước không thừa nhận hôn nhân giữa những người cùng giới tính.",
            "diem": [],
        },
    ],
}

D8 = ArticleCtx(
    dieu_khoan_id="id-d8",
    so_hieu="52/2014/QH13",
    ten_ngan="Luật Hôn nhân và gia đình 2014",
    dieu_so="8",
    tieu_de="Điều kiện kết hôn",
    noi_dung=(
        "Điều 8. Điều kiện kết hôn\n"
        + "\n".join(
            [
                D8_CAU_TRUC["khoan"][0]["noi_dung"],
                D8_CAU_TRUC["khoan"][1]["noi_dung"],
            ]
        )
    ),
    cau_truc=D8_CAU_TRUC,
    tinh_trang="con_hieu_luc",
    ghi_chu_hieu_luc=None,
    trich_dan="Điều 8 Luật Hôn nhân và gia đình 2014",
    nguon_url=None,
)


class FakeRetriever:
    """Fake retriever: returns the preset `chunks` and records the queries. `delay_s` blocks the thread (simulates slow embedding)."""

    def __init__(self, chunks: list[Chunk], delay_s: float = 0, error: Exception | None = None) -> None:
        self.chunks = chunks
        self.delay_s = delay_s
        self.error = error
        self.calls: list[str] = []

    def search(self, query: str, filters: Filters, k: int) -> list[Chunk]:
        self.calls.append(query)
        if self.delay_s:
            time.sleep(self.delay_s)
        if self.error is not None:
            raise self.error
        return list(self.chunks)[:k]


class MemoryHistoryStore:
    """In-memory history store that implements the full `HistoryStore` interface.

    - `created`, `finished`, `order`: record the order of `create`/`finish` calls as before (the pipeline tests rely on this).
    - `conversations`: conversation id → title. `cap_nhat_luc`: conversation id → last-updated time.
    - `turns`: conversation id → completed turns, oldest first. Tests may preload it; `finish` also appends turns here.
    """

    def __init__(self) -> None:
        self.created: list[tuple[str, str, str]] = []
        self.finished: list[LanHoiFinal] = []
        self.order: list[str] = []
        self.conversations: dict[str, str] = {}
        self.cap_nhat_luc: dict[str, datetime] = {}
        self.turns: dict[str, list[LuotTruoc]] = {}
        # lan_hoi_id → (conversation id, thu_tu, question) of turns still waiting to be completed
        self._placeholders: dict[str, tuple[str, int, str]] = {}
        # conversation id → largest thu_tu already assigned
        self._da_cap: dict[str, int] = {}

    def conversation_exists(self, hoi_thoai_id: str) -> bool:
        return hoi_thoai_id in self.conversations

    def create_placeholder(
        self, lan_hoi_id: str, cau_hoi: str, chuan_hoa: str, now: datetime, hoi_thoai_id: str | None = None
    ) -> LuotMoi:
        self.created.append((lan_hoi_id, cau_hoi, chuan_hoa))
        self.order.append("create")
        if hoi_thoai_id is None:
            hid = str(uuid.uuid4())
            self.conversations[hid] = cau_hoi
        else:
            if hoi_thoai_id not in self.conversations:
                raise HoiThoaiKhongTonTai(hoi_thoai_id)
            hid = hoi_thoai_id
        self.cap_nhat_luc[hid] = now
        da_co = max([t.thu_tu for t in self.turns.get(hid, [])] + [self._da_cap.get(hid, 0)])
        thu_tu = da_co + 1
        self._da_cap[hid] = thu_tu
        self._placeholders[lan_hoi_id] = (hid, thu_tu, cau_hoi)
        return LuotMoi(hoi_thoai_id=hid, thu_tu=thu_tu)

    def previous_turns(self, hoi_thoai_id: str, before_thu_tu: int, limit: int = MAX_LUOT_NGU_CANH) -> list[LuotTruoc]:
        cu = [t for t in self.turns.get(hoi_thoai_id, []) if t.thu_tu < before_thu_tu]
        cu.sort(key=lambda t: t.thu_tu)
        return cu[-limit:] if limit > 0 else []

    def set_title(self, hoi_thoai_id: str, tieu_de: str) -> None:
        if hoi_thoai_id in self.conversations:
            self.conversations[hoi_thoai_id] = tieu_de

    def finish(self, rec: LanHoiFinal) -> None:
        self.finished.append(rec)
        self.order.append("finish")
        dang_cho = self._placeholders.pop(rec.id, None)
        if dang_cho is not None:
            hid, thu_tu, cau_hoi = dang_cho
            viet_lai = rec.chi_tiet.get("cau_hoi_viet_lai") or None
            self.turns.setdefault(hid, []).append(
                LuotTruoc(
                    thu_tu=thu_tu, cau_hoi=cau_hoi, cau_hoi_viet_lai=viet_lai,
                    trang_thai=rec.trang_thai, tra_loi=rec.tra_loi,
                )
            )
