"""Postgres queries (source of truth, D-06, D-12). The Qdrant payload does not contain the full text (Q15)."""
from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from app.config import Settings

# Columns shared by index and hydrate. ten_ngan, chuong, muc are needed by build_embed_text.
_SELECT_CHUNK = """
SELECT c.id::text AS chunk_id, c.noi_dung, c.trich_dan, c.khoan_so, c.vi_tri,
       d.id::text AS dieu_khoan_id, d.dieu_so, d.tinh_trang, d.chuong, d.muc,
       v.id AS van_ban_id, v.vbpl_id, v.so_hieu, v.ten_ngan, v.loai, v.linh_vuc,
       v.tinh_trang AS tinh_trang_van_ban, v.trong_pham_vi, v.ngay_hieu_luc
FROM chunk c JOIN dieu_khoan d ON d.id = c.dieu_khoan_id JOIN van_ban v ON v.id = c.van_ban_id
"""

INDEX_ROWS_SQL = _SELECT_CHUNK + "WHERE v.trong_pham_vi ORDER BY v.id, c.thu_tu"

HYDRATE_SQL = _SELECT_CHUNK + "WHERE c.id = ANY(%s::uuid[])"

TITLES_SQL = """
SELECT d.id::text AS dieu_khoan_id, d.dieu_tieu_de, v.so_hieu
FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id
WHERE v.trong_pham_vi AND length(d.dieu_tieu_de) >= 8
"""


def connect(settings: Settings) -> psycopg.Connection:
    return psycopg.connect(**settings.postgres_conninfo(), row_factory=dict_row)
