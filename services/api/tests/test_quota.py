"""Unit tests for the Gemini call counter: LA day, 60-second window, daily-exhausted flag. No DB needed.

Run: docker compose run --rm --no-deps api pytest -q tests/test_quota.py
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.config import Settings
from app.llm.quota import (
    ModelLimits,
    QuotaCounter,
    format_reset_local,
    next_reset,
    parse_model_limits,
    quota_day,
)
from tests.fakes import InMemoryLedger

UTC = timezone.utc
LA = ZoneInfo("America/Los_Angeles")
VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)

HYDROGEN = "gemini-4-hydrogen"
FLASH_36 = "gemini-3.6-flash"
FLASH_38 = "gemini-3.8-flash"
LITE = "gemini-3.5-flash-lite"


def _settings(**overrides: str) -> Settings:
    base = {"postgres_user": "u", "postgres_password": "p", "postgres_db": "d"}
    return Settings(**base, **overrides)


def _limits() -> dict[str, ModelLimits]:
    """Default limits per D-15, taken from the Settings config."""
    return _settings().model_limits()


def _counter(ledger: InMemoryLedger) -> QuotaCounter:
    return QuotaCounter(ledger, _limits(), LA)


def test_quota_day_pst_boundary() -> None:
    assert quota_day(datetime(2026, 11, 28, 7, 59, 59, tzinfo=UTC), LA) == date(2026, 11, 27)
    assert quota_day(datetime(2026, 11, 28, 8, 0, 0, tzinfo=UTC), LA) == date(2026, 11, 28)


def test_quota_day_pdt_boundary() -> None:
    assert quota_day(datetime(2026, 7, 1, 6, 59, 59, tzinfo=UTC), LA) == date(2026, 6, 30)
    assert quota_day(datetime(2026, 7, 1, 7, 0, 0, tzinfo=UTC), LA) == date(2026, 7, 1)


def test_next_reset_winter() -> None:
    assert next_reset(datetime(2026, 11, 28, 10, 0, tzinfo=UTC), LA) == datetime(
        2026, 11, 29, 8, 0, tzinfo=UTC
    )


def test_next_reset_dst_start() -> None:
    # DST starts 08/03/2026
    assert next_reset(datetime(2026, 3, 8, 12, 0, tzinfo=UTC), LA) == datetime(
        2026, 3, 9, 7, 0, tzinfo=UTC
    )


def test_next_reset_dst_end() -> None:
    # DST ends 01/11/2026
    assert next_reset(datetime(2026, 11, 1, 12, 0, tzinfo=UTC), LA) == datetime(
        2026, 11, 2, 8, 0, tzinfo=UTC
    )


def test_format_reset_vn() -> None:
    assert format_reset_local(datetime(2026, 11, 29, 8, 0, tzinfo=UTC), VN) == "15:00 ngày 29/11/2026"


def test_parse_model_limits() -> None:
    assert parse_model_limits("a:20, b:5") == {"a": 20, "b": 5}
    for bad in ("a", "a:x", "a:-1"):
        with pytest.raises(ValueError):
            parse_model_limits(bad)


def test_settings_model_limits_requires_every_chain_model() -> None:
    s = _settings(
        llm_rpd="gemini-4-hydrogen:20,gemini-3.6-flash:20,gemini-3.5-flash-lite:500",
    )
    with pytest.raises(ValueError, match="gemini-3.8-flash"):
        s.model_limits()


def test_remaining_counts_failed_calls() -> None:
    ledger = InMemoryLedger()
    ledger.add(HYDROGEN, "thanh_cong", NOW - timedelta(minutes=50))
    ledger.add(HYDROGEN, "thanh_cong", NOW - timedelta(minutes=40))
    ledger.add(HYDROGEN, "loi_503", NOW - timedelta(minutes=30))
    ledger.add(HYDROGEN, "loi_429_phut", NOW - timedelta(minutes=20))
    ledger.add(HYDROGEN, "dang_goi", NOW - timedelta(minutes=10))
    status = _counter(ledger).status(HYDROGEN, NOW)
    assert status.used_day == 5
    assert status.remaining_day == 15


def test_day_flag_zeroes_remaining() -> None:
    ledger = InMemoryLedger()
    ledger.add(HYDROGEN, "loi_429_ngay", NOW - timedelta(hours=1))
    status = _counter(ledger).status(HYDROGEN, NOW)
    assert status.remaining_day == 0
    assert status.skip_reason == "het_ngay"


def test_day_flag_resets_next_quota_day() -> None:
    ledger = InMemoryLedger()
    # 07:00Z on 28/11 is LA day 27/11
    ledger.add(HYDROGEN, "loi_429_ngay", datetime(2026, 11, 28, 7, 0, tzinfo=UTC))
    status = _counter(ledger).status(HYDROGEN, datetime(2026, 11, 28, 8, 0, 1, tzinfo=UTC))
    assert status.skip_reason is None


def test_rpm_window() -> None:
    ledger = InMemoryLedger()
    for _ in range(5):
        ledger.add(HYDROGEN, "thanh_cong", NOW - timedelta(seconds=59))
    assert _counter(ledger).status(HYDROGEN, NOW).skip_reason == "du_rpm"

    ledger_old = InMemoryLedger()
    for _ in range(5):
        ledger_old.add(HYDROGEN, "thanh_cong", NOW - timedelta(seconds=61))
    assert _counter(ledger_old).status(HYDROGEN, NOW).skip_reason is None


def test_429_phut_does_not_set_day_flag() -> None:
    ledger = InMemoryLedger()
    ledger.add(HYDROGEN, "loi_429_phut", NOW - timedelta(minutes=2))
    status = _counter(ledger).status(HYDROGEN, NOW)
    assert status.day_flag is False
    assert status.skip_reason is None


def test_rpd_exceeded_by_count() -> None:
    ledger = InMemoryLedger()
    # 20 calls on the same LA day 28/11 (from 09:00Z to 09:57Z, 3 minutes apart)
    for i in range(20):
        ledger.add(HYDROGEN, "thanh_cong", datetime(2026, 11, 28, 9, 0, tzinfo=UTC) + timedelta(minutes=3 * i))
    status = _counter(ledger).status(HYDROGEN, NOW)
    assert status.skip_reason == "het_ngay"


def test_summary_totals() -> None:
    ledger = InMemoryLedger()
    # Rows a few minutes from NOW, so they all fall within LA day 28/11 (after 08:00Z)
    for i in range(7):
        ledger.add(HYDROGEN, "thanh_cong", NOW - timedelta(minutes=i + 1))
    for i in range(12):
        ledger.add(LITE, "thanh_cong", NOW - timedelta(minutes=i + 1))
    summary = _counter(ledger).summary(
        answer_models=[HYDROGEN, FLASH_36, FLASH_38],
        light_model=LITE,
        now=NOW,
        display_tz=VN,
    )
    assert summary["soan"] == {"con_lai": 53, "tong": 60}
    assert summary["viet_lai"] == {"con_lai": 488, "tong": 500}
