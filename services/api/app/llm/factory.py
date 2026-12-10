"""Assemble the LLM components according to the `LLM_PROVIDER` setting (Task 4).

- `gemini` (default): the real Gemini provider; the ledger is written to Postgres table `nhat_ky_goi_llm`.
- `fake`: the fake provider `DemoFakeProvider` and an in-memory ledger, so fake calls are not counted against the real quota.

`Settings` is not hashable, so `lru_cache` is not applied to it directly. Instead, the cache is keyed on the concrete values.
"""
from __future__ import annotations

from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import SecretStr

from app.config import Settings
from app.llm.chain import FallbackChain
from app.llm.fake import DemoFakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider
from app.llm.ledger_memory import InMemoryLedger
from app.llm.ledger_pg import PgCallLedger
from app.llm.quota import CallLedger, QuotaCounter
from app.llm.types import LLMProvider
from app.retrieval import db

@lru_cache(maxsize=1)
def _fake_provider() -> DemoFakeProvider:
    return DemoFakeProvider()

@lru_cache(maxsize=1)
def _gemini_provider(base_url: str, timeout_s: float, api_key: str) -> GeminiProvider:
    """Share one httpx client within the process. The cache key only lives in memory and is never written anywhere."""
    return GeminiProvider(SecretStr(api_key), base_url=base_url, timeout_s=timeout_s)

@lru_cache(maxsize=1)
def _memory_ledger() -> InMemoryLedger:
    """One in-memory ledger shared by the whole process, so the fake counter still takes effect across questions."""
    return InMemoryLedger()

def make_provider(settings: Settings) -> LLMProvider:
    """Return the provider according to `LLM_PROVIDER`."""
    if settings.llm_provider == "fake":
        return _fake_provider()
    return _gemini_provider(
        settings.gemini_base_url,
        settings.llm_timeout_s,
        settings.gemini_api_key.get_secret_value(),
    )

@lru_cache(maxsize=2)
def _groq_provider(base_url: str, timeout_s: float, api_key: str, reasoning_effort: str) -> GroqProvider:
    return GroqProvider(SecretStr(api_key), base_url=base_url, timeout_s=timeout_s, reasoning_effort=reasoning_effort)

def make_model_providers(settings: Settings, reasoning_effort: str = "low") -> dict[str, LLMProvider]:
    """Per-model overrides of `make_provider` (D-23): Groq models go to Groq. None in fake mode."""
    if settings.llm_provider == "fake":
        return {}
    groq = _groq_provider(
        settings.groq_base_url, settings.llm_timeout_s, settings.groq_api_key.get_secret_value(), reasoning_effort
    )
    return {m.strip(): groq for m in settings.llm_groq_models.split(",") if m.strip()}

def make_ledger(settings: Settings) -> CallLedger:
    """Return the ledger: Postgres for real runs, memory when `LLM_PROVIDER=fake` (does not touch the DB)."""
    if settings.llm_provider == "fake":
        return _memory_ledger()
    return PgCallLedger(lambda: db.connect(settings))

def make_counter(settings: Settings, ledger: CallLedger) -> QuotaCounter:
    """Quota counter. If RPD/RPM is missing for any model, `model_limits` raises an error naming that model."""
    return QuotaCounter(ledger, settings.model_limits(), ZoneInfo(settings.llm_quota_timezone))

def make_chains(settings: Settings) -> tuple[FallbackChain, FallbackChain]:
    """Return `(viet_lai, soan)`: rewriting uses the light model, drafting uses the answer model chain."""
    provider = make_provider(settings)
    ledger = make_ledger(settings)
    counter = make_counter(settings, ledger)
    tz = ZoneInfo(settings.llm_quota_timezone)
    providers = make_model_providers(settings, settings.groq_reasoning_effort_answer)  # rewrite is not on Groq
    viet_lai = FallbackChain(
        provider, [settings.llm_model_light], counter, ledger, buoc="viet_lai", quota_tz=tz, providers=providers
    )
    soan = FallbackChain(
        provider, settings.answer_models(), counter, ledger, buoc="soan", quota_tz=tz, providers=providers
    )
    return viet_lai, soan

def make_analysis_chains(settings: Settings) -> tuple[FallbackChain, FallbackChain]:
    """Return `(facts_chain, issues_chain)` for the case-analysis agent: facts use the light model then the answer model (flash-lite often 503s), issues use the answer model first."""
    provider = make_provider(settings)
    ledger = make_ledger(settings)
    counter = make_counter(settings, ledger)
    tz = ZoneInfo(settings.llm_quota_timezone)
    providers = make_model_providers(settings)
    facts = FallbackChain(
        provider, [settings.llm_model_light, settings.llm_model_answer], counter, ledger, buoc="phan_tich", quota_tz=tz,
        providers=providers,
    )
    issues = FallbackChain(
        provider,
        [settings.llm_model_answer, settings.llm_model_light],
        counter,
        ledger,
        buoc="phan_tich",
        quota_tz=tz,
        providers=providers,
    )
    return facts, issues
