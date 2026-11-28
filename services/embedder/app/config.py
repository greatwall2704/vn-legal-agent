from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """Embedder configuration (environment variables). Models are pinned to a commit so they can be reproduced."""
    model_config = SettingsConfigDict(extra="ignore")
    embedder_model_root: Path = Path("/models")
    embed_model_id: str = "BAAI/bge-m3"
    embed_model_revision: str = "5617a9f61b028005a4858fdac845db406aefb181"
    rerank_model_id: str = "BAAI/bge-reranker-v2-m3"
    rerank_model_revision: str = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
    embedder_torch_threads: int = Field(4, ge=1, le=16)   # = number of physical cores
    embedder_batch_size: int = Field(8, ge=1, le=64)
    embedder_load_reranker: bool = True

    def model_dir(self, repo_id: str, revision: str) -> Path:
        return self.embedder_model_root / repo_id.replace("/", "__") / revision[:12]

@lru_cache
def get_settings() -> Settings:
    return Settings()
