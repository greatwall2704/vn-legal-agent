"""Gemini call counter for the free tier (D-15).

The only counting source is the ledger table `nhat_ky_goi_llm` (through `CallLedger`). The quota day is computed in
America/Los_Angeles, so date.today() is not used. Every call that sent a request is counted against RPD,
including calls that failed with 503 and 429.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

LedgerResult = Literal[
    "dang_goi",
    "thanh_cong",
    "loi_503",
    "loi_429_phut",
    "loi_429_ngay",
    "loi_429_khac",
    "loi_khac",
    "loi_giua_chung",
    "bi_huy",
]

# RPM window in seconds
CUA_SO_PHUT_GIAY = 60


def quota_day(now: datetime, tz: ZoneInfo) -> date:
    """Quota day (in the quota timezone) of the moment `now`."""
    return now.astimezone(tz).date()


def next_reset(now: datetime, tz: ZoneInfo) -> datetime:
    """The next quota reset time (aware, UTC).

    Do not add 24 hours, because daylight-saving-time days are 23 or 25 hours long.
    """
    local = now.astimezone(tz)
    midnight = datetime.combine(local.date() + timedelta(days=1), time(0), tzinfo=tz)
    return midnight.astimezone(timezone.utc)


def format_reset_local(reset_utc: datetime, display_tz: ZoneInfo) -> str:
    """Format the reset time in the display timezone, for example '15:00 ngày 29/11/2026' (the output text is shown to users)."""
    local = reset_utc.astimezone(display_tz)
    return f"{local:%H:%M} ngày {local:%d/%m/%Y}"


def parse_model_limits(raw: str) -> dict[str, int]:
    """Read a string of the form 'model:number, model:number'. Invalid syntax raises ValueError."""
    result: dict[str, int] = {}
    for piece in raw.split(","):
        piece = piece.strip()
        if not piece:
            continue
        name, sep, value = piece.partition(":")
        name = name.strip()
        if not sep or not name:
            raise ValueError(f"Invalid model limit syntax: '{piece}'")
        try:
            number = int(value.strip())
        except ValueError as exc:
            raise ValueError(f"Limit is not an integer: '{piece}'") from exc
        if number < 0:
            raise ValueError(f"Negative limit: '{piece}'")
        result[name] = number
    return result


@dataclass(frozen=True)
class ModelLimits:
    """Free-tier limits of one model."""

    rpd: int
    rpm: int


class CallLedger(Protocol):
    """Where calls are written and counted. The real one is `PgCallLedger`; the test one is `InMemoryLedger`."""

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
    ) -> int: ...

    def finish_call(
        self,
        call_id: int,
        *,
        ket_qua: LedgerResult,
        now: datetime,
        ma_http: int | None = None,
        quota_id: str | None = None,
        thong_diep_loi: str | None = None,
    ) -> None: ...

    def count_day(self, model: str, ngay_quota: date) -> int:
        """Count every row of the model in the quota day, for all results."""
        ...

    def count_since(self, model: str, since: datetime) -> int:
        """Count rows with bat_dau_luc > since."""
        ...

    def day_exhausted_flag(self, model: str, ngay_quota: date) -> bool:
        """Whether there is a 'loi_429_ngay' row in the quota day."""
        ...


@dataclass(frozen=True)
class QuotaStatus:
    """Quota status of one model at one point in time."""

    model: str
    rpd: int
    rpm: int
    used_day: int
    used_last_minute: int
    day_flag: bool

    @property
    def remaining_day(self) -> int:
        if self.day_flag:
            return 0
        return max(0, self.rpd - self.used_day)

    @property
    def skip_reason(self) -> Literal["het_ngay", "du_rpm"] | None:
        # Daily exhaustion takes priority over the RPM limit
        if self.day_flag or self.used_day >= self.rpd:
            return "het_ngay"
        if self.used_last_minute >= self.rpm:
            return "du_rpm"
        return None


class QuotaCounter:
    """Compute quota status from the ledger. Keeps no counter in memory."""

    def __init__(self, ledger: CallLedger, limits: dict[str, ModelLimits], tz: ZoneInfo) -> None:
        self._ledger = ledger
        self._limits = limits
        self._tz = tz

    def _limit(self, model: str) -> ModelLimits:
        if model not in self._limits:
            raise ValueError(f"No limit defined for model {model}")
        return self._limits[model]

    def status(self, model: str, now: datetime) -> QuotaStatus:
        limit = self._limit(model)
        day = quota_day(now, self._tz)
        return QuotaStatus(
            model=model,
            rpd=limit.rpd,
            rpm=limit.rpm,
            used_day=self._ledger.count_day(model, day),
            used_last_minute=self._ledger.count_since(
                model, now - timedelta(seconds=CUA_SO_PHUT_GIAY)
            ),
            day_flag=self._ledger.day_exhausted_flag(model, day),
        )

    def summary(
        self,
        answer_models: list[str],
        light_model: str,
        now: datetime,
        display_tz: ZoneInfo,
    ) -> dict:
        """Quota summary for the UI: totals for the drafting step and the rewrite step, and each model."""
        soan = [self.status(m, now) for m in answer_models]
        viet_lai = self.status(light_model, now)
        reset = next_reset(now, self._tz)
        return {
            "soan": {
                "con_lai": sum(s.remaining_day for s in soan),
                "tong": sum(s.rpd for s in soan),
            },
            "viet_lai": {"con_lai": viet_lai.remaining_day, "tong": viet_lai.rpd},
            "dat_lai_luc": reset.isoformat(),
            "dat_lai_luc_hien_thi": format_reset_local(reset, display_tz),
            "models": [
                {
                    "model": s.model,
                    "rpd": s.rpd,
                    "da_dung": s.used_day,
                    "con_lai": s.remaining_day,
                    "het_ngay": s.remaining_day == 0,
                    "rpm": s.rpm,
                    "dung_60s": s.used_last_minute,
                }
                for s in [*soan, viet_lai]
            ],
        }
