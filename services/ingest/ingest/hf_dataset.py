"""Download and read the Hugging Face dataset (relations between documents and metadata). Data is under CC BY 4.0."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pandas as pd

from ingest.config import Settings

log = logging.getLogger(__name__)

HF_FILES = ("relationships", "metadata")
METADATA_COLUMNS = [
    "id", "so_ky_hieu", "title", "loai_van_ban", "ngay_ban_hanh", "ngay_co_hieu_luc",
    "ngay_het_hieu_luc", "co_quan_ban_hanh", "tinh_trang_hieu_luc",
]
RELATIONSHIP_COLUMNS = ["doc_id", "other_doc_id", "relationship"]


def _file_url(settings: Settings, name: str) -> str:
    return (f"https://huggingface.co/datasets/{settings.hf_dataset_repo}"
            f"/resolve/{settings.hf_dataset_revision}/data/{name}.parquet")


def _manifest_path(settings: Settings) -> Path:
    return settings.hf_dir / "manifest.json"


def load_manifest(settings: Settings) -> dict:
    path = _manifest_path(settings)
    if not path.exists():
        raise FileNotFoundError(f"No {path} yet; run `ingest fetch-hf` first")
    return json.loads(path.read_text(encoding="utf-8"))


def download_hf(settings: Settings, force: bool = False) -> dict:
    """Download the parquet files (write .part, then rename), and write a manifest with the dataset commit and sha256."""
    settings.hf_dir.mkdir(parents=True, exist_ok=True)
    all_present = all((settings.hf_dir / f"{n}.parquet").exists() for n in HF_FILES)
    if all_present and _manifest_path(settings).exists() and not force:
        log.info("HF dataset already present, skipping download (use --force to download again)")
        return load_manifest(settings)

    files: dict[str, dict] = {}
    headers = {"User-Agent": settings.ingest_user_agent}
    with httpx.Client(headers=headers, timeout=300, follow_redirects=True) as client:
        for name in HF_FILES:
            url = _file_url(settings, name)
            dest = settings.hf_dir / f"{name}.parquet"
            part = dest.with_name(dest.name + ".part")
            digest = hashlib.sha256()
            total = 0
            log.info("Downloading %s", url)
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                commit = next((r.headers.get("x-repo-commit")
                               for r in [*resp.history, resp] if r.headers.get("x-repo-commit")), None)
                with part.open("wb") as fh:
                    for chunk in resp.iter_bytes(1 << 20):
                        fh.write(chunk)
                        digest.update(chunk)
                        total += len(chunk)
            part.replace(dest)
            if commit is None:
                log.warning("No x-repo-commit header found for %s", name)
            files[name] = {
                "url": url,
                "revision": settings.hf_dataset_revision,
                "x_repo_commit": commit,
                "sha256": digest.hexdigest(),
                "bytes": total,
                "downloaded_at": datetime.now(timezone.utc).isoformat(),
            }
            log.info("Downloaded %s: %d bytes, commit %s", name, total, commit)

    manifest = {"dataset": settings.hf_dataset_repo, "files": files}
    _manifest_path(settings).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def load_relationships(settings: Settings) -> pd.DataFrame:
    df = pd.read_parquet(settings.hf_dir / "relationships.parquet", columns=RELATIONSHIP_COLUMNS)
    return df.astype(str)


def load_metadata(settings: Settings) -> pd.DataFrame:
    df = pd.read_parquet(settings.hf_dir / "metadata.parquet", columns=METADATA_COLUMNS)
    df["id"] = df["id"].astype(str)
    return df
