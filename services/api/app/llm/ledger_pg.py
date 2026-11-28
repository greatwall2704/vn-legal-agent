"""LLM call ledger in Postgres (table `nhat_ky_goi_llm`, migration 0002)."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import date, datetime

import psycopg

from app.llm.quota import LedgerResult

# Truncate the error message so that it is not written too long to the DB
GIOI_HAN_THONG_DIEP_LOI = 1000


class PgCallLedger:
    """Write and count calls with SQL. Each operation opens its own connection context."""

    def __init__(self, connect: Callable[[], AbstractContextManager[psycopg.Connection]]) -> None:
        self._connect = connect

    def begin_call(
        self,
        *,
        provider: str,
        model: str,
        buoc: str,
        nguon: str,
        lan_hoi_id: str | None,
        now: datetime,
        ngay_quota: date,
    ) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "INSERT INTO nhat_ky_goi_llm "
                "(provider, model, buoc, nguon, lan_hoi_id, bat_dau_luc, ngay_quota) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (provider, model, buoc, nguon, lan_hoi_id, now, ngay_quota),
            ).fetchone()
            return int(row["id"])

    def finish_call(
        self,
        call_id: int,
        *,
        ket_qua: LedgerResult,
        now: datetime,
        ma_http: int | None = None,
        quota_id: str | None = None,
        thong_diep_loi: str | None = None,
    ) -> None:
        if thong_diep_loi is not None:
            thong_diep_loi = thong_diep_loi[:GIOI_HAN_THONG_DIEP_LOI]
        with self._connect() as conn:
            conn.execute(
                "UPDATE nhat_ky_goi_llm SET ket_qua = %s, ket_thuc_luc = %s, ma_http = %s, "
                "quota_id = %s, thong_diep_loi = %s, "
                "thoi_gian_ms = round(extract(epoch from (%s - bat_dau_luc)) * 1000)::int "
                "WHERE id = %s",
                (ket_qua, now, ma_http, quota_id, thong_diep_loi, now, call_id),
            )

    def count_day(self, model: str, ngay_quota: date) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT count(*) AS n FROM nhat_ky_goi_llm WHERE model = %s AND ngay_quota = %s",
                (model, ngay_quota),
            ).fetchone()
            return int(row["n"])

    def count_since(self, model: str, since: datetime) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT count(*) AS n FROM nhat_ky_goi_llm WHERE model = %s AND bat_dau_luc > %s",
                (model, since),
            ).fetchone()
            return int(row["n"])

    def day_exhausted_flag(self, model: str, ngay_quota: date) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT EXISTS (SELECT 1 FROM nhat_ky_goi_llm "
                "WHERE model = %s AND ngay_quota = %s AND ket_qua = 'loi_429_ngay') AS co",
                (model, ngay_quota),
            ).fetchone()
            return bool(row["co"])
