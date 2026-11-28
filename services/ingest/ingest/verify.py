"""Post-load checks (wave 7): compare the verbatim text of each Điều in the DB with raw, and the number of Điều with a re-parse of raw.

Checks only; does not change the parser or the data. FAIL results are reported verbatim so the reviewer can look at them.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import psycopg
from bs4 import BeautifulSoup

from ingest.config import Settings
from ingest.provisions import parse_provisions
from ingest.rsc import parse_vbpl_page
from ingest.textnorm import compact

HEADING_GAP_RE = re.compile(r"^(Phần|PHẦN|Chương|CHƯƠNG|Mục|MỤC)")


def longest_prefix(hay: str, needle: str) -> int:
    """Length of the longest prefix of needle that occurs in hay (binary search)."""
    lo, hi = 0, len(needle)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if needle[:mid] in hay:
            lo = mid
        else:
            hi = mid - 1
    return lo


def check_article(raw_compact: str, article_text: str, next_heading: str | None) -> tuple[bool, str]:
    """Compare the verbatim text, ignoring whitespace: the Điều must be one continuous segment of raw, and right after it
    (except a Chương/Mục/Phần heading) must come the next Điều heading -> nothing missing, nothing extra."""
    a = compact(article_text)
    idx = raw_compact.find(a)
    if idx < 0:
        return False, f"verbatim text not found; matches {longest_prefix(raw_compact, a)}/{len(a)} leading characters"
    if next_heading is None:
        return True, "match (last Điều: tail not checked)"
    end = idx + len(a)
    j = raw_compact.find(compact(next_heading), end)
    if j < 0:
        return False, "next Điều heading not found"
    gap = raw_compact[end:j]
    if gap and not HEADING_GAP_RE.match(gap):
        return False, f"thiếu (missing) content between this Điều and the next one: {gap[:80]!r}"
    return True, "match"


@dataclass(frozen=True)
class DieuRow:
    van_ban_id: int
    vbpl_id: str
    so_hieu: str
    raw_path: str | None
    nguon_url: str | None
    dieu_so: str
    lan_xuat_hien: int
    noi_dung: str
    next_heading: str | None


@dataclass(frozen=True)
class CheckResult:
    vbpl_id: str
    so_hieu: str
    dieu_so: str
    lan_xuat_hien: int
    ok: bool
    chi_tiet: str
    nguon_url: str | None
    noi_dung: str


@dataclass(frozen=True)
class StructureResult:
    vbpl_id: str
    so_hieu: str
    so_dieu_db: int
    so_dieu_raw: int | None
    ok: bool
    chi_tiet: str


@dataclass
class VerifyReport:
    che_do: str                                   # description of the check mode (sample or all)
    n: int
    seed: int | None
    structure: list[StructureResult] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)   # every Điều checked verbatim
    mau: list[CheckResult] = field(default_factory=list)      # sample of n Điều for manual comparison (always present)
    tong_dieu: int = 0

    @property
    def so_fail(self) -> int:
        return sum(not s.ok for s in self.structure) + sum(not c.ok for c in self.checks)


def _load_raw(settings: Settings, raw_path: str | None) -> tuple[str, int] | None:
    """(compact string of the full raw text, number of Điều re-parsed). None if there is no raw file."""
    if not raw_path:
        return None
    path = settings.data_dir / raw_path
    if not path.exists():
        return None
    page = parse_vbpl_page(path.read_text(encoding="utf-8"))
    content = page.content_html or ""
    so_dieu = len(parse_provisions(content).articles)
    text = compact(BeautifulSoup(content, "lxml").get_text(" "))
    return text, so_dieu


def run_verify(conn: psycopg.Connection, settings: Settings, n: int = 20, seed: int | None = None,
               check_all: bool = False) -> VerifyReport:
    """Check every in-scope document (trong_pham_vi=true). Structure: compare the number of Điều. Verbatim: a sample of n Điều
    (or all of them if check_all). The sample is drawn from the pool of all Điều, using random.Random(seed)."""
    che_do = "all Điều" if check_all else f"sample of {n} Điều"
    report = VerifyReport(che_do=che_do, n=n, seed=seed)

    docs = conn.execute("SELECT id, vbpl_id, so_hieu, raw_path, nguon_url FROM van_ban "
                        "WHERE trong_pham_vi ORDER BY vbpl_id").fetchall()
    pool: list[DieuRow] = []
    raw_cache: dict[str, tuple[str, int] | None] = {}
    for van_ban_id, vbpl_id, so_hieu, raw_path, nguon_url in docs:
        rows = conn.execute("SELECT dieu_so, lan_xuat_hien, noi_dung FROM dieu_khoan "
                            "WHERE van_ban_id = %s ORDER BY thu_tu", (van_ban_id,)).fetchall()
        raw = _load_raw(settings, raw_path)
        raw_cache[vbpl_id] = raw
        if raw is None:
            report.structure.append(StructureResult(vbpl_id, so_hieu or "", len(rows), None, False,
                                                    f"no raw file {raw_path}"))
        else:
            so_raw = raw[1]
            ok = so_raw == len(rows)
            report.structure.append(StructureResult(vbpl_id, so_hieu or "", len(rows), so_raw, ok,
                                                    "match" if ok else "number of Điều in DB differs from the re-parse of raw"))
        for i, (dieu_so, lan, noi_dung) in enumerate(rows):
            next_heading = rows[i + 1][2].split("\n", 1)[0] if i + 1 < len(rows) else None
            pool.append(DieuRow(van_ban_id, vbpl_id, so_hieu or "", raw_path, nguon_url, dieu_so, lan,
                                noi_dung, next_heading))

    report.tong_dieu = len(pool)
    rng = random.Random(seed)
    idx_mau = rng.sample(range(len(pool)), min(n, len(pool)))
    idx_kiem = range(len(pool)) if check_all else idx_mau

    results: dict[int, CheckResult] = {}
    for i in idx_kiem:
        d = pool[i]
        raw = raw_cache.get(d.vbpl_id)
        if raw is None:
            ok, detail = False, "no raw file"
        else:
            ok, detail = check_article(raw[0], d.noi_dung, d.next_heading)
        results[i] = CheckResult(d.vbpl_id, d.so_hieu, d.dieu_so, d.lan_xuat_hien, ok, detail,
                                 d.nguon_url, d.noi_dung)
    report.checks = [results[i] for i in sorted(results)]
    report.mau = [results[i] for i in idx_mau]
    return report


def render_markdown(report: VerifyReport, stamp: str) -> str:
    """Content of the file data/verify/verify-<stamp>.md: structure table, verbatim table, and sample verbatim texts from the DB."""
    lines = [
        f"# P1 load check (verify) — {stamp}",
        "",
        f"- Mode: {report.che_do}; n = {report.n}; seed = {report.seed}",
        f"- Total Điều in the DB (in-scope documents): {report.tong_dieu}",
        f"- Number of failures (FAIL): {report.so_fail}",
        "",
        "## Structure (number of Điều in the DB and re-parsed from raw)",
        "",
        "| Số hiệu | vbpl_id | Điều in DB | Điều re-parsed | Result | Detail |",
        "|---|---|---|---|---|---|",
    ]
    for s in report.structure:
        kq = "PASS" if s.ok else "FAIL"
        lines.append(f"| {s.so_hieu} | {s.vbpl_id} | {s.so_dieu_db} | {s.so_dieu_raw} | {kq} | {s.chi_tiet} |")

    lines += ["", "## Verbatim text (each Điều checked)", "",
              "| Số hiệu | vbpl_id | Điều | Result | Detail | URL |", "|---|---|---|---|---|---|"]
    for c in report.checks:
        kq = "PASS" if c.ok else "FAIL"
        dieu = c.dieu_so if c.lan_xuat_hien == 1 else f"{c.dieu_so} (occurrence {c.lan_xuat_hien})"
        lines.append(f"| {c.so_hieu} | {c.vbpl_id} | {dieu} | {kq} | {c.chi_tiet} | {c.nguon_url or ''} |")

    lines += ["", f"## Verbatim text of {len(report.mau)} sample Điều from the DB (for manual comparison on vbpl.vn)", ""]
    for c in report.mau:
        lines += [f"### {c.so_hieu} — Điều {c.dieu_so}" + (f" (occurrence {c.lan_xuat_hien})" if c.lan_xuat_hien > 1 else ""),
                  f"Source: {c.nguon_url or 'unknown'}", "", "```text", c.noi_dung, "```", ""]
    return "\n".join(lines)


def write_report(report: VerifyReport, data_dir: Path) -> Path:
    """Write data/verify/verify-<stamp>.md and return its path."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = data_dir / "verify"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"verify-{stamp}.md"
    path.write_text(render_markdown(report, stamp), encoding="utf-8")
    return path
