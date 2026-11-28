# Retrieval and answer evaluation set

Detailed description of the format and metrics: [docs/evaluation.md](../docs/evaluation.md). Build plan: [docs/plans/p2-retrieval-plan.md](../docs/plans/p2-retrieval-plan.md) (Phase 4).

## Files in this directory

| File | Created by | Committed to git |
|---|---|---|
| `hon_nhan_gia_dinh.jsonl` | `ingest eval-build --scope hngd` (from the Zalo source and self-written questions) | Yes |
| `hon_nhan_gia_dinh.tu_soan.jsonl` | Written by hand by the project owner (template below) | Yes |
| `README.md` | The project owner | Yes |

The PBGDPL and ALQAC sources are **not** written here. They live in `data/eval/hon_nhan_gia_dinh.local.jsonl` (not committed) because the project owner has not yet settled their licenses. Configured via the `EVAL_COMMIT_SOURCES` variable in `.env`.

The builder's draft (including unverified entries) lives in `data/eval/hngd-draft.jsonl` and never goes into this directory.

## Template for self-written questions

Each line in `hon_nhan_gia_dinh.tu_soan.jsonl` is one JSON object. Read the full text of the document on vbpl.vn first, then write `dap_an`:

```json
{"id":"hngd-ts-001","linh_vuc":"hon_nhan_gia_dinh","loai":"tra_cuu","cau_hoi":"<everyday question, without naming the Điều number>","dap_an":"<write after reading the source document>","can_cu":[{"so_hieu":"207/2025/NĐ-CP","dieu":"<Điều number>"}],"do_kho":"de","ghi_chu":"Read the full text on vbpl.vn on …"}
```

- `so_hieu` (document number) must be identical to the `van_ban.so_hieu` column in the DB (see `ingest stats`).
- Every `can_cu` must be found in the DB, otherwise `eval-build` will block it.
- The answer and its basis are checked by a person against the source document, not taken from LLM output.

## Rules

- Do not edit labels in this set to make the metrics look better.
- Every change must go through `eval-build` so that the basis and legal effect are checked.
