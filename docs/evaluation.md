# Quality evaluation

Goal: every time the model, prompt or chunking approach changes, we can **measure** whether it got better or worse, instead of going by feel.

## 1. Evaluation dataset

Location: `eval/<linh_vuc>.jsonl`, for example `eval/hon_nhan_gia_dinh.jsonl`. This file is committed to git.

Each line is one question:

```json
{
  "id": "hngd-001",
  "linh_vuc": "hon_nhan_gia_dinh",
  "loai": "tra_cuu",
  "cau_hoi": "Nam bao nhiêu tuổi thì được kết hôn?",
  "dap_an": "Nam từ đủ 20 tuổi trở lên.",
  "can_cu": [
    {"so_hieu": "52/2014/QH13", "dieu": "8", "khoan": "1", "diem": "a"}
  ],
  "do_kho": "de",
  "ghi_chu": ""
}
```

| Field | Value |
|---|---|
| `loai` | `tra_cuu` (ask about a rule), `tinh_huong` (analyse a situation), `ngoai_pham_vi` (must refuse or say there is no basis) |
| `can_cu` | List of the correct Điều (Article)/Khoản (Clause). Empty for `ngoai_pham_vi` questions. |
| `do_kho` | `de`: one Điều, asked directly. `trung_binh`: worded differently from the document. `kho`: needs several Điều or guiding documents (văn bản hướng dẫn). |

### Composition: about 50 questions per domain
- 30 `tra_cuu` questions, spread evenly over the difficulty levels
- 10 `tinh_huong` questions
- 10 `ngoai_pham_vi` questions, including questions from other domains, questions unrelated to law, and questions demanding a guaranteed outcome

### How to write them
- The answer and its basis must be **checked by a person against the source document**. Do not use an LLM's answer as the answer key.
- Write questions the way ordinary people really ask: everyday language, possibly with slight spelling mistakes, without naming the Điều number.
- The Zalo AI and ALQAC datasets may be consulted, but the legal effect (hiệu lực) of the basis must be re-checked.

## 2. Metrics

| Metric | Applies to | How computed | MVP target |
|---|---|---|---|
| Recall@5 / @10 | Retrieval | Share of questions where at least one `can_cu` is within the top-k **distinct Điều** (grouped by Điều, D-13) | `tra_cuu`: R@5 ≥ 85% (P2 gate). `tinh_huong`: R@10 ≥ 80% (separate target) (D-14) |
| MRR | Retrieval | Mean of 1/rank of the first correct basis | Track |
| Correct citations | Answer | Share of citations in the answer that exist in the DB **and** are in `can_cu` | ≥ 90% |
| Correct answer | Answer | LLM-judge against `dap_an`, with a manual check of a random 20% | ≥ 80% |
| Correct refusal | `ngoai_pham_vi` | Share of questions that are refused or reported as having no basis | ≥ 90% |
| Wrong refusal | `tra_cuu` | Share of questions that have a basis but the system refuses anyway | ≤ 10% |
| Response time | All | p50 / p95 | Tra cứu (Lookup mode) ≤ 15 seconds |

## 3. Rubric for Phân tích tình huống (Case-analysis mode) (manual grading, 0–2 points per criterion)

| Criterion | 0 | 1 | 2 |
|---|---|---|---|
| Identifying facts | Misses a key fact | Complete but mixed with extra detail | Complete and concise |
| Identifying the legal issue | Wrong issue | Misses one issue | Correct and complete |
| Applicable rule | Wrong or expired | Correct but missing guiding documents | Correct, complete, with citations |
| Application reasoning | Not tied to the facts | Partly tied | Rigorous |
| Course of action | None or wrong | Generic | Specific: procedure, authority, deadline |
| Asking back when information is missing | Wrongly assumes on its own | — | Asks at the right place, or states the assumption clearly |

## 4. Process

1. For every retrieval change (model, chunk, parameters), re-run `docker compose exec api python -m app.cli eval-retrieval` (P2.5). The report is written to `data/eval/runs/`.
2. For every prompt or LLM change, run the end-to-end evaluation (P3.5).
3. Record the results in the table below together with the commit hash to compare over time.

## 5. Results history

| Date | Commit | Domain | Configuration | Recall@5 | Correct citations | Correct answer | Correct refusal |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

### Case-analysis rubric (§3) runs

| Date | Commit | Set | Configuration | Result |
|---|---|---|---|---|
| 08/12/2026 | 84f6235 | VLegal-Bench 4.2, 41 HN&GĐ items (local only, CC BY-NC-ND) | D-26 one flow, gpt-oss-120b, context cap 9,000 | **Draft grades by Claude against the dataset's expert IRAC answers, owner spot-check pending.** In-corpus 22: conclusion correct 11, partial 7, wrong 4; rubric mean 8.6/12 (application 1.09, course of action 1.00 weakest). Out-of-corpus 19 are excluded from the metric (D-27), kept for reference: refused 4, partial 4, right without basis 1, wrong or misattributed 9, not run 1. |
