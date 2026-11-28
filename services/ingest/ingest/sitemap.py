"""Read the vbpl.vn sitemap and build a table of vbpl_id -> detail page URL (central sitemaps only)."""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

from ingest.config import Settings
from ingest.http import VbplClient

log = logging.getLogger(__name__)

SITEMAP_INDEX_URL = "https://vbpl.vn/sitemap.xml"
CENTRAL_SITEMAP_NUMBERS = range(1, 13)   # data-sources §1.1
LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
SITEMAP_NO_RE = re.compile(r"/sitemap/(\d+)\.xml")
DETAIL_PREFIX = "https://vbpl.vn/van-ban/chi-tiet/"


class SitemapError(RuntimeError):
    """Could not read or download the sitemap."""


def vbpl_id_from_url(u: str) -> str:
    """A detail URL ends with '--<id>' (the id can be a number or a UUID)."""
    return u.rstrip("/").rsplit("--", 1)[-1]


def _cached_get(client: VbplClient, url: str, path: Path, max_age_days: int, refresh: bool) -> bytes:
    """Use the cache file if it is still fresh by mtime; otherwise download again and write the original bytes."""
    if not refresh and path.exists() and time.time() - path.stat().st_mtime < max_age_days * 86400:
        log.info("Using cache %s", path)
        return path.read_bytes()
    resp = client.get(url)
    if resp.status_code != 200:
        raise SitemapError(f"Download of {url} failed, HTTP {resp.status_code}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(resp.content)
    return resp.content


def _sitemap_dir(settings: Settings) -> Path:
    return settings.raw_vbpl_dir / "sitemap"


def id_to_url_path(settings: Settings) -> Path:
    return _sitemap_dir(settings) / "id_to_url.json"


def build_id_to_url(client: VbplClient, settings: Settings, refresh: bool = False) -> dict[str, str]:
    """Read the sitemap index, take the central sitemaps, collect the detail URLs. Write the result to JSON."""
    sdir = _sitemap_dir(settings)
    index = _cached_get(client, SITEMAP_INDEX_URL, sdir / "index.xml",
                        settings.sitemap_cache_days, refresh).decode("utf-8", "replace")
    sub_urls = []
    for loc in LOC_RE.findall(index):
        m = SITEMAP_NO_RE.search(loc)
        if m and int(m.group(1)) in CENTRAL_SITEMAP_NUMBERS:
            sub_urls.append((int(m.group(1)), loc))
    if not sub_urls:
        raise SitemapError("Sitemap index has no central sitemap")

    id_to_url: dict[str, str] = {}
    for number, sub_url in sorted(sub_urls):
        body = _cached_get(client, sub_url, sdir / f"{number}.xml",
                           settings.sitemap_cache_days, refresh).decode("utf-8", "replace")
        for loc in LOC_RE.findall(body):
            if not loc.startswith(DETAIL_PREFIX):
                continue
            vbpl_id = vbpl_id_from_url(loc)
            if vbpl_id in id_to_url and id_to_url[vbpl_id] != loc:
                log.warning("Duplicate id %s with a different URL: %s", vbpl_id, loc)
            id_to_url.setdefault(vbpl_id, loc)

    out = id_to_url_path(settings)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(id_to_url, ensure_ascii=False, indent=0), encoding="utf-8")
    log.info("Wrote %d detail URLs to %s", len(id_to_url), out)
    return id_to_url


def load_id_to_url(settings: Settings) -> dict[str, str]:
    path = id_to_url_path(settings)
    if not path.exists():
        raise SitemapError(f"No {path} yet; run `ingest sitemap` first")
    return json.loads(path.read_text(encoding="utf-8"))
