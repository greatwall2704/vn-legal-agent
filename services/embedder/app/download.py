"""Download models to the /models volume (run ONCE, needs network):
    docker compose run --rm embedder python -m app.download [--only embed|rerank]"""
from __future__ import annotations
import os
os.environ["HF_HUB_OFFLINE"] = "0"   # The Dockerfile enables offline mode for the server; the download command needs network. Set BEFORE importing huggingface_hub
import argparse
import sys
from pathlib import Path
from huggingface_hub import snapshot_download
from app.config import get_settings

COMMON = ["config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model"]
EMBED_FILES = COMMON + ["pytorch_model.bin", "sparse_linear.pt"]
RERANK_FILES = COMMON + ["model.safetensors"]
EXPECTED_SIZES = {
    ("BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181"): {"pytorch_model.bin": 2271145830, "sparse_linear.pt": 3516},
    ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"): {"model.safetensors": 2271071852},
}

def fetch(repo_id: str, revision: str, files: list[str], dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {repo_id}@{revision[:12]} -> {dest}", flush=True)
    snapshot_download(repo_id=repo_id, revision=revision, local_dir=dest, allow_patterns=files)
    for name in files:
        if not (dest / name).exists():
            raise SystemExit(f"Missing {name} after downloading {repo_id}")
    for name, size in EXPECTED_SIZES.get((repo_id, revision), {}).items():
        actual = (dest / name).stat().st_size
        if actual != size:
            raise SystemExit(f"{repo_id}/{name}: {actual} bytes, expected {size}. Delete the directory and download again")
    print("  OK", flush=True)

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--only", choices=["embed", "rerank"])
    a = p.parse_args(argv)
    s = get_settings()
    if a.only in (None, "embed"):
        fetch(s.embed_model_id, s.embed_model_revision, EMBED_FILES, s.model_dir(s.embed_model_id, s.embed_model_revision))
    if a.only in (None, "rerank"):
        fetch(s.rerank_model_id, s.rerank_model_revision, RERANK_FILES, s.model_dir(s.rerank_model_id, s.rerank_model_revision))
    return 0

if __name__ == "__main__":
    sys.exit(main())
