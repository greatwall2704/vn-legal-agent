"""Write the evaluation report to data/eval/runs: full JSON and Markdown for reading."""
from __future__ import annotations

import json
from pathlib import Path

NHOM_TEN = {"loai": "Type", "do_kho": "Difficulty", "nguon": "Source", "tap": "Split", "so_hieu": "Document (correct legal basis)"}


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _ci(ci: list[float]) -> str:
    return f"[{ci[0] * 100:.1f}, {ci[1] * 100:.1f}]"


def _cau_truot(recs: list[dict], limit: int = 15) -> list[dict]:
    """Missed questions: the correct legal basis is not in the top-5 chunks."""
    return [r for r in recs if r["rank"] is None or r["rank"] > 5][:limit]


def _md_truot(recs: list[dict]) -> list[str]:
    out = ["| # | id | Question (first 100 characters) | Correct legal basis | Top-3 returned (★ = correct) |",
           "|---|---|---|---|---|"]
    for i, r in enumerate(_cau_truot(recs), 1):
        gold = set(r["gold"])
        can_cu = "; ".join(f"{s} Điều {d}" for s, d in r["can_cu"])
        top = "<br>".join(
            f"{j}. {'★ ' if t['dieu_khoan_id'] in gold else ''}{t['trich_dan']} · {t['tinh_trang']} · {t['score']}"
            for j, t in enumerate(r["top"][:3], 1))
        cau = r["cau_hoi"][:100].replace("|", "/").replace("\n", " ")
        out.append(f"| {i} | {r['id']} | {cau} | {can_cu} | {top} |")
    if not out[2:]:
        out.append("| - | - | none | - | - |")
    return out


def render_markdown(result: dict, json_name: str) -> str:
    m = result["meta"]
    cfgs = list(result["configs"])
    primary = m["primary"]
    tieu_de = "# Retrieval evaluation" + (" — DRAFT (not yet reviewed by the project owner)" if m["draft"] else "")
    lines: list[str] = [tieu_de, "",
                        f"- Start time: {m['thoi_gian']} (total {m['tong_thoi_gian_s']} s, embedding questions {m['embed_s']} s)",
                        f"- Commit: `{m['commit']}`",
                        f"- Collection: `{m['collection']}` ({m['n_points']} point), embed_text_mode: `{m['text_mode']}`",
                        f"- Embed: `{m['embed_model']}`; rerank: `{m['rerank_model']}`",
                        f"- max_length: doc {m['doc_max_length']}, query {m['query_max_length']}, rerank {m['rerank_max_length']}; "
                        f"rerank candidates: {m['rerank_candidates']}; top-k: {m['top_k']}",
                        f"- Legal-status mode (status_mode): `{m['status_mode']}`; status filter: {m['tinh_trang_loc'] or 'no filter'}; "
                        f"legal field: {m['linh_vuc']}",
                        f"- Split: `{m['tap']}`; limit: {m['limit'] or 'none'}; N (denominator): **{m['n']}**",
                        f"- Merge by Article (dedup_dieu): **{'on' if m.get('dedup_dieu') else 'off'}**",
                        f"- Evaluation set files: {', '.join(f'`{f}`' for f in m['files'])}",
                        f"- Total lines read: {result['tong_dong_file']}; number of questions per split (all files): {result['so_cau_theo_tap']}",
                        ""]

    lines += ["## Excluded from the denominator", ""]
    lines.append(f"- Excluded by legal effect (status_mode `{m['status_mode']}`): **{len(result['loai_bo'])}** questions")
    for x in result["loai_bo"][:50]:
        lines.append(f"  - `{x['id']}` ({x['loai']}, split {x['tap']}): {x['ly_do']}")
    if not result["loai_bo"]:
        lines.append("  - No question was excluded by legal effect.")
    lines.append(f"- Skipped when reading files: {len(result['bo_qua_khi_doc'])} lines")
    for bid, ly in result["bo_qua_khi_doc"][:30]:
        lines.append(f"  - `{bid}`: {ly}")
    if len(result["bo_qua_khi_doc"]) > 30:
        lines.append(f"  - ... {len(result['bo_qua_khi_doc']) - 30} more lines")
    lines.append("")

    lines += ["## Overall metrics", "",
              "| Config | N | Recall@5 | CI95 Recall@5 | Recall@10 | MRR@10 | Full recall@10 | p50 ms | p95 ms | Run time (s) | Rerank cache (hit/new) |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in cfgs:
        t = result["configs"][c]["tong"]
        cache = result["configs"][c]["cache"]
        cache_s = f"{cache['hit']}/{cache['miss']}" if cache else "-"
        lines.append(f"| `{c}`{' (primary)' if c == primary else ''} | {t['n']} | {_pct(t['recall@5'])} | {_ci(t['recall@5_ci95'])} | "
                     f"{_pct(t['recall@10'])} | {t['mrr@10']:.3f} | {_pct(t['recall10_full_mean'])} | {t['p50_ms']} | "
                     f"{t['p95_ms']} | {result['configs'][c]['wall_s']} | {cache_s} |")
    lines.append("")

    for nhom in ("loai", "do_kho", "nguon", "tap", "so_hieu"):
        lines += [f"## By {NHOM_TEN[nhom].lower()}", "",
                  "| " + NHOM_TEN[nhom] + " | n | " + " | ".join(f"R@5 / MRR@10 `{c}`" for c in cfgs) + " |",
                  "|---|---|" + "---|" * len(cfgs)]
        for g in result["configs"][primary]["nhom"][nhom]:
            n = result["configs"][primary]["nhom"][nhom][g]["n"]
            cells = []
            for c in cfgs:
                s = result["configs"][c]["nhom"][nhom].get(g)
                cells.append(f"{_pct(s['recall@5'])} / {s['mrr@10']:.3f}" if s else "-")
            lines.append(f"| {g} | {n} | " + " | ".join(cells) + " |")
        lines.append("")

    lines += ["## Missed questions (first 15; missed = the correct legal basis is not in the top-5)", ""]
    for c in cfgs:
        lines += [f"### Config `{c}`", ""] + _md_truot(result["configs"][c]["records"]) + [""]

    lines += ["## Line to paste into evaluation.md §5", "",
              f"- {m['thoi_gian']} | commit {m['commit']} | {m['collection']} | {m['text_mode']} | "
              f"{m['embed_model']} | {m['rerank_model']} | N={m['n']} | {m['status_mode']} | split {m['tap']} | "
              f"{'DRAFT | ' if m['draft'] else ''}"
              f"R@5 `{primary}` = {_pct(result['configs'][primary]['tong']['recall@5'])} "
              f"CI95 {_ci(result['configs'][primary]['tong']['recall@5_ci95'])} | JSON: `{json_name}`",
              ""]
    return "\n".join(lines)


def write_report(result: dict, runs_dir: Path, stamp: str) -> tuple[Path, Path]:
    """Write <stamp>-<collection>-<tap>.json and .md. Return (json path, md path)."""
    runs_dir.mkdir(parents=True, exist_ok=True)
    base = f"{stamp}-{result['meta']['collection']}-{result['meta']['tap']}"
    json_path = runs_dir / f"{base}.json"
    md_path = runs_dir / f"{base}.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    md_path.write_text(render_markdown(result, json_path.name), encoding="utf-8")
    return json_path, md_path
