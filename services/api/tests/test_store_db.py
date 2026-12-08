"""Tests the history and conversation store and reading Điều (Article) entries against a real Postgres (Task 7, Task 3 conversation). Runs in a rolled-back transaction.

Run: docker compose run --rm -v "${PWD}/services/api:/app" api pytest -q -m db tests/test_store_db.py
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.ask.conversation import LuotTruoc
from app.web.store import (
    HoiThoaiKhongTonTai,
    LanHoiFinal,
    LuotMoi,
    PgHistoryStore,
    corpus_rows,
    delete_hoi_thoai,
    get_article,
    get_hoi_thoai,
    list_hoi_thoai,
    load_articles,
    untitled_conversations,
)
from tests.conftest import Borrowed

pytestmark = pytest.mark.db

NOW = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)


def _store(db_conn) -> PgHistoryStore:
    return PgHistoryStore(lambda: Borrowed(db_conn))


def _finish(store: PgHistoryStore, lid: str, xong_luc: datetime, trang_thai: str = "xong",
            tra_loi: str = "Nam đủ 20 tuổi.", chi_tiet: dict | None = None) -> None:
    store.finish(
        LanHoiFinal(
            id=lid, trang_thai=trang_thai, loai_loi=None, canh_bao_trich_dan=False,
            tra_loi=tra_loi, tra_loi_doan=[{"loai": "chu", "text": tra_loi}],
            tra_loi_goc=f"{tra_loi} [N1].", model_soan="gemini-4-hydrogen",
            chi_tiet=chi_tiet if chi_tiet is not None else {"nguong": -4.0},
            xong_luc=xong_luc,
        )
    )


def test_placeholder_then_finish(db_conn) -> None:
    store = _store(db_conn)
    lid = str(uuid.uuid4())
    moi = store.create_placeholder(lid, "Nam mấy tuổi kết hôn?", "nam mấy tuổi kết hôn", NOW, None)
    row = db_conn.execute("SELECT * FROM lan_hoi WHERE id = %s::uuid", (lid,)).fetchone()
    assert row["trang_thai"] == "loi" and row["loai_loi"] == "gian_doan"
    assert row["xong_luc"] is None
    assert str(row["hoi_thoai_id"]) == moi.hoi_thoai_id and row["thu_tu"] == 1

    store.finish(
        LanHoiFinal(
            id=lid, trang_thai="xong", loai_loi=None, canh_bao_trich_dan=False,
            tra_loi="Nam đủ 20 tuổi.", tra_loi_doan=[{"loai": "chu", "text": "Nam đủ 20 tuổi."}],
            tra_loi_goc="Nam đủ 20 tuổi [N1].", model_soan="gemini-4-hydrogen",
            chi_tiet={"nguong": -4.0}, xong_luc=NOW,
        )
    )
    row = db_conn.execute("SELECT * FROM lan_hoi WHERE id = %s::uuid", (lid,)).fetchone()
    assert row["trang_thai"] == "xong" and row["loai_loi"] is None
    assert row["tra_loi_doan"] == [{"loai": "chu", "text": "Nam đủ 20 tuổi."}]
    assert row["chi_tiet"] == {"nguong": -4.0}
    assert row["xong_luc"] is not None


def test_placeholder_new_conversation(db_conn) -> None:
    store = _store(db_conn)
    moi = store.create_placeholder(str(uuid.uuid4()), "Câu hỏi đầu?", "cau hoi dau", NOW, None)
    assert isinstance(moi, LuotMoi)
    assert moi.thu_tu == 1
    row = db_conn.execute("SELECT tieu_de FROM hoi_thoai WHERE id = %s::uuid", (moi.hoi_thoai_id,)).fetchone()
    assert row["tieu_de"] == "Câu hỏi đầu?"


def test_set_title_and_untitled(db_conn) -> None:
    store = _store(db_conn)
    hid = store.create_placeholder(str(uuid.uuid4()), "Câu hỏi đầu?", "cau hoi dau", NOW, None).hoi_thoai_id
    assert {"id": hid, "cau_hoi": "Câu hỏi đầu?"} in untitled_conversations(db_conn)
    store.set_title(hid, "Tên ngắn")
    row = db_conn.execute("SELECT tieu_de FROM hoi_thoai WHERE id = %s::uuid", (hid,)).fetchone()
    assert row["tieu_de"] == "Tên ngắn"
    assert all(r["id"] != hid for r in untitled_conversations(db_conn))
    store.set_title(str(uuid.uuid4()), "Cuộc không tồn tại")  # no error


def test_placeholder_thu_tu_increments(db_conn) -> None:
    store = _store(db_conn)
    hid = store.create_placeholder(str(uuid.uuid4()), "Q1?", "q1", NOW, None).hoi_thoai_id
    thu = [store.create_placeholder(str(uuid.uuid4()), f"Q{i}?", f"q{i}", NOW + timedelta(minutes=i - 1), hid)
           for i in (2, 3)]
    assert [m.thu_tu for m in thu] == [2, 3]
    assert all(m.hoi_thoai_id == hid for m in thu)
    cap_nhat = db_conn.execute("SELECT cap_nhat_luc FROM hoi_thoai WHERE id = %s::uuid", (hid,)).fetchone()
    assert cap_nhat["cap_nhat_luc"] == NOW + timedelta(minutes=2)


def test_placeholder_unknown_conversation_raises(db_conn) -> None:
    store = _store(db_conn)
    lid = str(uuid.uuid4())
    with pytest.raises(HoiThoaiKhongTonTai):
        store.create_placeholder(lid, "Q?", "q", NOW, str(uuid.uuid4()))
    row = db_conn.execute("SELECT count(*) AS n FROM lan_hoi WHERE id = %s::uuid", (lid,)).fetchone()
    assert row["n"] == 0


def test_previous_turns_skip_unfinished(db_conn) -> None:
    store = _store(db_conn)
    lids: list[str] = []
    hid = None
    for i in range(1, 6):
        lid = str(uuid.uuid4())
        moi = store.create_placeholder(lid, f"Câu {i}?", f"cau {i}", NOW + timedelta(minutes=i), hid)
        hid = moi.hoi_thoai_id
        lids.append(lid)
    for i in (1, 2, 4, 5):  # turn 3 keeps its unfinished state
        _finish(store, lids[i - 1], NOW + timedelta(minutes=i),
                tra_loi=f"Trả lời {i}.", chi_tiet={"cau_hoi_viet_lai": f"Viết lại {i}?"})

    turns = store.previous_turns(hid, 6)
    assert [t.thu_tu for t in turns] == [2, 4, 5]
    assert all(isinstance(t, LuotTruoc) for t in turns)
    assert [t.cau_hoi_viet_lai for t in turns] == ["Viết lại 2?", "Viết lại 4?", "Viết lại 5?"]
    assert turns[0].tra_loi == "Trả lời 2."
    assert all(t.trang_thai == "xong" for t in turns)


def test_previous_turns_none(db_conn) -> None:
    store = _store(db_conn)
    hid = store.create_placeholder(str(uuid.uuid4()), "Q?", "q", NOW, None).hoi_thoai_id
    assert store.previous_turns(hid, 1) == []


def test_finish_after_conversation_deleted(db_conn) -> None:
    store = _store(db_conn)
    lid = str(uuid.uuid4())
    hid = store.create_placeholder(lid, "Q?", "q", NOW, None).hoi_thoai_id
    assert delete_hoi_thoai(db_conn, hid) == 1
    _finish(store, lid, NOW)  # raises no error and creates no new rows
    row = db_conn.execute("SELECT count(*) AS n FROM lan_hoi WHERE id = %s::uuid", (lid,)).fetchone()
    assert row["n"] == 0


def test_list_get_delete_hoi_thoai(db_conn) -> None:
    store = _store(db_conn)
    t0 = NOW - timedelta(days=2)
    # Conversation A: two turns, the last one has status 'khong_can_cu'
    a1 = str(uuid.uuid4())
    ha = store.create_placeholder(a1, "Câu A?", f"kiem thu a {uuid.uuid4()}", t0, None).hoi_thoai_id
    _finish(store, a1, t0 + timedelta(minutes=1))
    a2 = str(uuid.uuid4())
    store.create_placeholder(a2, "Câu A nối tiếp?", "kiem thu a noi tiep", t0 + timedelta(hours=1), ha)
    _finish(store, a2, t0 + timedelta(hours=1, minutes=1), trang_thai="khong_can_cu")
    # Conversation B is newer than A
    hb = store.create_placeholder(str(uuid.uuid4()), "Câu B", f"kiem thu b {uuid.uuid4()}",
                                  t0 + timedelta(hours=3), None).hoi_thoai_id

    ds = [r for r in list_hoi_thoai(db_conn, limit=10000) if r.id in {ha, hb}]
    assert [r.id for r in ds] == [hb, ha]  # most recently updated first
    by_id = {r.id: r for r in ds}
    assert by_id[ha].so_luot == 2 and by_id[hb].so_luot == 1
    assert by_id[ha].tieu_de == "Câu A?"
    assert by_id[ha].trang_thai == "khong_can_cu"  # status of the last turn

    detail = get_hoi_thoai(db_conn, ha)
    assert detail is not None
    assert detail["id"] == ha and detail["tieu_de"] == "Câu A?"
    assert [r["thu_tu"] for r in detail["luot"]] == [1, 2]  # in ascending thu_tu order
    assert all("tra_loi_goc" not in r for r in detail["luot"])

    assert delete_hoi_thoai(db_conn, ha) == 1
    assert get_hoi_thoai(db_conn, ha) is None
    assert delete_hoi_thoai(db_conn, hb) == 1


def test_delete_keeps_ledger_rows(db_conn) -> None:
    """Deleting a conversation must not delete the LLM call log (ON DELETE SET NULL), so the quota does not decrease."""
    store = _store(db_conn)
    lid = str(uuid.uuid4())
    hid = store.create_placeholder(lid, "Câu C?", f"kiem thu {uuid.uuid4()}", NOW, None).hoi_thoai_id
    ledger_id = db_conn.execute(
        "INSERT INTO nhat_ky_goi_llm (provider, model, buoc, nguon, lan_hoi_id, bat_dau_luc, ngay_quota, ket_qua) "
        "VALUES ('gemini', 'gemini-4-hydrogen', 'soan', 'web', %s::uuid, %s, %s, 'thanh_cong') RETURNING id",
        (lid, NOW, date(2026, 11, 28)),
    ).fetchone()["id"]
    assert delete_hoi_thoai(db_conn, hid) == 1
    row = db_conn.execute("SELECT lan_hoi_id FROM nhat_ky_goi_llm WHERE id = %s", (ledger_id,)).fetchone()
    assert row is not None and row["lan_hoi_id"] is None


def test_load_articles_real_data(db_conn) -> None:
    row = db_conn.execute(
        "SELECT d.id::text AS id FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id "
        "WHERE v.so_hieu = '52/2014/QH13' AND d.dieu_so = '8'"
    ).fetchone()
    assert row is not None
    arts = load_articles(db_conn, [row["id"], str(uuid.uuid4())])
    assert len(arts) == 1
    assert len(arts[0].cau_truc["khoan"]) == 2
    assert arts[0].ten_ngan == "Luật Hôn nhân và gia đình 2014"


def test_article_and_corpus_real_data(db_conn) -> None:
    row = db_conn.execute(
        "SELECT d.id::text AS id FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id "
        "WHERE v.so_hieu = '52/2014/QH13' AND d.dieu_so = '8'"
    ).fetchone()
    art = get_article(db_conn, row["id"])
    assert art is not None
    assert art["link_vbpl"].startswith("https://vbpl.vn/")
    assert art["tinh_trang_hien_thi"] == "Còn hiệu lực"
    assert get_article(db_conn, str(uuid.uuid4())) is None
    # The amendment note reaches the viewer without internal bookkeeping text
    d123 = db_conn.execute(
        "SELECT d.id::text AS id FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id "
        "WHERE v.so_hieu = '52/2014/QH13' AND d.dieu_so = '123'"
    ).fetchone()
    ghi_chu = get_article(db_conn, d123["id"])["ghi_chu_hieu_luc"]
    assert ghi_chu.startswith("Khoản 3: thay 'TAND cấp huyện' bằng 'TAND khu vực'")
    assert "vbpl" not in ghi_chu and "Chủ dự án" not in ghi_chu
    rows = corpus_rows(db_conn)
    assert len(rows) == 7
    assert {"ten_ngan", "so_hieu", "loai"} <= set(rows[0])
