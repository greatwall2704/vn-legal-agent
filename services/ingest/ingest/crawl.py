"""Download vbpl.vn detail pages to `data/raw/vbpl/<id>.html`, together with `<id>.meta.json`."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from ingest.config import Settings
from ingest.http import VbplClient

log = logging.getLogger(__name__)

ID_RE = re.compile(r"[0-9A-Za-z-]+")


class CrawlError(RuntimeError):
    """Failed to download a detail page (HTTP status other than 200, or the page is not in the expected format)."""


def raw_path_for(settings: Settings, vbpl_id: str) -> Path:
    return settings.raw_vbpl_dir / f"{vbpl_id}.html"


def crawl_document(client: VbplClient, settings: Settings, vbpl_id: str, url: str, force: bool = False) -> Path:
    if not ID_RE.fullmatch(vbpl_id):
        raise CrawlError(f"invalid vbpl_id: {vbpl_id!r}")
    path = raw_path_for(settings, vbpl_id)
    if path.exists() and not force:
        log.info("%s: cache already exists %s", vbpl_id, path)
        return path

    resp = client.get(url)
    if resp.status_code != 200:
        raise CrawlError(f"{vbpl_id}: HTTP {resp.status_code}")
    body = resp.content
    if "initialDoc" not in body.decode("utf-8", "replace"):
        invalid = path.with_name(f"{vbpl_id}.invalid.html")
        invalid.parent.mkdir(parents=True, exist_ok=True)
        invalid.write_bytes(body)
        raise CrawlError(f"{vbpl_id}: page has no initialDoc, may be blocked by a bot filter (saved {invalid})")

    # Atomic write: write a temp file, then rename it
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(body)
    part.replace(path)

    meta = {
        "vbpl_id": vbpl_id,
        "url": url,
        "final_url": str(resp.url),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "status": resp.status_code,
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "user_agent": settings.ingest_user_agent,
    }
    meta_path = path.with_name(f"{vbpl_id}.meta.json")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("%s: saved %s (%d bytes)", vbpl_id, path, len(body))
    return path
