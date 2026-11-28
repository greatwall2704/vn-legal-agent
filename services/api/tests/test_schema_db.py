"""Schema constraints for the lan_hoi, hoi_thoai and nhat_ky_goi_llm tables (migrations 0002, 0003).

Run: docker compose exec api pytest -q -m db tests/test_schema_db.py
"""
from __future__ import annotations

import psycopg
import pytest

pytestmark = pytest.mark.db


def _tao_hoi_thoai(db_conn: psycopg.Connection) -> str:
    """Creates a conversation and returns its id, so lan_hoi has a valid hoi_thoai_id."""
    return db_conn.execute(
        "INSERT INTO hoi_thoai (id, tieu_de) VALUES (gen_random_uuid(), 't') RETURNING id"
    ).fetchone()["id"]


def test_lan_hoi_rejects_unknown_status(db_conn: psycopg.Connection) -> None:
    hid = _tao_hoi_thoai(db_conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        with db_conn.transaction():
            db_conn.execute(
                "INSERT INTO lan_hoi (id, cau_hoi, cau_hoi_chuan_hoa, trang_thai, hoi_thoai_id, thu_tu) "
                "VALUES (gen_random_uuid(), 'a', 'a', 'dang_chay', %s, 1)",
                (hid,),
            )


def test_lan_hoi_rejects_empty_normalized(db_conn: psycopg.Connection) -> None:
    hid = _tao_hoi_thoai(db_conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        with db_conn.transaction():
            db_conn.execute(
                "INSERT INTO lan_hoi (id, cau_hoi, cau_hoi_chuan_hoa, trang_thai, hoi_thoai_id, thu_tu) "
                "VALUES (gen_random_uuid(), 'a', '', 'xong', %s, 1)",
                (hid,),
            )


def test_ledger_rejects_unknown_result(db_conn: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        with db_conn.transaction():
            db_conn.execute(
                "INSERT INTO nhat_ky_goi_llm (provider, model, buoc, nguon, bat_dau_luc, "
                "ngay_quota, ket_qua) "
                "VALUES ('gemini', 'test-model', 'soan', 'web', now(), current_date, 'abc')"
            )


def test_delete_lan_hoi_keeps_ledger_row(db_conn: psycopg.Connection) -> None:
    hid = _tao_hoi_thoai(db_conn)
    lid = db_conn.execute(
        "INSERT INTO lan_hoi (id, cau_hoi, cau_hoi_chuan_hoa, trang_thai, hoi_thoai_id, thu_tu) "
        "VALUES (gen_random_uuid(), 'q', 'q', 'xong', %s, 1) RETURNING id",
        (hid,),
    ).fetchone()["id"]
    nid = db_conn.execute(
        "INSERT INTO nhat_ky_goi_llm (provider, model, buoc, nguon, lan_hoi_id, bat_dau_luc, ngay_quota) "
        "VALUES ('gemini', 'test-model', 'soan', 'web', %s, now(), current_date) RETURNING id",
        (lid,),
    ).fetchone()["id"]
    db_conn.execute("DELETE FROM lan_hoi WHERE id = %s", (lid,))
    row = db_conn.execute(
        "SELECT lan_hoi_id FROM nhat_ky_goi_llm WHERE id = %s", (nid,)
    ).fetchone()
    assert row is not None and row["lan_hoi_id"] is None


def test_lan_hoi_requires_conversation(db_conn: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.NotNullViolation):
        with db_conn.transaction():
            db_conn.execute(
                "INSERT INTO lan_hoi (id, cau_hoi, cau_hoi_chuan_hoa, trang_thai, thu_tu) "
                "VALUES (gen_random_uuid(), 'a', 'a', 'xong', 1)"
            )


def test_thu_tu_unique_per_conversation(db_conn: psycopg.Connection) -> None:
    hid = _tao_hoi_thoai(db_conn)
    with pytest.raises(psycopg.errors.UniqueViolation):
        with db_conn.transaction():
            for _ in range(2):
                db_conn.execute(
                    "INSERT INTO lan_hoi (id, cau_hoi, cau_hoi_chuan_hoa, trang_thai, hoi_thoai_id, thu_tu) "
                    "VALUES (gen_random_uuid(), 'a', 'a', 'xong', %s, 1)",
                    (hid,),
                )


def test_delete_conversation_cascades_turns_keeps_ledger(db_conn: psycopg.Connection) -> None:
    hid = _tao_hoi_thoai(db_conn)
    lid = db_conn.execute(
        "INSERT INTO lan_hoi (id, cau_hoi, cau_hoi_chuan_hoa, trang_thai, hoi_thoai_id, thu_tu) "
        "VALUES (gen_random_uuid(), 'q', 'q', 'xong', %s, 1) RETURNING id",
        (hid,),
    ).fetchone()["id"]
    nid = db_conn.execute(
        "INSERT INTO nhat_ky_goi_llm (provider, model, buoc, nguon, lan_hoi_id, bat_dau_luc, ngay_quota) "
        "VALUES ('gemini', 'test-model', 'soan', 'web', %s, now(), current_date) RETURNING id",
        (lid,),
    ).fetchone()["id"]
    db_conn.execute("DELETE FROM hoi_thoai WHERE id = %s", (hid,))
    assert db_conn.execute(
        "SELECT count(*) AS n FROM lan_hoi WHERE id = %s", (lid,)
    ).fetchone()["n"] == 0
    row = db_conn.execute(
        "SELECT lan_hoi_id FROM nhat_ky_goi_llm WHERE id = %s", (nid,)
    ).fetchone()
    assert row is not None and row["lan_hoi_id"] is None
