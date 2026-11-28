"""P1.2 (automatic part): find the effect-making and guidance documents around the scope, and check their status on vbpl.vn.

The result is only a list of CANDIDATES for the project owner to verify manually (plan §5). This module does not conclude on legal effect.
Every request to vbpl.vn goes through VbplClient (delay, robots.txt, path blocking) and uses the raw cache.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
from bs4 import BeautifulSoup

from ingest.config import Settings
from ingest.crawl import CrawlError, crawl_document, raw_path_for
from ingest.hf_dataset import load_manifest, load_metadata, load_relationships
from ingest.http import ForbiddenUrlError, VbplClient
from ingest.metadata import LEGAL_FORCE_TO_STATUS, doc_meta_from_page, normalize_status
from ingest.relations import EFFECT_TYPES, GUIDANCE_TYPES, Edge, edges_touching
from ingest.rsc import RscError, VbplPage, parse_vbpl_page
from ingest.scope import load_scope
from ingest.sitemap import load_id_to_url
from ingest.textnorm import none_if_blank

log = logging.getLogger(__name__)

EFFECT_VERB_RE = re.compile(r"(sửa đổi|bổ sung|bãi bỏ|thay thế|hết hiệu lực|thay cụm từ)", re.I)
ARTICLE_REF_RE = re.compile(r"(?:(?:điểm\s+[a-zđ]\s+)?khoản\s+\d+[a-zđ]?\s+)?Điều\s+\d+[a-zđ]?", re.I)


def find_effect_candidates(rels: pd.DataFrame, seeds: set[str], max_depth: int = 2) -> dict[str, tuple[int, list[Edge]]]:
    found: dict[str, tuple[int, list[Edge]]] = {}
    frontier = set(seeds)
    for depth in range(1, max_depth + 1):
        new: set[str] = set()
        for e in edges_touching(rels, frontier):
            if e.dich in frontier and e.loai in EFFECT_TYPES and e.nguon not in seeds:
                if e.nguon not in found:
                    found[e.nguon] = (depth, []); new.add(e.nguon)
                if e not in found[e.nguon][1]:
                    found[e.nguon][1].append(e)
        frontier = new
        if not frontier: break
    return found


def find_guidance_candidates(rels, seeds, exclude) -> dict[str, list[Edge]]:
    out: dict[str, list[Edge]] = {}
    for e in edges_touching(rels, seeds):
        if e.dich in seeds and e.loai in GUIDANCE_TYPES and e.nguon not in seeds and e.nguon not in exclude:
            out.setdefault(e.nguon, []).append(e)
    return out


def new_docs_in_sitemap(id_to_url, meta_ids: set[str], keywords) -> list[tuple[str, str]]:
    return sorted((i, u) for i, u in id_to_url.items()
                  if i not in meta_ids and any(k in u.rsplit("/", 1)[-1] for k in keywords))


def effect_hints(actor_content_html: str, target_so_hieu: str, window: int = 40) -> list[str]:
    """Hints (NOT conclusions): paragraphs of the effect-making document that mention the affected document's number,
    plus up to `window` following paragraphs that contain an effect verb + 'Điều N'. Stop at the 'Điều N.' heading of the effect-making document itself."""
    paras = [" ".join(p.get_text(" ").split()) for p in BeautifulSoup(actor_content_html, "lxml").find_all("p")]
    out, i = [], 0
    while i < len(paras):
        if target_so_hieu in paras[i]:
            out.append(paras[i])
            for p in paras[i + 1:i + 1 + window]:
                if re.match(r"^Điều\s+\d+[a-zđ]?\.", p): break
                if EFFECT_VERB_RE.search(p) and ARTICLE_REF_RE.search(p): out.append("  " + p)
        i += 1
    return out[:80]


@dataclass
class PageCheck:
    vbpl_id: str
    url: str | None = None
    da_tai: bool = False
    loi: str | None = None
    so_hieu: str | None = None
    ten: str | None = None
    loai_goc: str | None = None
    eff_code: str | None = None
    eff_name: str | None = None
    tinh_trang: str | None = None
    ngay_hieu_luc: date | None = None
    ngay_het_hieu_luc: date | None = None
    legal_force: str | None = None
    khop_legal_force: bool | None = None
    has_clause_relation: bool | None = None
    hf_so_hieu: str | None = None
    hf_ten: str | None = None
    hf_tinh_trang: str | None = None
    khop_hf: bool | None = None


def check_page(client: VbplClient, settings: Settings, vbpl_id: str, url: str | None,
               meta: dict[str, Any] | None, fetch: bool) -> tuple[PageCheck, VbplPage | None]:
    """Download (or read the cache of) the detail page and compare it with the HF dataset metadata.

    `meta` is the dataset's metadata row (dict), or None if the dataset does not have this document.
    Errors do not stop the whole run: they are recorded in `loi`.
    """
    pc = PageCheck(vbpl_id=vbpl_id, url=url)
    if meta is not None:
        pc.hf_so_hieu = none_if_blank(meta.get("so_ky_hieu"))
        pc.hf_ten = none_if_blank(meta.get("title"))
        pc.hf_tinh_trang = normalize_status(None, none_if_blank(meta.get("tinh_trang_hieu_luc")))
    if not url:
        pc.loi = "Not in the central sitemap"
        return pc, None
    path = raw_path_for(settings, vbpl_id)
    if not path.exists() and not fetch:
        pc.loi = "No cache yet and running with --no-fetch"
        return pc, None
    try:
        crawl_document(client, settings, vbpl_id, url)
        page = parse_vbpl_page(path.read_text(encoding="utf-8"))
    except (CrawlError, ForbiddenUrlError, RscError, httpx.HTTPError) as exc:
        pc.loi = str(exc)
        return pc, None

    dm = doc_meta_from_page(page)
    pc.da_tai = True
    pc.so_hieu = dm.so_hieu
    pc.ten = dm.ten
    pc.loai_goc = dm.loai_goc
    pc.eff_code = dm.tinh_trang_goc
    pc.eff_name = dm.tinh_trang_ten
    pc.tinh_trang = dm.tinh_trang
    pc.ngay_hieu_luc = dm.ngay_hieu_luc
    pc.ngay_het_hieu_luc = dm.ngay_het_hieu_luc
    pc.legal_force = dm.legal_force
    pc.khop_legal_force = LEGAL_FORCE_TO_STATUS.get(dm.legal_force) == dm.tinh_trang
    pc.has_clause_relation = dm.has_clause_relation
    pc.khop_hf = pc.hf_tinh_trang == dm.tinh_trang
    return pc, page


def suggest_action(pc: PageCheck, vai: str) -> str:
    """Suggestion for the project owner based on the status on the page. Only a suggestion.
    The returned labels are Vietnamese status values and are kept as-is."""
    if vai == "huong_dan":
        return "Chủ dự án quyết"
    if pc.loi:
        return "Cần xem tay"
    t = pc.tinh_trang
    if t in {"con_hieu_luc", "het_hieu_luc_mot_phan"}:
        return "Đề xuất đưa vào"
    if t == "chua_co_hieu_luc":
        return "Đề xuất (chưa có hiệu lực, ghi ngày)"
    if t == "het_hieu_luc":
        return "Không đưa (đã hết hiệu lực)"
    return "Cần xem tay"


def _cell(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return lines


def _edge_text(edges: list[Edge]) -> str:
    return "; ".join(f"[{e.nhan_goc}] → {e.dich} ({e.loai})" for e in edges)


def run_discover(scope_name: str, settings: Settings, depth: int = 2, max_fetch: int = 60,
                 fetch: bool = True) -> Path:
    """Chạy discover cho một phạm vi. Ghi data/discover/<ma>-<thời điểm>.json và .md; trả về đường dẫn .md."""
    scope = load_scope(scope_name)
    rels = load_relationships(settings)
    meta_df = load_metadata(settings)
    manifest = load_manifest(settings)
    id_to_url = load_id_to_url(settings)
    meta_by_id = {str(r["id"]): r for r in meta_df.drop_duplicates("id").to_dict("records")}
    seeds = set(scope.ids)

    effect = find_effect_candidates(rels, seeds, depth)
    guidance = find_guidance_candidates(rels, seeds, exclude=set(effect))
    # Effect candidates first (by depth, then id), then guidance candidates; max_fetch applies to candidates
    cand_items = sorted(effect.items(), key=lambda kv: (kv[1][0], kv[0]))
    guide_items = sorted(guidance.items())
    ordered = [(vid, "tac_dong") for vid, _ in cand_items] + [(vid, "huong_dan") for vid, _ in guide_items]

    scope_pages: dict[str, PageCheck] = {}
    cand_pages: dict[str, VbplPage] = {}
    scope_rows: list[dict[str, Any]] = []
    cand_rows: list[dict[str, Any]] = []
    with VbplClient(settings) as client:
        for doc in scope.van_ban:
            url = doc.url or id_to_url.get(doc.vbpl_id)
            pc, _ = check_page(client, settings, doc.vbpl_id, url, meta_by_id.get(doc.vbpl_id), fetch)
            scope_pages[doc.vbpl_id] = pc
            scope_rows.append({"vai_tro": doc.vai_tro, "so_hieu_phạm_vi": doc.so_hieu,
                               "da_xac_minh_dieu": doc.da_xac_minh_dieu, "page": pc})
            if pc.loi:
                log.error("Scope document %s error: %s", doc.vbpl_id, pc.loi)

        for idx, (vid, vai) in enumerate(ordered):
            if idx < max_fetch:
                pc, page = check_page(client, settings, vid, id_to_url.get(vid),
                                      meta_by_id.get(vid), fetch)
            else:
                pc, page = PageCheck(vbpl_id=vid, url=id_to_url.get(vid), loi="skipped due to --max-fetch"), None
            if page is not None:
                cand_pages[vid] = page
            edges = effect[vid][1] if vai == "tac_dong" else guidance[vid]
            depth_of = effect[vid][0] if vai == "tac_dong" else None
            cand_rows.append({"vai": vai, "do_sau": depth_of, "edges": edges, "pc": pc,
                              "goi_y": suggest_action(pc, vai)})

    # Article-level hints: only for effect candidates that were downloaded, and for each in-scope document
    hints: list[dict[str, Any]] = []
    for row in cand_rows:
        if row["vai"] != "tac_dong" or row["pc"].vbpl_id not in cand_pages:
            continue
        actor = cand_pages[row["pc"].vbpl_id]
        for doc in scope.van_ban:
            lines = effect_hints(actor.content_html or "", doc.so_hieu)
            if lines:
                hints.append({"tac_dong": row["pc"].vbpl_id, "bi_tac_dong": doc.vbpl_id,
                              "so_hieu_bi_tac_dong": doc.so_hieu, "dong": lines})

    scope_effects = list(dict.fromkeys(
        e for e in edges_touching(rels, seeds) if e.nguon in seeds and e.loai in EFFECT_TYPES))
    counts = {d.vbpl_id: Counter(e.loai for e in edges_touching(rels, {d.vbpl_id})) for d in scope.van_ban}
    unmapped = Counter(e.nhan_goc for e in edges_touching(rels, seeds) if e.loai == "khac")
    new_in_sitemap = new_docs_in_sitemap(id_to_url, set(meta_by_id), scope.tu_khoa_slug)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = settings.data_dir / "discover"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{scope.ma}-{stamp}.json"
    md_path = out_dir / f"{scope.ma}-{stamp}.md"

    payload = {
        "ma": scope.ma, "tao_luc": stamp, "manifest": manifest,
        "phạm_vi": [{**r, "page": asdict(r["page"])} for r in scope_rows],
        "ung_vien": [{"vai": r["vai"], "do_sau": r["do_sau"], "goi_y": r["goi_y"],
                      "edges": [asdict(e) for e in r["edges"]], "trang": asdict(r["pc"])} for r in cand_rows],
        "tac_dong_pham_vi": [asdict(e) for e in scope_effects],
        "goi_y_muc_dieu": hints,
        "nhan_chua_anh_xa": dict(unmapped),
        "sitemap_moi": new_in_sitemap,
    }
    json_path.write_text(json.dumps(payload, default=str, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(_render_markdown(scope, scope_rows, cand_rows, scope_effects, counts, unmapped,
                                        new_in_sitemap, hints, manifest, stamp), encoding="utf-8")
    log.info("Wrote %s and %s", md_path, json_path)
    return md_path


def _render_markdown(scope: Any, scope_rows, cand_rows, scope_effects, counts, unmapped,
                     new_in_sitemap, hints, manifest, stamp) -> str:
    L: list[str] = [f"# Discover for scope {scope.ma}: {scope.ten}", "",
                    f"Created at: {stamp}. This is a LIST OF CANDIDATES for the project owner to verify manually. It is not a conclusion about legal effect.",
                    "", "## 1. Documents in scope", ""]
    rows = []
    for r in scope_rows:
        pc: PageCheck = r["page"]
        rows.append([pc.vbpl_id, r["so_hieu_phạm_vi"], pc.so_hieu, pc.ten,
                     f"{pc.eff_code} / {pc.eff_name}",
                     f"{pc.ngay_hieu_luc or ''} – {pc.ngay_het_hieu_luc or ''}",
                     pc.legal_force, pc.hf_tinh_trang,
                     f"HF={pc.khop_hf}; legalForce={pc.khop_legal_force}",
                     pc.has_clause_relation, pc.url, pc.loi or "", ""])
    L += _table(["vbpl_id", "number (scope)", "number (page)", "title", "effStatus code/name",
                 "effective from–to", "legalForce", "dataset status", "matches?", "hasClauseRelation",
                 "URL", "error", "Manual check"], rows)

    L += ["", "## 2. Effect-making documents (candidates)", ""]
    rows = [[r["do_sau"], r["pc"].vbpl_id, r["pc"].so_hieu, r["pc"].ten, _edge_text(r["edges"]),
             r["pc"].tinh_trang, r["goi_y"], r["pc"].loi or ""]
            for r in cand_rows if r["vai"] == "tac_dong"]
    L += _table(["depth", "vbpl_id", "number (page)", "title", "relation (original label → target)",
                 "page status", "suggestion", "error"], rows)

    L += ["", "## 3. Guidance documents (candidates, project owner decides)", ""]
    rows = [[r["pc"].vbpl_id, r["pc"].so_hieu, r["pc"].ten, _edge_text(r["edges"]),
             r["pc"].tinh_trang, r["goi_y"], r["pc"].loi or ""]
            for r in cand_rows if r["vai"] == "huong_dan"]
    L += _table(["vbpl_id", "number (page)", "title", "relation (original label → target)",
                 "page status", "suggestion", "error"], rows)

    L += ["", "## 4. Effects caused by documents in scope", ""]
    rows = [[e.nguon, e.loai, e.nhan_goc, e.dich] for e in scope_effects]
    L += _table(["effect-making document (source)", "type", "original label", "affected document (target)"], rows)

    L += ["", "## 5. Number of edges by type for each document in scope", ""]
    rows = [[d, ", ".join(f"{k}={v}" for k, v in sorted(c.items()))] for d, c in counts.items()]
    L += _table(["vbpl_id", "number of edges by type"], rows)

    L += ["", "## 6. Unmapped labels (relations touching the scope)", ""]
    L += _table(["original label", "number of edges"], [[k, v] for k, v in unmapped.most_common()])

    L += ["", "## 7. New documents on the sitemap after the dataset snapshot (keyword match)", ""]
    L += _table(["vbpl_id", "URL"], [[i, u] for i, u in new_in_sitemap])

    L += ["", "## 8. Article-level hints", "",
          f"Number of hint lines: {sum(len(h['dong']) for h in hints)}.",
          "These are only hints from string search and keywords, NOT conclusions. The original text must be read.", ""]
    for h in hints:
        L.append(f"### {h['tac_dong']} → {h['so_hieu_bi_tac_dong']} (vbpl_id {h['bi_tac_dong']})")
        L += [f"- {line}" for line in h["dong"]]
        L.append("")

    L += ["", "## 9. Nguồn dữ liệu", "",
          f"- Dataset: {manifest['dataset']}, licence CC BY 4.0 (credit the source when reusing).",
          "- Metadata and relations come from the Hugging Face dataset above, pinned by commit (manifest):"]
    for name, info in manifest["files"].items():
        L.append(f"  - {name}: commit {info.get('x_repo_commit')}, downloaded at {info.get('downloaded_at')}, "
                 f"sha256 {info.get('sha256')}")
    L.append("- Detail pages: vbpl.vn (downloaded with delays, raw cache in data/raw/vbpl).")
    return "\n".join(L) + "\n"
