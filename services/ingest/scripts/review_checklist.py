"""Build a numbered checklist for the can_kiem items of the evaluation set (read-only DB)."""
import json
from pathlib import Path

from ingest.config import get_settings
from ingest.db import connect

REVIEW = Path("/data/eval/review/hngd-review.jsonl")
OUT = Path("/data/eval/review/hngd-bang-kiem.md")
GIAI_THICH_CO = {
    "chua_xac_dinh": "Điều belongs to a partially expired document; the Điều-level effect is not yet verified (NĐ 126/2014 or NĐ 120/2025)",
    "gan_sau": "The Điều number appears AFTER the law name in the answer; it may be misattributed",
    "lech_noi_dung": "The dataset's Điều text differs from the current document",
    "suy_luan": "Label INFERRED from the answer: 'Luật này' / 'Luật HN&GĐ' without a year / '(Điều N)' — check carefully",
    "mot_phan_ngoai_pham_vi": "The answer also cites a document outside the scope",
}

rows = [json.loads(l) for l in REVIEW.read_text("utf-8-sig").splitlines() if l.strip()]
items = sorted((r for r in rows if r["trang_thai"] == "can_kiem"), key=lambda r: (r["loai"] != "tra_cuu", r["cid"]))
with connect(get_settings()) as conn:
    def article(so_hieu: str, dieu: str) -> str:
        r = conn.execute(
            "SELECT d.noi_dung FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id "
            "WHERE v.so_hieu = %s AND v.trong_pham_vi AND d.dieu_so = %s ORDER BY d.lan_xuat_hien LIMIT 1",
            (so_hieu, dieu)).fetchone()
        return r[0] if r else "(not found in DB)"

    n_tc = sum(r["loai"] == "tra_cuu" for r in items)
    out = [f"# Checklist for the HN&GĐ evaluation set ({len(items)} items)", "",
           f"Items 1–{n_tc}: **tra cứu** (lookup; used for the P2 gate, Recall@5 ≥ 85%) — review these first. "
           f"Items {n_tc + 1}–{len(items)}: **tình huống** (case analysis; its own target Recall@10 ≥ 80%).", "",
           "For each item, answer one of three: **đúng** (correct) / **sửa** (fix: give the correct Điều, can be several) / **loại** (drop: give a short reason).",
           "Answers can be combined, e.g. `1-20 đúng; 21 loại: ngoài phạm vi; 22 sửa: Điều 59, Điều 33` (example input).", "",
           "**Rules fixed on 27/11/2026:**",
           "- The label = the Điều that DIRECTLY answer the question. Điều mentioned only in passing (definitions, scope of regulation) are removed from the label → **sửa**.",
           "- The main issue lies OUTSIDE the 7 in-scope documents (civil status, land, procedure, civil matters...) → **loại: ngoài phạm vi** (drop: out of scope).",
           "- Điều of guiding documents (TTLT, NĐ) do NOT automatically count as a hit in place of the original law's Điều: if it is also a direct basis, then **sửa** and add it to the label.",
           "- Question no longer correct under current law, or reveals specific personal information → **loại**.",
           "- Question wrongly typed (a short case analysis is really a lookup, or vice versa) → note it, e.g. `5 đúng, là tra cứu` (example input).", ""]
    for i, r in enumerate(items, 1):
        ds = r["nguon"]["dataset"].split("/")[-1]
        co = r["co"] or []
        out += [f"---", f"## {i}. [{ds}] {r['loai']}" + (" · FLAG: " + ", ".join(co) if co else " · random sample"), ""]
        for c in co:
            out.append(f"> ⚠ {GIAI_THICH_CO.get(c, c)}")
        out += ["", f"**Question:** {r['cau_hoi']}", ""]
        for c in r["can_cu"]:
            out.append(f"**Proposed basis:** {c['so_hieu']} Điều {c['dieu']}"
                       + (f" khoản {c['khoan']}" if c.get("khoan") else "") + f" · status: {c['tinh_trang']}")
            out += ["", "<details><summary>Verbatim Điều (from DB)</summary>", "", article(c["so_hieu"], c["dieu"]), "", "</details>", ""]
        if "pbgdpl" in ds:
            out += ["<details><summary>Answer text from the state agency (label source)</summary>", "", r["doan_nguon"][:1500], "", "</details>", ""]
        out.append(f"<sub>cid: {r['cid']}</sub>")
        out.append("")
OUT.write_text("\n".join(out), encoding="utf-8")
print(f"Wrote {OUT} ({len(items)} items)")
