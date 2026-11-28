# Roadmap and progress

*Update this file whenever a task or a phase is finished. The "Start here" section always points to the next task.*

## ▶ Start here

**Current phase: Web v1 (P3.1–P3.4) and multi-turn conversations (P3.4b, D-20) are done (28/11/2026). Waiting for the project owner to do the manual tasks below.**

Tasks for the project owner, in priority order:

1. **P2.4, review the evaluation set:** 127 items in `data/eval/review/hngd-bang-kiem.md`. Items 1–42 are lookup questions, review them first. The rules are at the top of the file (D-14). Reply with the result in the form `1-20 đúng; 21 loại: …` ("1-20 correct; 21 rejected: …").
2. **P2.4, self-written questions:** 10–15 questions for NĐ (Decree) 207/2025, TT (Circular) 38/2025, NĐ 120/2025, TT 34/2017, TTLT (Joint Circular) 01/2016 (template in [eval/README.md](../eval/README.md)).
3. Manually cross-check the 20 sample Điều (Article) in `data/verify/verify-*.md` against vbpl.vn.
4. **P3.5, threshold review:** after the evaluation set is approved (items 1–2), calibrate the provisional refusal threshold of -4.5 (`ASK_REFUSAL_THRESHOLD`, D-18) and check answering, citation and refusal on the approved set.

After that, Claude runs Batch 6 of the P2 plan (the official `eval-build`, experiments on the dev set, the official gate on the test set), then P3.5.

Workflow: the planner (Opus) writes the plan, the executor (Haiku) carries out each batch. The plans are in [plans/](plans/).

---

## P0. Infrastructure ✅ (done 26/11/2026)

- [x] Move Docker Desktop data to the D: drive, fix the system PATH, create `.wslconfig` (20GB RAM, 6 CPU)
- [x] Create the project `D:\projects\vn-legal-agent`, `docker-compose.yml` with `postgres`, `qdrant`, `api`
- [x] FastAPI skeleton API with `/health` checking Postgres and Qdrant, auto-reload on code changes
- [x] `.env` / `.env.example`, `.gitignore`, README, git init (branch `main`)

**Achieved:** `docker compose up -d --build` runs, `GET /health` returns `{"status":"ok"}`.

## P1. Marriage & family data

- [x] **P1.1 Source survey** (done 27/11/2026, results in [data-sources.md](data-sources.md) §1.1–1.2, decision D-11). For vbpl.vn and phapdien.moj.gov.vn, answer:
  - What do the URL structure and the HTML look like?
  - Is there information on legal effect (hiệu lực) and relations between documents?
  - Do robots.txt and the terms of use allow crawling?
  - Is there a ready-made dataset on HuggingFace that can be used?
  
  Record the results in [data-sources.md](data-sources.md).
- [x] **P1.2 Verify the list of HN&GĐ (marriage & family) documents** that are in effect (còn hiệu lực), including amending and guiding documents. Update [data-sources.md](data-sources.md). Done 27/11/2026: 226 Điều in effect, 4 Điều amended, 37 Điều expired (hết hiệu lực), no `chua_xac_dinh` Điều left.
  - [x] Automated part: `ingest discover` produces the report `data/discover/hngd-*.md`. The project owner fixed the scope at 7 documents (D-12).
  - [x] Article-level impact A–D: confirmed by the project owner on 27/11/2026, activated in `hngd.toml` and reloaded. Result: 37 Điều expired, 4 Điều amended.
  - [x] The Lược đồ (Schema) tab of NĐ 126/2014 and NĐ 120/2025: the project owner confirmed there are no other affecting documents. `da_xac_minh_dieu = true` is set, DB and index reloaded.
- [x] **P1.3 Finalize the Postgres schema:** 4 tables `van_ban`, `dieu_khoan`, `chunk`, `quan_he_van_ban`. Alembic migration `0001` (D-12).
- [x] **P1.4 Service `ingest`:** look up the sitemap, crawl with a raw cache, 3-second spacing, hard block on `/api/`. Invoked with `docker compose run --rm ingest <command>`.
- [x] **P1.5 Parser:** based on the `prov-*` classes, chunking per D-05. 69 unit tests.
- [x] **P1.6 DB load:** idempotent. 7 documents, 267 Điều, 390 chunks, 67 relations, 34 out-of-scope documents stored as stubs. `verify --all`: 267/267 Điều match the raw text verbatim.

**Done when:** all HN&GĐ documents are in Postgres, each Điều is one row. A random check of 20 Điều shows they match the source verbatim.

## P2. Retrieval and evaluation

- [x] P2.1 Service `embedder` (port 8001): bge-m3 dense+sparse and reranker on CPU, parity pass. Embedding a question takes 0.11 s; reranking takes about 1.9–2.6 s per pair (D-13).
- [x] P2.2 Collection `legal_chunks`: 390 points, idempotent index (`docker compose exec api python -m app.cli index`).
- [x] P2.3 Hybrid search (RRF) + rerank + grouping by Điều, effect filtering. `POST /search`.
- [ ] P2.4 HN&GĐ evaluation set: a draft of 134 questions (Zalo, PBGDPL), **waiting for the project owner to review** and to write the self-written questions (D-14).
- [x] P2.5 Evaluation script: `eval-retrieval` (R@5, R@10, MRR, CI95, split by type/source/document, rerank cache).
- [ ] P2.6 Experiments on the dev set and the official gate (Batch 6 of the P2 plan).

**Done when (D-14):** `tra_cuu` questions reach R@5 ≥ 85% on the approved test set. Separate target: `tinh_huong` questions reach R@10 ≥ 80%.
Unapproved draft (hybrid, grouped by Điều): tra_cuu R@5 = 76.2%, tinh_huong R@10 = 70.6%.

## P3. Lookup mode and UI, the first usable MVP

- [x] P3.1 `LLMProvider` interface + Gemini adapter, with a fallback provider (`FallbackChain`, quota counter, D-15, D-18)
- [x] P3.2 `/ask` endpoint: rewrite the question, retrieve, answer with citations, verify citations (SSE, per-token filtering)
- [x] P3.3 Refusal threshold when there is no legal basis (provisional threshold -4.5, calibrated in P3.5)
- [x] P3.4 Service `ui` (Next.js + AI Elements, D-16): chat, streamed answers, display of cited sources, history (D-17)
- [x] P3.4b Multi-turn conversations: history per conversation, follow-up questions are rewritten using the 3 previous turns (D-20)
- [ ] P3.5 End-to-end evaluation: correct answers, correct citations, correct refusals

**Done when:** the MVP criteria in [scope.md](scope.md) §9 are met.

## P4. Case-analysis mode (Phân tích tình huống)

- [ ] P4.1 LangGraph graph: extract_facts, identify_issues, research, apply_law, conclude, with ask_user
- [ ] P4.2 The tools `search_law`, `get_article`, `find_guiding_docs`, `check_validity`
- [ ] P4.3 A set of sample cases (about 20 cases) and a grading rubric
- [ ] P4.4 UI integration: show each step the agent takes

## P5. Expanding the domains

- [ ] P5.1 Civil law (BLDS 2015, the Civil Code)
- [ ] P5.2 Labor law (BLLĐ 2019, the Labor Code, and its guiding documents)
- [ ] P5.3 Procedure (BLTTDS, the Civil Procedure Code: the parts on jurisdiction and filing suit, court fees)
- [ ] P5.4 Automatic validity checks and a periodic update process
- [ ] P5.5 Evaluation set for each new domain

## P6. Preparing for public release

- [ ] Auth, rate limiting, anonymous logging
- [ ] Disclaimer page, terms of use
- [ ] Re-assess costs: is the free tier still enough, is a paid plan needed
- [ ] Deploy to a VPS

---

## Log

| Date | Content |
|---|---|
| 28/11/2026 | Web v1 (P3.1–P3.4) done per the [plan](superpowers/plans/2026-11-28-web-v1.md): api with `/ask` SSE, Gemini adapter over httpx, quota counter, Postgres history (D-17, D-18). Three-column UI at `127.0.0.1:3000`. 5 end-to-end Playwright tests on the fake provider, without calling Gemini, all pass. P3.5 remains open, waiting for P2.4. |
| 28/11/2026 | Multi-turn conversations (P3.4b, D-20) done per the [plan](superpowers/plans/2026-11-28-hoi-thoai.md): `hoi_thoai` table (migration 0003, old history converted into conversations, no turn lost), follow-up questions rewritten using the 3 previous turns, multi-turn UI `/hoi-thoai/[id]`. Real test of "Còn nữ thì sao?" ("What about women?") landed on the correct Điều 8. 200 unit, 22 DB, 104 ingest, 6 e2e tests pass. |
| 28/11/2026 | The conversation title is summarized from the first question by a light model, the history column drops the turn count (D-22); 4 old conversations were renamed. |
| 28/11/2026 | The citation card shows the abbreviated name of non-Luật (Law) documents ("khoản 1 Điều 2 TTLT 01/2016", D-21). |
| 27/11/2026 | Fixed the LLM for P3 (D-15): hydrogen writes the answer, fallback to 3.6-flash then 3.8-flash, flash-lite for light tasks; quotas 20/20/20/500 requests/day. Switched the UI to Next.js + AI Elements, replacing Chainlit (D-16). |
| 27/11/2026 | P2: embedder, index, hybrid search, evaluation script. The draft had a low R@5 (53%); error analysis showed most of it came from noisy labels. Added grouping by Điều, fixed the label-suggestion tool, changed the pass gate per question type (D-13, D-14). |
| 27/11/2026 | Technical part of P1.3–P1.6 done with the planner + executor workflow. HN&GĐ scope: 7 documents; dropped NĐ 123/2015 (D-12). Found Law 81/2025/QH15 amending clause 3 of Article 123 of the Luật HN&GĐ (Law on Marriage and Family 2014) (awaiting manual verification). |
| 27/11/2026 | P1.1 done. vbpl.vn allows crawling detail pages, the HTML already has the `prov-*` structure (Điều/Khoản/Điểm) and effect. phapdien blocks everything via robots.txt. Document relations come from the HF dataset `th1nhng0/vietnamese-legal-documents` (D-11). Found NĐ 126/2014 is partially expired. |
| 26/11/2026 | Fixed the scope: 3 domains (HN&GĐ, Civil, Labor), 2 modes (Tra cứu, Phân tích tình huống), free, runs in Docker. P0 completed. Problems resolved: PATH missing System32, port 5433 taken by the PostgreSQL installed on Windows (details in [environment.md](environment.md)). |
