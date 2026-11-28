"""Configuration of the ingest service, read from environment variables (docker-compose loads them from the .env file)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    """Ingest settings. Every variable has a default except the Postgres credentials."""

    model_config = SettingsConfigDict(extra="ignore")

    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str

    # Data directory (bind mount of ./data on the host)
    data_dir: Path = Path("/data")

    # vbpl.vn crawl: the UA describes the project; minimum delay 2 seconds (3 seconds recommended)
    ingest_user_agent: str = "vn-legal-agent-ingest/0.1 (du an phi thuong mai; tuan thu robots.txt)"
    ingest_min_delay_s: float = Field(3.0, ge=2.0)
    ingest_timeout_s: float = 60.0
    sitemap_cache_days: int = 7

    # Hugging Face dataset used to get metadata and relations between documents
    hf_dataset_repo: str = "th1nhng0/vietnamese-legal-documents"
    hf_dataset_revision: str = "main"

    # Estimated token threshold for splitting a Điều by Khoản (D-05)
    chunk_max_tokens: int = 512

    # Evaluation set (P2.4). HF_TOKEN is only needed for ALQAC (gated dataset); never log this value
    hf_token: SecretStr = SecretStr("")
    eval_dir: Path = Path("/eval")
    # Sources written to eval/ (committed to git); other sources are written to data/eval/*.local.jsonl
    eval_commit_sources: str = "zalo,tu_soan"

    @property
    def raw_vbpl_dir(self) -> Path:
        return self.data_dir / "raw" / "vbpl"

    @property
    def hf_dir(self) -> Path:
        return self.data_dir / "hf"

    @property
    def eval_src_dir(self) -> Path:
        """Original dataset downloaded from HF (not committed)."""
        return self.data_dir / "eval_src"

    @property
    def eval_work_dir(self) -> Path:
        """Intermediate outputs of the evaluation builder: review files, drafts, local copies (not committed)."""
        return self.data_dir / "eval"

    def postgres_conninfo(self) -> dict:
        return {
            "host": self.postgres_host,
            "port": self.postgres_port,
            "user": self.postgres_user,
            "password": self.postgres_password.get_secret_value(),
            "dbname": self.postgres_db,
        }

    def sqlalchemy_url(self) -> URL:
        """URL for Alembic (SQLAlchemy is only the engine for migrations; read/write code uses plain psycopg)."""
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
