from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.llm.quota import ModelLimits, parse_model_limits


class Settings(BaseSettings):
    """Settings read from environment variables (docker-compose loads them from the .env file)."""

    model_config = SettingsConfigDict(extra="ignore")

    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str

    qdrant_url: str = "http://qdrant:6333"

    # LLM provider: "fake" is only for e2e (from Task 4 on), never for real runs
    llm_provider: Literal["gemini", "fake"] = "gemini"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    # Maximum seconds to wait between two chunks from the model
    llm_timeout_s: float = Field(60.0, ge=5, le=600)
    # Model per step (D-15, D-24, D-25: gpt-oss-120b is the main answer model)
    llm_model_answer: str = "openai/gpt-oss-120b"
    # Fallback models in order, separated by commas
    llm_model_answer_fallbacks: str = "gemini-3.6-flash"
    llm_model_light: str = "gemini-3.5-flash-lite"
    # Free-tier limits per model (D-15, D-23), in the form model:number
    llm_rpd: str = (
        "gemini-4-hydrogen:20,gemini-3.6-flash:20,gemini-3.8-flash:20,gemini-3.5-flash-lite:500,openai/gpt-oss-120b:1000"
    )
    llm_rpm: str = (
        "gemini-4-hydrogen:5,gemini-3.6-flash:5,gemini-3.8-flash:5,gemini-3.5-flash-lite:15,openai/gpt-oss-120b:30"
    )
    # Groq (D-23): models in this comma-separated list are sent to Groq; all others go to Gemini
    groq_api_key: SecretStr = SecretStr("")
    groq_base_url: str = "https://api.groq.com/openai/v1"
    llm_groq_models: str = "openai/gpt-oss-120b"
    # gpt-oss reasoning effort of the drafting chain (②c): low | medium | high. Other Groq calls stay "low"
    groq_reasoning_effort_answer: Literal["low", "medium", "high"] = "medium"  # 10/12/2026: fewer misread exceptions
    # Gemini quota resets at midnight in this timezone
    llm_quota_timezone: str = "America/Los_Angeles"
    # Timezone for display and history grouping
    app_timezone: str = "Asia/Ho_Chi_Minh"

    # --- Embedder (services/embedder) ---
    embedder_url: str = "http://embedder:8001"
    embedder_timeout_s: float = 900.0
    embedder_request_size: int = Field(16, ge=1, le=64)

    # --- Retrieval ---
    qdrant_collection: str = "legal_chunks"
    index_text_mode: Literal["ngu_canh", "noi_dung"] = "ngu_canh"
    doc_max_length: int = 2048
    query_max_length: int = 512
    rerank_max_length: int = 512
    retrieval_prefetch_limit: int = Field(50, ge=5, le=500)
    # Q21 (provisionally fixed): default number of candidates passed to the reranker is 10
    retrieval_rerank_candidates: int = Field(10, ge=1, le=100)
    # Task 1: merge chunks of the same Article (Điều), keeping the highest-scoring chunk
    retrieval_dedup_dieu: bool = True

    # --- Lookup /ask (Tra cứu) ---
    ask_context_top_k: int = Field(5, ge=1, le=10)
    # If the highest rerank score (logit, before sigmoid) is below this threshold, refuse without calling the drafting model
    ask_refusal_threshold: float = -4.5
    # Legal field used as a filter when searching Articles, separated by commas
    ask_linh_vuc: str = "hon_nhan_gia_dinh"
    # Seconds between checks of whether the client is still connected while waiting for the LLM or retrieval
    ask_poll_interval_s: float = Field(1.0, ge=0.01, le=30)
    # Three sample questions on the web page, separated by "|". Temporarily taken from a Zalo draft (MIT); to be changed after review in P2.4
    ask_sample_questions: str = (
        "Bán nhà ở duy nhất là tài sản riêng của chồng có cần vợ đồng ý không?"
        "|Nghĩa vụ cấp dưỡng của con đối với cha mẹ"
        "|Con cháu hai bên thông gia có được kết hôn với nhau?"
    )

    # --- Paths inside the container ---
    data_dir: Path = Path("/data")
    eval_dir: Path = Path("/eval")

    def answer_models(self) -> list[str]:
        """Answer-drafting model chain: the main model first, then the fallback models."""
        fallbacks = [m.strip() for m in self.llm_model_answer_fallbacks.split(",")]
        return [self.llm_model_answer, *[m for m in fallbacks if m]]

    def sample_questions(self) -> list[str]:
        """Sample questions on the web page, split on '|' with empty items removed."""
        return [q.strip() for q in self.ask_sample_questions.split("|") if q.strip()]

    def model_limits(self) -> dict[str, ModelLimits]:
        """RPD/RPM limits for every model in the drafting chain and the rewrite model.

        If RPD or RPM is missing for any model, raise ValueError naming that model.
        """
        rpd = parse_model_limits(self.llm_rpd)
        rpm = parse_model_limits(self.llm_rpm)
        chain = [*self.answer_models(), self.llm_model_light]
        limits: dict[str, ModelLimits] = {}
        for model in chain:
            if model not in rpd:
                raise ValueError(f"Missing LLM_RPD for model {model}")
            if model not in rpm:
                raise ValueError(f"Missing LLM_RPM for model {model}")
            limits[model] = ModelLimits(rpd=rpd[model], rpm=rpm[model])
        return limits

    def postgres_conninfo(self) -> dict:
        return {
            "host": self.postgres_host,
            "port": self.postgres_port,
            "user": self.postgres_user,
            "password": self.postgres_password.get_secret_value(),
            "dbname": self.postgres_db,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
