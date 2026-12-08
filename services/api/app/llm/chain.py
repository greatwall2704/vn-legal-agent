"""Gemini model fallback chain (architecture.md §5, D-15).

Core rules:
- On 503 or 429, switch to the next model **immediately**, without retrying the same model.
- Switch models only **before** the first token. If an error happens after text has been emitted, raise `MidStreamError`; never join the text of two models.
- A model whose daily quota is used up, or whose RPM is full within 60 seconds, is skipped: it is not called and not logged.
- Every call that sent a request is written to the ledger: `dang_goi` at the start, then updated with the result.
- The ledger is called synchronously. Reason: `await` is not allowed in the cancel branches (`CancelledError`, `GeneratorExit`).
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from app.llm.quota import CallLedger, QuotaCounter, quota_day
from app.llm.types import (
    LLMError,
    LLMFatalError,
    LLMOverloaded,
    LLMProvider,
    LLMRateLimited,
    LLMResult,
    LLMTransientError,
    Message,
)

# Result of one attempt in the chain (written to `Attempt.ket_qua`)
AttemptResult = Literal[
    "thanh_cong",
    "loi_503",
    "loi_429_phut",
    "loi_429_ngay",
    "loi_429_khac",
    "loi_khac",
    "loi_giua_chung",
    "bi_huy",
    "bo_qua_het_ngay",
    "bo_qua_du_rpm",
]

# Error results caused by quota or general errors, used to switch models
_KET_QUA_LOI = Literal["loi_503", "loi_429_phut", "loi_429_ngay", "loi_429_khac", "loi_khac"]

_HET_NGAY = frozenset({"bo_qua_het_ngay", "loi_429_ngay"})
_GIOI_HAN_PHUT = frozenset(
    {"bo_qua_du_rpm", "loi_429_phut", "loi_429_khac", "bo_qua_het_ngay", "loi_429_ngay"}
)


@dataclass
class Attempt:
    """One attempt at a model in the chain (including skipped attempts)."""

    buoc: str
    model: str
    ket_qua: AttemptResult
    ms: int | None = None
    chi_tiet: str | None = None


@dataclass(frozen=True)
class TokenEvent:
    """A piece of text emitted by the model in use."""

    text: str
    model: str


@dataclass(frozen=True)
class RestartEvent:
    """The previous model was cut off midway; model `model` starts rewriting from the beginning.

    Emitted right BEFORE the first token of the new model, so the receiver drops the unfinished text of the old model
    (the text of the two models is never joined). If no model can write any more, this event is not emitted.
    """

    tu_model: str
    model: str


ChainEvent = Attempt | TokenEvent | RestartEvent


class ChainExhausted(Exception):
    """Every model has been tried and none returned a result."""

    def __init__(self, attempts: list[Attempt]) -> None:
        super().__init__("No models left to try in the fallback chain")
        self.attempts = attempts

    @property
    def all_day_exhausted(self) -> bool:
        """Every model has used up its daily quota (by the counter, or just received a daily 429)."""
        return all(a.ket_qua in _HET_NGAY for a in self.attempts)

    @property
    def minute_limited(self) -> bool:
        """Not a daily exhaustion, and every attempt belongs to the per-minute limit group."""
        return not self.all_day_exhausted and all(a.ket_qua in _GIOI_HAN_PHUT for a in self.attempts)


class MidStreamError(Exception):
    """A model failed after text was already emitted. No model switch, because the text has already been sent to the user."""

    def __init__(
        self, model: str, attempts: list[Attempt], cause: LLMError, *, da_phat: bool = False
    ) -> None:
        super().__init__(f"Error midway through streaming model {model}")
        self.model = model
        self.attempts = attempts
        self.cause = cause
        # True when the 'loi_giua_chung' attempt has already been emitted as an `Attempt` (rewrite mode)
        self.da_phat = da_phat


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ms_since(t0: float) -> int:
    return round((time.perf_counter() - t0) * 1000)


def _map_error(exc: LLMError) -> _KET_QUA_LOI:
    """Convert an LLM-layer error into a result to be written in the ledger."""
    if isinstance(exc, LLMOverloaded):
        return "loi_503"
    if isinstance(exc, LLMRateLimited):
        if exc.kind == "phut":
            return "loi_429_phut"
        if exc.kind == "ngay":
            return "loi_429_ngay"
        return "loi_429_khac"
    return "loi_khac"


class FallbackChain:
    """Try the models one by one in order, with a quota counter and a ledger that records every call."""

    def __init__(
        self,
        provider: LLMProvider,
        models: list[str],
        counter: QuotaCounter,
        ledger: CallLedger,
        *,
        buoc: Literal["viet_lai", "soan", "khac", "phan_tich"],
        quota_tz: ZoneInfo,
        clock: Callable[[], datetime] = _utc_now,
        providers: Mapping[str, LLMProvider] | None = None,
    ) -> None:
        if not models:
            raise ValueError("Model chain is empty")
        self._provider = provider
        # Per-model provider overrides (D-23: Groq models); every other model uses `provider`
        self._providers = dict(providers or {})
        self._models = list(models)
        self._counter = counter
        self._ledger = ledger
        self._buoc = buoc
        self._quota_tz = quota_tz
        self._clock = clock

    def _prov(self, model: str) -> LLMProvider:
        return self._providers.get(model, self._provider)

    def _skip_reason(self, model: str, now: datetime) -> AttemptResult | None:
        st = self._counter.status(model, now)
        if st.skip_reason == "het_ngay":
            return "bo_qua_het_ngay"
        if st.skip_reason == "du_rpm":
            return "bo_qua_du_rpm"
        return None

    def _begin(self, model: str, nguon: str, lan_hoi_id: str | None, now: datetime) -> int:
        return self._ledger.begin_call(
            provider=self._prov(model).name,
            model=model,
            buoc=self._buoc,
            nguon=nguon,
            lan_hoi_id=lan_hoi_id,
            now=now,
            ngay_quota=quota_day(now, self._quota_tz),
        )

    def _record_failure(self, call_id: int, model: str, exc: LLMError, ms: int) -> Attempt:
        """Record the error in the ledger and return the matching `Attempt`."""
        kq = _map_error(exc)
        quota_id = exc.quota_id if isinstance(exc, LLMRateLimited) else None
        self._ledger.finish_call(
            call_id,
            ket_qua=kq,
            now=self._clock(),
            ma_http=exc.status,
            quota_id=quota_id,
            thong_diep_loi=exc.body_excerpt or str(exc),
        )
        return Attempt(self._buoc, model, kq, ms, chi_tiet=str(exc))

    async def stream(
        self,
        messages: list[Message],
        *,
        system: str | None,
        nguon: Literal["web", "cli"],
        lan_hoi_id: str | None = None,
        temperature: float = 0.2,
        restart_mid_stream: bool = False,
    ) -> AsyncIterator[ChainEvent]:
        """Emit `TokenEvent` as the model generates text, and an `Attempt` for every attempt.

        `restart_mid_stream=True`: if the model is cut off midway, switch to the next model and rewrite from the beginning
        (emit `RestartEvent` before the first token of the new model). If no model manages to rewrite it, raise the
        `MidStreamError` of the most recent cut-off, and the unfinished text is kept as it is.
        """
        attempts: list[Attempt] = []
        dut: MidStreamError | None = None  # midway cut-off waiting for another model to rewrite
        for model in self._models:
            now = self._clock()
            skip = self._skip_reason(model, now)
            if skip is not None:
                # Skip: do not call, do not log
                skipped = Attempt(self._buoc, model, skip)
                attempts.append(skipped)
                yield skipped
                continue

            call_id = self._begin(model, nguon, lan_hoi_id, now)
            t0 = time.perf_counter()
            agen = self._prov(model).stream(
                model, messages, system=system, temperature=temperature
            )
            started = False
            ok = False
            failed: Attempt | None = None
            fatal: LLMError | None = None
            dut_moi: MidStreamError | None = None
            try:
                async for text in agen:
                    if not text:
                        continue
                    if not started and dut is not None:
                        # This model can write: signal that the unfinished part of the cut-off model is to be dropped
                        yield RestartEvent(dut.model, model)
                        dut = None
                    started = True
                    yield TokenEvent(text, model)
                if not started:
                    raise LLMTransientError("rong")
                ok = True
            except (GeneratorExit, asyncio.CancelledError):
                self._ledger.finish_call(call_id, ket_qua="bi_huy", now=self._clock())
                raise
            except LLMError as exc:
                if started:
                    self._ledger.finish_call(
                        call_id,
                        ket_qua="loi_giua_chung",
                        now=self._clock(),
                        ma_http=exc.status,
                        thong_diep_loi=exc.body_excerpt or str(exc),
                    )
                    att = Attempt(self._buoc, model, "loi_giua_chung", _ms_since(t0), str(exc))
                    if not restart_mid_stream:
                        raise MidStreamError(model, [*attempts, att], exc) from exc
                    attempts.append(att)
                    dut_moi = MidStreamError(model, list(attempts), exc, da_phat=True)
                else:
                    failed = self._record_failure(call_id, model, exc, _ms_since(t0))
                if isinstance(exc, LLMFatalError):
                    fatal = exc
            finally:
                # Close the provider's generator. An error while closing must not hide the original error.
                try:
                    await agen.aclose()
                except Exception:  # noqa: BLE001
                    pass

            # Ending the ledger write and the yield are OUTSIDE the try, so closing the generator here does not overwrite the result
            if dut_moi is not None:
                yield attempts[-1]
                dut = dut_moi
                continue
            if ok:
                self._ledger.finish_call(call_id, ket_qua="thanh_cong", now=self._clock())
                success = Attempt(self._buoc, model, "thanh_cong", _ms_since(t0))
                attempts.append(success)
                yield success
                return
            assert failed is not None
            attempts.append(failed)
            yield failed
            if fatal is not None:
                # Wrong key or configuration: stop the whole chain
                raise fatal
        if dut is not None:
            # No model could rewrite it: keep the unfinished part of the most recent cut-off
            dut.attempts = list(attempts)
            raise dut
        raise ChainExhausted(attempts)

    async def generate(
        self,
        messages: list[Message],
        *,
        system: str | None,
        nguon: Literal["web", "cli"],
        lan_hoi_id: str | None = None,
        temperature: float = 0.2,
    ) -> tuple[LLMResult, list[Attempt]]:
        """Call once, without streaming. The model switching rules are the same as in `stream`, without the midway case."""
        attempts: list[Attempt] = []
        for model in self._models:
            now = self._clock()
            skip = self._skip_reason(model, now)
            if skip is not None:
                attempts.append(Attempt(self._buoc, model, skip))
                continue

            call_id = self._begin(model, nguon, lan_hoi_id, now)
            t0 = time.perf_counter()
            try:
                result = await self._prov(model).generate(
                    model, messages, system=system, temperature=temperature
                )
            except asyncio.CancelledError:
                self._ledger.finish_call(call_id, ket_qua="bi_huy", now=self._clock())
                raise
            except LLMError as exc:
                attempts.append(self._record_failure(call_id, model, exc, _ms_since(t0)))
                if isinstance(exc, LLMFatalError):
                    raise
                continue

            self._ledger.finish_call(call_id, ket_qua="thanh_cong", now=self._clock())
            attempts.append(Attempt(self._buoc, model, "thanh_cong", _ms_since(t0)))
            return result, attempts
        raise ChainExhausted(attempts)
