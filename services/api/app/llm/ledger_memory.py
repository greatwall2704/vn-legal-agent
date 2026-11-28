"""In-memory LLM call ledger, used for the `llm_provider = fake` mode (Task 4).

Same counting behaviour as `PgCallLedger` at the logic level, but it does not write to `nhat_ky_goi_llm`,
so fake calls are not counted against the real quota. Tests also use this class (tests/fakes.py re-exports it).
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.llm.quota import quota_day

_LA = ZoneInfo("America/Los_Angeles")


class InMemoryLedger:
    """In-memory ledger, with the same behaviour as `PgCallLedger` at the counting-logic level.

    `ngay_quota` is computed from `at` in America/Los_Angeles, the same way as when it is written to the DB.
    """

    def __init__(self, tz: ZoneInfo = _LA) -> None:
        self._tz = tz
        self.rows: list[dict[str, Any]] = []

    def add(self, model: str, ket_qua: str, at: datetime) -> None:
        """Load in advance a finished row with the given result."""
        self.rows.append(
            {
                "model": model,
                "ket_qua": ket_qua,
                "bat_dau_luc": at,
                "ngay_quota": quota_day(at, self._tz),
            }
        )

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
        self.rows.append(
            {
                "model": model,
                "ket_qua": "dang_goi",
                "bat_dau_luc": now,
                "ngay_quota": ngay_quota,
            }
        )
        return len(self.rows) - 1

    def finish_call(
        self,
        call_id: int,
        *,
        ket_qua: str,
        now: datetime,
        ma_http: int | None = None,
        quota_id: str | None = None,
        thong_diep_loi: str | None = None,
    ) -> None:
        self.rows[call_id]["ket_qua"] = ket_qua

    def count_day(self, model: str, ngay_quota: date) -> int:
        return sum(1 for r in self.rows if r["model"] == model and r["ngay_quota"] == ngay_quota)

    def count_since(self, model: str, since: datetime) -> int:
        return sum(1 for r in self.rows if r["model"] == model and r["bat_dau_luc"] > since)

    def day_exhausted_flag(self, model: str, ngay_quota: date) -> bool:
        return any(
            r["model"] == model and r["ngay_quota"] == ngay_quota and r["ket_qua"] == "loi_429_ngay"
            for r in self.rows
        )
