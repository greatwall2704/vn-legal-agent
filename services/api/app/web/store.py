"""Save questions (`lan_hoi`) and read Articles (Điều) from Postgres for the /ask pipeline (Task 7).

`PgHistoryStore` opens a separate connection for each call and commits immediately (when the psycopg `with` block exits).
Both methods are synchronous: the pipeline calls them in `finally`, where `await` is not allowed.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.ask.codes import ArticleCtx, clean_effect_note, nfc
from app.ask.conversation import MAX_LUOT_NGU_CANH, LuotTruoc
from app.web.history import HoiThoaiRow, chuan_bi_dieu


@dataclass
class LanHoiFinal:
    """Final state of one question, overwriting the placeholder record."""

    id: str
    trang_thai: str
    loai_loi: str | None
    canh_bao_trich_dan: bool
    tra_loi: str
    tra_loi_doan: list[dict]
    tra_loi_goc: str
    model_soan: str | None
    chi_tiet: dict
    xong_luc: datetime


@dataclass(frozen=True)
class LuotMoi:
    """Result of `create_placeholder`: which conversation the new turn belongs to, and what its turn number is."""

    hoi_thoai_id: str
    thu_tu: int


class HoiThoaiKhongTonTai(LookupError):
    """The referenced conversation does not exist in the DB (it was deleted or the id is wrong)."""


class HistoryStore(Protocol):
    def conversation_exists(self, hoi_thoai_id: str) -> bool:
        """True if the conversation exists in the DB."""

    def create_placeholder(
        self, lan_hoi_id: str, cau_hoi: str, chuan_hoa: str, now: datetime, hoi_thoai_id: str | None
    ) -> LuotMoi:
        """INSERT with trang_thai='loi', loai_loi='gian_doan': if the process dies midway, the record still means what it says.

        `hoi_thoai_id` None creates a new conversation; with an id, the turn is added to that conversation
        (if it is not found → HoiThoaiKhongTonTai).
        """

    def previous_turns(self, hoi_thoai_id: str, before_thu_tu: int, limit: int = MAX_LUOT_NGU_CANH) -> list[LuotTruoc]:
        """The finished turns of the conversation with thu_tu < `before_thu_tu`: the latest `limit` turns, old → new."""

    def finish(self, rec: LanHoiFinal) -> None:
        """UPDATE all result columns and `xong_luc`."""

    def set_title(self, hoi_thoai_id: str, tieu_de: str) -> None:
        """Rename the conversation (the name is set by the model from the first question). Does nothing if the conversation was deleted."""


_SET_TITLE_SQL = "UPDATE hoi_thoai SET tieu_de = %s WHERE id = %s::uuid"

_CONVERSATION_EXISTS_SQL = "SELECT 1 FROM hoi_thoai WHERE id = %s::uuid"

# Lock the conversation row (UPDATE ... RETURNING) so that two concurrent turns do not get the same thu_tu
_TOUCH_CONVERSATION_SQL = "UPDATE hoi_thoai SET cap_nhat_luc = %s WHERE id = %s::uuid RETURNING id"

_CREATE_CONVERSATION_SQL = """
INSERT INTO hoi_thoai (id, tieu_de, tao_luc, cap_nhat_luc) VALUES (%s::uuid, %s, %s, %s)
"""

_NEXT_THU_TU_SQL = "SELECT COALESCE(max(thu_tu), 0) + 1 AS thu_tu FROM lan_hoi WHERE hoi_thoai_id = %s::uuid"

_INSERT_SQL = """
INSERT INTO lan_hoi (id, cau_hoi, cau_hoi_chuan_hoa, tao_luc, trang_thai, loai_loi, hoi_thoai_id, thu_tu)
VALUES (%s::uuid, %s, %s, %s, 'loi', 'gian_doan', %s::uuid, %s)
"""

_PREVIOUS_TURNS_SQL = """
SELECT thu_tu, cau_hoi, chi_tiet->>'cau_hoi_viet_lai' AS cau_hoi_viet_lai, trang_thai, tra_loi
FROM lan_hoi
WHERE hoi_thoai_id = %s::uuid AND xong_luc IS NOT NULL AND thu_tu < %s
ORDER BY thu_tu DESC LIMIT %s
"""

_FINISH_SQL = """
UPDATE lan_hoi SET trang_thai = %s, loai_loi = %s, canh_bao_trich_dan = %s, tra_loi = %s,
       tra_loi_doan = %s, tra_loi_goc = %s, model_soan = %s, chi_tiet = %s, xong_luc = %s
WHERE id = %s::uuid
"""


class PgHistoryStore:
    """Write `lan_hoi` and `hoi_thoai` to Postgres."""

    def __init__(self, connect: Callable[[], AbstractContextManager[psycopg.Connection]]) -> None:
        self._connect = connect

    def conversation_exists(self, hoi_thoai_id: str) -> bool:
        with self._connect() as conn:
            return conn.execute(_CONVERSATION_EXISTS_SQL, (hoi_thoai_id,)).fetchone() is not None

    def create_placeholder(
        self, lan_hoi_id: str, cau_hoi: str, chuan_hoa: str, now: datetime, hoi_thoai_id: str | None = None
    ) -> LuotMoi:
        """Create the placeholder turn. Every operation runs in one transaction (a savepoint if the connection is already in a transaction)."""
        cau_hoi = nfc(cau_hoi)
        with self._connect() as conn, conn.transaction():
            if hoi_thoai_id is None:
                hid = str(uuid4())
                conn.execute(_CREATE_CONVERSATION_SQL, (hid, cau_hoi, now, now))
            else:
                if conn.execute(_TOUCH_CONVERSATION_SQL, (now, hoi_thoai_id)).fetchone() is None:
                    raise HoiThoaiKhongTonTai(hoi_thoai_id)
                hid = hoi_thoai_id
            thu_tu = int(conn.execute(_NEXT_THU_TU_SQL, (hid,)).fetchone()["thu_tu"])
            conn.execute(_INSERT_SQL, (lan_hoi_id, cau_hoi, nfc(chuan_hoa), now, hid, thu_tu))
        return LuotMoi(hoi_thoai_id=hid, thu_tu=thu_tu)

    def previous_turns(self, hoi_thoai_id: str, before_thu_tu: int, limit: int = MAX_LUOT_NGU_CANH) -> list[LuotTruoc]:
        with self._connect() as conn:
            rows = conn.execute(_PREVIOUS_TURNS_SQL, (hoi_thoai_id, before_thu_tu, limit)).fetchall()
        return [
            LuotTruoc(
                thu_tu=int(r["thu_tu"]),
                cau_hoi=nfc(r["cau_hoi"]),
                cau_hoi_viet_lai=nfc(r["cau_hoi_viet_lai"]) if r["cau_hoi_viet_lai"] else None,
                trang_thai=r["trang_thai"],
                tra_loi=nfc(r["tra_loi"] or ""),
            )
            for r in reversed(rows)
        ]

    def finish(self, rec: LanHoiFinal) -> None:
        with self._connect() as conn:
            conn.execute(
                _FINISH_SQL,
                (
                    rec.trang_thai, rec.loai_loi, rec.canh_bao_trich_dan, rec.tra_loi,
                    Jsonb(rec.tra_loi_doan), rec.tra_loi_goc, rec.model_soan, Jsonb(rec.chi_tiet),
                    rec.xong_luc, rec.id,
                ),
            )

    def set_title(self, hoi_thoai_id: str, tieu_de: str) -> None:
        with self._connect() as conn:
            conn.execute(_SET_TITLE_SQL, (nfc(tieu_de), hoi_thoai_id))


_ARTICLES_SQL = """
SELECT d.id::text AS dieu_khoan_id, v.so_hieu, v.ten_ngan, d.dieu_so, d.dieu_tieu_de, d.noi_dung,
       d.cau_truc, d.tinh_trang, d.ghi_chu_hieu_luc, d.trich_dan, v.nguon_url
FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id
WHERE d.id = ANY(%s::uuid[])
"""


def load_articles(conn: psycopg.Connection, ids: list[str]) -> list[ArticleCtx]:
    """Read the Articles in the order of `ids` (duplicate ids and ids not in the DB are dropped)."""
    if not ids:
        return []
    rows = {r["dieu_khoan_id"]: r for r in conn.execute(_ARTICLES_SQL, (list(dict.fromkeys(ids)),)).fetchall()}
    out: list[ArticleCtx] = []
    for i in dict.fromkeys(ids):
        r = rows.get(i)
        if r is None:
            continue
        out.append(
            ArticleCtx(
                dieu_khoan_id=r["dieu_khoan_id"],
                so_hieu=nfc(r["so_hieu"] or ""),
                ten_ngan=nfc(r["ten_ngan"] or ""),
                dieu_so=nfc(r["dieu_so"]),
                tieu_de=nfc(r["dieu_tieu_de"] or ""),
                noi_dung=nfc(r["noi_dung"]),
                cau_truc=r["cau_truc"],
                tinh_trang=r["tinh_trang"],
                ghi_chu_hieu_luc=r["ghi_chu_hieu_luc"],
                trich_dan=nfc(r["trich_dan"]),
                nguon_url=r["nguon_url"],
            )
        )
    return out


# ---------------------------------------------------------------------------
# Read functions for the web page (Task 8)
# ---------------------------------------------------------------------------

_LIST_HOI_THOAI_SQL = """
SELECT h.id::text AS id, h.tieu_de, count(l.id) AS so_luot, h.cap_nhat_luc,
       (array_agg(l.trang_thai ORDER BY l.thu_tu DESC))[1] AS trang_thai,
       COALESCE(bool_or(l.xong_luc IS NULL AND l.tao_luc > now() - interval '10 minutes'), false) AS dang_chay
FROM hoi_thoai h JOIN lan_hoi l ON l.hoi_thoai_id = h.id
GROUP BY h.id
ORDER BY h.cap_nhat_luc DESC LIMIT %s
"""

_HOI_THOAI_HEAD_SQL = "SELECT id::text AS id, tieu_de FROM hoi_thoai WHERE id = %s::uuid"

# Do not select tra_loi_goc: the verbatim text with N… codes is stored in the DB only and never returned through the API
_GET_LUOT_SQL = """
SELECT id::text AS id, thu_tu, cau_hoi, tao_luc, trang_thai, loai_loi, canh_bao_trich_dan,
       tra_loi_doan, model_soan, chi_tiet
FROM lan_hoi
WHERE hoi_thoai_id = %s::uuid
ORDER BY thu_tu ASC
"""

_DELETE_HOI_THOAI_SQL = "DELETE FROM hoi_thoai WHERE id = %s::uuid"

_ARTICLE_DETAIL_SQL = """
SELECT d.id::text AS dieu_khoan_id, d.trich_dan AS nhan,
       COALESCE(v.ten, v.ten_ngan, '') AS ten_van_ban, v.so_hieu,
       d.dieu_so, d.dieu_tieu_de AS tieu_de, d.noi_dung, d.cau_truc,
       d.tinh_trang, d.ghi_chu_hieu_luc, v.tinh_trang AS tinh_trang_van_ban, v.nguon_url
FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id
WHERE d.id = %s::uuid
"""

_CORPUS_SQL = """
SELECT ten_ngan, so_hieu, loai FROM van_ban WHERE trong_pham_vi ORDER BY id
"""

_TAIL_SQL = """
SELECT tao_luc, trang_thai, loai_loi, canh_bao_trich_dan, cau_hoi,
       hoi_thoai_id::text AS hoi_thoai_id, thu_tu
FROM lan_hoi ORDER BY tao_luc DESC LIMIT %s
"""


def list_hoi_thoai(conn: psycopg.Connection, limit: int = 200) -> list[HoiThoaiRow]:
    """One row per conversation, most recently updated first."""
    rows = conn.execute(_LIST_HOI_THOAI_SQL, (limit,)).fetchall()
    return [
        HoiThoaiRow(
            id=r["id"],
            tieu_de=nfc(r["tieu_de"]),
            so_luot=int(r["so_luot"]),
            cap_nhat_luc=r["cap_nhat_luc"],
            trang_thai=r["trang_thai"],
            dang_chay=bool(r["dang_chay"]),
        )
        for r in rows
    ]


def get_hoi_thoai(conn: psycopg.Connection, hoi_thoai_id: str) -> dict | None:
    """Conversation with its turns in ascending `thu_tu`. None if there is no such conversation."""
    head = conn.execute(_HOI_THOAI_HEAD_SQL, (hoi_thoai_id,)).fetchone()
    if head is None:
        return None
    luot = [dict(r) for r in conn.execute(_GET_LUOT_SQL, (hoi_thoai_id,)).fetchall()]
    return {"id": head["id"], "tieu_de": nfc(head["tieu_de"]), "luot": luot}


def delete_hoi_thoai(conn: psycopg.Connection, hoi_thoai_id: str) -> int:
    """Delete the whole conversation (its turns are deleted by CASCADE). LLM logs are not deleted (ON DELETE SET NULL), so the quota does not change."""
    return conn.execute(_DELETE_HOI_THOAI_SQL, (hoi_thoai_id,)).rowcount


def get_article(conn: psycopg.Connection, dieu_khoan_id: str) -> dict | None:
    """The verbatim text of one Article, with its legal-effect status and vbpl link. None if not found."""
    row = conn.execute(_ARTICLE_DETAIL_SQL, (dieu_khoan_id,)).fetchone()
    if row is None:
        return None
    row = dict(row)
    row["nhan"] = nfc(row["nhan"])
    row["noi_dung"] = nfc(row["noi_dung"])
    row["ghi_chu_hieu_luc"] = clean_effect_note(row["ghi_chu_hieu_luc"])
    return chuan_bi_dieu(row)


def corpus_rows(conn: psycopg.Connection) -> list[dict]:
    """The documents in scope, used to build the data description sentence (`describe_corpus`)."""
    return [dict(r) for r in conn.execute(_CORPUS_SQL).fetchall()]


_UNTITLED_SQL = """
SELECT h.id::text AS id, l.cau_hoi
FROM hoi_thoai h JOIN lan_hoi l ON l.hoi_thoai_id = h.id AND l.thu_tu = 1
WHERE h.tieu_de = l.cau_hoi
ORDER BY h.tao_luc
"""


def untitled_conversations(conn: psycopg.Connection) -> list[dict]:
    """Conversations that still use their first question verbatim as the name (not yet named by the model), for the `dat-ten-cuoc` command."""
    return [{"id": r["id"], "cau_hoi": nfc(r["cau_hoi"])} for r in conn.execute(_UNTITLED_SQL).fetchall()]


def tail_lan_hoi(conn: psycopg.Connection, n: int) -> list[dict]:
    """The `n` most recent questions, used by the CLI command `history-tail`."""
    return [dict(r) for r in conn.execute(_TAIL_SQL, (n,)).fetchall()]


class PgReadStore:
    """Wraps the read functions above; each call opens its own connection (routes use it through a dependency)."""

    def __init__(self, connect: Callable[[], AbstractContextManager[psycopg.Connection]]) -> None:
        self._connect = connect

    def list_hoi_thoai(self, limit: int = 200) -> list[HoiThoaiRow]:
        with self._connect() as conn:
            return list_hoi_thoai(conn, limit)

    def get_hoi_thoai(self, hoi_thoai_id: str) -> dict | None:
        with self._connect() as conn:
            return get_hoi_thoai(conn, hoi_thoai_id)

    def delete_hoi_thoai(self, hoi_thoai_id: str) -> int:
        with self._connect() as conn:
            return delete_hoi_thoai(conn, hoi_thoai_id)

    def get_article(self, dieu_khoan_id: str) -> dict | None:
        with self._connect() as conn:
            return get_article(conn, dieu_khoan_id)

    def corpus_rows(self) -> list[dict]:
        with self._connect() as conn:
            return corpus_rows(conn)
