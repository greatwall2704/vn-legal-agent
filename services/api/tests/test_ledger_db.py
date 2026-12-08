"""Tests PgCallLedger against a real Postgres, inside a rolled-back transaction.

Run: docker compose exec api pytest -q -m db tests/test_ledger_db.py
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg
import pytest

from app.llm.ledger_pg import PgCallLedger
from tests.conftest import Borrowed

pytestmark = pytest.mark.db

UTC = timezone.utc
NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def _ledger(db_conn: psycopg.Connection) -> PgCallLedger:
    return PgCallLedger(lambda: Borrowed(db_conn))


def _begin(ledger: PgCallLedger, model: str, now: datetime, ngay_quota) -> int:
    return ledger.begin_call(
        provider="gemini",
        model=model,
        buoc="soan",
        nguon="web",
        lan_hoi_id=None,
        now=now,
        ngay_quota=ngay_quota,
    )


def test_begin_counts_in_flight(db_conn: psycopg.Connection) -> None:
    ledger = _ledger(db_conn)
    model = f"test-{uuid4()}"
    _begin(ledger, model, NOW, NOW.date())
    assert ledger.count_day(model, NOW.date()) == 1


def test_finish_updates_result(db_conn: psycopg.Connection) -> None:
    ledger = _ledger(db_conn)
    model = f"test-{uuid4()}"
    call_id = _begin(ledger, model, NOW, NOW.date())
    ledger.finish_call(call_id, ket_qua="loi_429_ngay", now=NOW + timedelta(seconds=2), ma_http=429)
    assert ledger.day_exhausted_flag(model, NOW.date()) is True


def test_count_since_window(db_conn: psycopg.Connection) -> None:
    ledger = _ledger(db_conn)
    model = f"test-{uuid4()}"
    _begin(ledger, model, NOW - timedelta(seconds=30), NOW.date())
    _begin(ledger, model, NOW - timedelta(seconds=90), NOW.date())
    assert ledger.count_since(model, NOW - timedelta(seconds=60)) == 1


def test_buoc_phan_tich_allowed(db_conn: psycopg.Connection) -> None:
    ledger = _ledger(db_conn)
    call_id = ledger.begin_call(
        provider="gemini", model=f"test-{uuid4()}", buoc="phan_tich", nguon="web",
        lan_hoi_id=None, now=NOW, ngay_quota=NOW.date(),
    )
    assert call_id > 0
