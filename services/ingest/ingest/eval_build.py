"""Merge, sample, build the review file and build the HN&GĐ evaluation set (P2.4, B4.3).

Flow: candidates (map_question) -> dedupe -> choose_sample -> hngd-review.jsonl/.md (merged with the old review file)
-> project owner fills quyet_dinh -> build_eval -> eval/hon_nhan_gia_dinh.jsonl and data/eval/*.local.jsonl.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from ingest.eval_map import ArticleIndex, Candidate, so_hieu_key
from ingest.textnorm import slugify

LOAI_FLAGS = frozenset({"luat_cu_2000", "truoc_hieu_luc_2014", "mojibake"})
SEED_MAC_DINH = 20261127
NGUONG_CAT_DIEU_MD = 600     # characters of Điều shown in the md (also the Zalo/ALQAC source part)


# ---------------------------------------------------------------- read/write JSONL

def read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8-sig") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(path)


# ---------------------------------------------------------------- review file rows

def to_review_row(c: Candidate) -> dict:
    """One row in hngd-review.jsonl (exactly the fields of the plan, plus a few display fields)."""
    return {
        "cid": c.cid,
        "nguon": {"dataset": c.dataset, "revision": c.revision, "ids": c.ids, "split": c.split,
                  "license": c.license, "url": c.url},
        "trang_thai": c.trang_thai,
        "co": c.co,
        "mau_kiem": c.mau_kiem,
        "loai": c.loai,
        "do_kho": c.do_kho,
        "cau_hoi": c.cau_hoi,
        "can_cu": c.can_cu,
        "ly_do_bo": c.ly_do_bo,
        "n_nhan_pvi": c.n_nhan_pvi,
        "nhan_nguon": c.nhan_nguon,
        "doan_nguon": c.doan_nguon,
        "quyet_dinh": c.quyet_dinh,
        "ghi_chu": c.ghi_chu,
    }


# ---------------------------------------------------------------- dedupe and sampling

def dedupe(cands: list[Candidate]) -> list[Candidate]:
    """Merge questions with identical content within the same source. Key = slugify(cau_hoi)[:300].

    Legal bases are combined, source ids are merged, and the flag gop_trung (manual check) is set.
    """
    out: list[Candidate] = []
    pos_by_key: dict[tuple[str, str], int] = {}   # key -> position in out
    for c in cands:
        key = (c.source, slugify(c.cau_hoi)[:300])
        if not key[1] or key not in pos_by_key:
            if key[1]:
                pos_by_key[key] = len(out)
            out.append(c)
            continue
        i = pos_by_key[key]
        base = out[i]
        if base.trang_thai == "loai" and c.trang_thai != "loai":
            base, c = c, base          # prefer the version that still has a legal basis as the base
            out[i] = base
        _merge_into(base, c)
    return out


def _merge_into(base: Candidate, other: Candidate) -> None:
    """Merge two identical questions into base (legal bases, source ids, labels) and set the flag gop_trung."""
    base.ids = sorted(set(base.ids) | set(other.ids))
    seen = {(e["so_hieu"], e["dieu"]) for e in base.can_cu}
    base.can_cu += [e for e in other.can_cu if (e["so_hieu"], e["dieu"]) not in seen]
    base.nhan_nguon = list(dict.fromkeys(base.nhan_nguon + other.nhan_nguon))
    base.n_nhan_pvi = max(base.n_nhan_pvi, other.n_nhan_pvi)
    base.co = sorted(set(base.co) | {"gop_trung"})
    if base.trang_thai == "tu_dong_nhan":
        base.trang_thai = "can_kiem"


def choose_sample(cands: list[Candidate], frac: float = 0.2, min_n: int = 15,
                  seed: int = SEED_MAC_DINH) -> list[Candidate]:
    """Randomly pick 20% (at least 15) of the tu_dong_nhan items of each source for the project owner to check manually."""
    by_source: dict[str, list[Candidate]] = defaultdict(list)
    for c in cands:
        if c.trang_thai == "tu_dong_nhan":
            by_source[c.source].append(c)
    for src in sorted(by_source):
        pool = sorted(by_source[src], key=lambda c: c.cid)
        n = min(len(pool), max(min_n, math.ceil(frac * len(pool))))
        for c in random.Random(seed).sample(pool, n):
            c.mau_kiem = True
            c.trang_thai = "can_kiem"
    return cands


def merge_review(old: list[dict], new: list[dict]) -> list[dict]:
    """Merge the old review file into the new build, by cid.

    Keep the project owner's quyet_dinh and ghi_chu; if it is "sua", keep the edited can_cu. Flags and basis status come from the new DB.
    Items no longer in the new build move to the end with trang_thai = "khong_con".
    """
    old_by = {r["cid"]: r for r in old}
    new_cids = {r["cid"] for r in new}
    tinh_trang_db = {(e["so_hieu"], e["dieu"]): e["tinh_trang"] for r in new for e in r["can_cu"]}
    out: list[dict] = []
    for r in new:
        r = dict(r)
        o = old_by.get(r["cid"])
        if o is not None:
            r["ghi_chu"] = o.get("ghi_chu", "")
            if o.get("quyet_dinh") is not None:
                r["quyet_dinh"] = o["quyet_dinh"]
                if o["quyet_dinh"] == "sua":
                    r["can_cu"] = [dict(e, tinh_trang=tinh_trang_db.get((e["so_hieu"], e["dieu"]), e.get("tinh_trang")))
                                   for e in o["can_cu"]]
        out.append(r)
    for cid, o in old_by.items():
        if cid not in new_cids:
            out.append(dict(o, trang_thai="khong_con"))
    return out


# ---------------------------------------------------------------- build the evaluation set

def tap_of(item_id: str) -> str:
    """Deterministic by id: 30% dev (tuning parameters), 70% test (reporting)."""
    return "dev" if int(hashlib.sha1(item_id.encode("utf-8")).hexdigest(), 16) % 10 < 3 else "test"


def _item_id(cid: str, ids: list[str]) -> str:
    src, _, rest = cid.partition(":")
    if src == "zalo":
        return f"hngd-zalo-{rest[:10]}"
    if src == "pbgdpl":
        return f"hngd-pbgdpl-{rest}"
    if src == "alqac":
        folder, _, qid = rest.rpartition(":")
        return f"hngd-alqac-{slugify(folder + '_' + qid)}"
    raise ValueError(f"unrecognized cid: {cid}")


def _resolve(idx: ArticleIndex, so: str, dieu: str) -> tuple[str, str] | None:
    """Look up a basis in ArticleIndex. Return (canonical so_hieu from the DB, dieu) or None."""
    canon = idx.key_to_so_hieu.get(so_hieu_key(so))
    if canon is None or (canon, dieu) not in idx.articles:
        return None
    return canon, dieu


def _canon_can_cu(can_cu: list[dict], idx: ArticleIndex, where: str, problems: list[str]) -> list[dict]:
    out: list[dict] = []
    for e in can_cu:
        hit = _resolve(idx, str(e["so_hieu"]), str(e["dieu"]))
        if hit is None:
            problems.append(f"{where}: basis not found in DB: {e['so_hieu']} Điều {e['dieu']}")
            out.append({"so_hieu": e["so_hieu"], "dieu": str(e["dieu"]), **({"khoan": e["khoan"]} if e.get("khoan") else {})})
            continue
        item = {"so_hieu": hit[0], "dieu": hit[1]}
        if e.get("khoan"):
            item["khoan"] = str(e["khoan"])
        out.append(item)
    return out


def build_eval(review: list[dict], tu_soan: list[dict], idx: ArticleIndex, commit_sources: set[str],
               draft: bool) -> tuple[list[dict], list[dict], list[str]]:
    """Return (committed, local, problems). Does not write files.

    Drops entries with loai, khong_con and entries with quyet_dinh == "loai". A can_kiem entry with no decision is a blocking gate
    (problems), unless draft. Self-drafted questions go through the same basis check.
    """
    committed: list[dict] = []
    local: list[dict] = []
    problems: list[str] = []
    ids_seen: Counter[str] = Counter()

    def route(rec: dict, src: str) -> None:
        (committed if src in commit_sources else local).append(rec)

    for r in review:
        cid = r["cid"]
        if r["trang_thai"] in ("loai", "khong_con") or r.get("quyet_dinh") == "loai":
            continue
        qd = r.get("quyet_dinh")
        if qd not in (None, "dung", "sua", "loai"):
            problems.append(f"{cid}: invalid quyet_dinh: {qd!r}")
            continue
        chua_kiem = r["trang_thai"] == "can_kiem" and qd is None
        if chua_kiem and not draft:
            problems.append(f"{cid}: no decision yet (can_kiem)")   # blocking gate
            continue
        if not (r["trang_thai"] == "tu_dong_nhan" or qd in ("dung", "sua") or chua_kiem):
            continue
        item_id = _item_id(cid, r["nguon"]["ids"])
        ids_seen[item_id] += 1
        cach = "mau_ngau_nhien" if r.get("mau_kiem") else ("co_canh_bao" if r["trang_thai"] == "can_kiem" else "tu_dong")
        rec = {
            "id": item_id, "linh_vuc": idx.linh_vuc, "loai": r["loai"], "cau_hoi": r["cau_hoi"], "dap_an": "",
            "can_cu": _canon_can_cu(r["can_cu"], idx, item_id, problems),
            "do_kho": r["do_kho"], "ghi_chu": r.get("ghi_chu", ""), "nguon": r["nguon"],
            "kiem_tra": {"cach": cach, "quyet_dinh": qd}, "tap": tap_of(item_id),
        }
        route(rec, cid.split(":", 1)[0])

    for t in tu_soan:
        item_id = str(t["id"])
        ids_seen[item_id] += 1
        rec = {
            "id": item_id, "linh_vuc": t.get("linh_vuc", idx.linh_vuc), "loai": t["loai"], "cau_hoi": t["cau_hoi"],
            "dap_an": t.get("dap_an", ""),
            "can_cu": _canon_can_cu(t.get("can_cu", []), idx, item_id, problems),
            "do_kho": t.get("do_kho", "trung_binh"), "ghi_chu": t.get("ghi_chu", ""),
            "nguon": {"dataset": "tu_soan", "revision": None, "ids": [item_id], "split": None,
                      "license": "nội bộ", "url": None},
            "kiem_tra": {"cach": "tu_soan", "quyet_dinh": "dung"}, "tap": tap_of(item_id),
        }
        route(rec, "tu_soan")

    for item_id, n in ids_seen.items():
        if n > 1:
            problems.append(f"duplicate id: {item_id} ({n} times)")
    return committed, local, problems


# ---------------------------------------------------------------- summary report

def summarize(raw_counts: dict[str, int], rows: list[dict]) -> list[dict]:
    """Per-source table: raw, after dedupe, with in-scope labels, auto-accepted, needs review, dropped (with reasons)."""
    out = []
    for src in raw_counts:
        mine = [r for r in rows if r["cid"].startswith(src + ":") and r["trang_thai"] != "khong_con"]
        reasons: Counter[str] = Counter()
        for r in mine:
            if r["trang_thai"] == "loai":
                keys = {x.split(":", 1)[0] for x in r["ly_do_bo"]} | (set(r["co"]) & LOAI_FLAGS)
                reasons.update(keys)
        out.append({
            "nguon": src,
            "tho": raw_counts[src],
            "sau_gop": len(mine),
            "co_nhan_pvi": sum(1 for r in mine if r["n_nhan_pvi"] > 0),
            "tu_dong_nhan": sum(1 for r in mine if r["trang_thai"] == "tu_dong_nhan"),
            "can_kiem": sum(1 for r in mine if r["trang_thai"] == "can_kiem"),
            "loai": sum(1 for r in mine if r["trang_thai"] == "loai"),
            "ly_do_loai": dict(reasons.most_common()),
        })
    return out


def coverage(rows: list[dict], so_hieus: list[str]) -> dict[str, int]:
    """Number of questions (not dropped) pointing to each in-scope document."""
    cids: dict[str, set[str]] = {so: set() for so in so_hieus}
    for r in rows:
        if r["trang_thai"] in ("loai", "khong_con") or r.get("quyet_dinh") == "loai":
            continue
        for e in r["can_cu"]:
            if e["so_hieu"] in cids:
                cids[e["so_hieu"]].add(r["cid"])
    return {so: len(v) for so, v in cids.items()}


def _cat(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n] + " …"


def render_md(rows: list[dict], summary: list[dict], cover: dict[str, int], idx: ArticleIndex,
              meta: dict[str, Any]) -> str:
    """hngd-review.md for reading: summary table and the can_kiem entries (including the random sample)."""
    lines: list[str] = [
        f"# Evaluation-set review queue: {idx.linh_vuc}",
        "",
        f"Seed: {meta['seed']} | Sample rate: {meta['frac']} (minimum {meta['min_n']}) | "
        f"PBGDPL with unknown year: {meta['khong_ro_nam']}",
        "",
        "The project owner fills `quyet_dinh` (dung | sua | loai) and `ghi_chu` in `hngd-review.jsonl` for every can_kiem entry.",
        "",
        "## Summary by source",
        "",
        "| source | raw | after dedupe | with in-scope labels | auto-accepted | needs review | dropped |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summary:
        lines.append(f"| {s['nguon']} | {s['tho']} | {s['sau_gop']} | {s['co_nhan_pvi']} | "
                     f"{s['tu_dong_nhan']} | {s['can_kiem']} | {s['loai']} |")
    lines += ["", "## Reasons for dropping", ""]
    for s in summary:
        lines.append(f"- **{s['nguon']}**: " + (", ".join(f"{k} {v}" for k, v in s["ly_do_loai"].items()) or "none"))
    lines += ["", "## Coverage by document (questions not dropped)", "", "| so_hieu | number of questions | note |", "|---|---:|---|"]
    for so, n in cover.items():
        lines.append(f"| {so} | {n} | {'**0 questions, needs manual drafting**' if n == 0 else ''} |")

    todo = [r for r in rows if r["trang_thai"] == "can_kiem" and r.get("quyet_dinh") is None]
    lines += ["", f"## Items to check ({len(todo)} items without a decision)", ""]
    for r in todo:
        co_str = ", ".join(r["co"]) + (", random sample" if r.get("mau_kiem") else "")
        lines += [f"### [{r['trang_thai']}] {r['cid']} ({co_str})", "",
                  f"**Question:** {r['cau_hoi']}", "",
                  f"**Source labels:** {'; '.join(r['nhan_nguon']) or 'none'}", "",
                  "**Mapped bases:**"]
        if not r["can_cu"]:
            lines.append("- (none)")
        for e in r["can_cu"]:
            ref = idx.articles.get((e["so_hieu"], e["dieu"]))
            lines.append(f"- {e['so_hieu']} Điều {e['dieu']}"
                         + (f" khoản {e['khoan']}" if e.get("khoan") else "")
                         + f" | status: {e['tinh_trang']} | match: {e.get('do_khop')}")
            if ref is not None:
                dieu_flat = ref.noi_dung.replace("\n", " / ")
                lines += ["", f"  Điều in DB: {_cat(dieu_flat, NGUONG_CAT_DIEU_MD)}"]
        if r.get("doan_nguon"):
            # PBGDPL: already ±300 characters around the citation; Zalo/ALQAC: first 600 characters of the Điều from the source
            doan = r["doan_nguon"] if r["cid"].startswith("pbgdpl:") else _cat(r["doan_nguon"], NGUONG_CAT_DIEU_MD)
            lines += ["", f"**Source passage:** {doan}"]
        lines += ["", f"**Source URL:** {r['nguon'].get('url') or 'none'}", "", "---", ""]
    return "\n".join(lines)
