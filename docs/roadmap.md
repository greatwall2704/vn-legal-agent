# Roadmap and progress

*Update this file whenever a task or a phase is finished. The "Start here" section always points to the next task.*

## ▶ Start here

**Current phase: one flow, lookup then analysis (D-26, P4.1 + P4.4), was built on 08/12/2026 and passes the fake-provider tests.** Before serving real questions on another machine or a fresh DB, run migration 0004 (`docker compose run --rm ingest db-upgrade`).

**P4.3 graded 08/12/2026** (draft grades by Claude, local file `data/eval/vlegal/grades-analysis.md`; summary in evaluation.md §5): in-corpus 22 items, conclusion correct 11, partial 7, wrong 4 (rubric 8.6/12); out-of-corpus 19 items, only 4 refused and 9 answered wrong by stretching HNGĐ articles. Median 49 s per question. Groq caps gpt-oss-120b at 200k tokens/day (~36 questions), see D-25.

**Owner decision (D-27):** the corpus stays marriage-and-family only for now; out-of-corpus cases are excluded from the metric and graded again once their laws are added (P5). No "missing law" prompt change.

**Next:** (1) owner spot-checks a few in-corpus grades; (2) in-corpus weaknesses: application (visiting-rights roles reversed in 40/134, annulment given to UBND instead of the court in 35/124, profits of private property called private in 129). ②a failing (7/41, flash-lite 503) is handled since 09/12/2026: ②a now falls back to gpt-oss-120b.

**Public trial link (D-28), 09/12/2026:** Funnel is on, checked from the internet (401 without or with a wrong password, 200 with it). Still to check: an answer streams through Funnel on a phone. History was cleared the same day (backup in `data/backups/`).

Earlier phases: Web v1 (P3.1–P3.4) and multi-turn conversations (P3.4b, D-20) were done on 28/11/2026. The manual tasks below are still waiting for the project owner.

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

## P4. Analysis step (Phân tích), one flow with Tra cứu (D-26)

- [x] P4.1 LangGraph graph for step ②: facts, issues + coverage check, one supplementary search; answer by case when facts are missing (no ask_user pause). Done 08/12/2026, plan `docs/superpowers/plans/2026-12-08-phan-tich.md`
- [ ] P4.2 Later: extra graph steps `find_guiding_docs`, `check_validity`
- [x] P4.3 Grade the analysis on the 41 VLegal-Bench HN&GĐ cases (local only) with the rubric in evaluation.md §3. Done 08/12/2026 as draft grades by Claude; owner spot-check pending. Only the 22 in-corpus cases count (D-27)
- [x] P4.4 UI integration: 6 steps and a "Phân tích" section in the details panel. Done 08/12/2026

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
| 08/12/2026 | One flow: every question runs ① lookup then ② analysis (D-26). New `services/api/app/agent/` (LangGraph 1.2.25), migration 0004 (`buoc=phan_tich`), UI shows 6 steps. Tests: api unit 270, DB 24, e2e 6/6 (fake provider). |
| 08/12/2026 | Real-question check of D-26 (5 marriage-and-family questions: 1 simple, 3 situations, 1 follow-up). Total 21–35 s per question; ②a 0.1–4.8 s, ②b 0.8–1.3 s, ②c 0.8–2.5 s; step ① dominates (rewrite 3–16 s, search 10–22 s). Groq per question: 2 calls, ~600 + ~2–4.4k prompt tokens, ≤ ~5.2k in total (one question per minute fits 8000 TPM; two in the same minute will not). Supplementary search never triggered. Problems: house-division question retrieved neither Điều 59 nor Điều 33, ②b still judged coverage enough, and 3 citations of Điều 59 were filtered, leaving gaps in the text; "Nếu …" cases copied the literal "…". One run lost network for a moment (`ConnectError` on every provider), rerun fine. |
| 09/12/2026 | Public trial link (D-28): `tailscale` service (profile `public`, Tailscale Funnel) and a shared HTTP Basic password in the ui (`src/proxy.ts`, `UI_PASSWORD`). Checked locally: 401 without or with a wrong password, 200 with the right one, static files open; `tailscale` refuses to start with an empty password; e2e 6/6. Funnel itself not yet tried (needs the owner's Tailscale account). |
| 10/12/2026 | ②b/②c prompt fixes after two wrong answers to web sample questions, checked on real models. (1) "Con cháu hai bên thông gia có được kết hôn?" was answered "không" (gpt-oss read thông gia as a blood relation, already in ②b): a kinship glossary (`KINSHIP_TERMS`, word meanings only) now ends the ②b and ②c prompts, 3/3 runs then answer "được". (2) "Bán nhà ở duy nhất là tài sản riêng của chồng có cần vợ đồng ý?": Điều 31 lets the owner sell but requires housing for the spouses; answers said "needs the wife's consent" 3/3 times. Rule 8 now keeps conditions and exceptions in short answers, new rule 13 applies the specific "Trong trường hợp…" branch instead of merging it with the general rule: 1 of 2 runs then right (and it still omitted the housing condition). Still open. |
| 10/12/2026 | gpt-oss `reasoning_effort` of the answer step (②c) raised from `low` to `medium` (D-25, `GROQ_REASONING_EFFORT_ANSWER`). House-sale question 2/3 right (was 1/6), "thông gia" right; +265–728 reasoning tokens per answer. |
| 08/12/2026 | P4.3: 41 VLegal-Bench HN&GĐ cases through the full pipeline, draft-graded by Claude (results in evaluation.md §5). Main weakness: out-of-corpus questions answered by stretching HNGĐ articles (9 of 19). Groq 200k tokens/day limit found (D-25). |
| 08/12/2026 | Prompt fixes after the check: ②b now writes `doi_chieu` (one "core rule needed -> Điều or THIẾU" line per issue) before deciding the supplementary query; ②c cases start with "Nếu" plus the assumed fact. Rerun: supplementary search now triggers (custody question gains Điều 116/117 on support amount; house question gains Điều 33/35/41 but still not Điều 59, 1 citation filtered); no literal "…". House question: 43 s, ~6.3k Groq tokens (8 Điều in ②c context). |
| 07/12/2026 | gpt-oss-120b becomes the main answer model, chain `openai/gpt-oss-120b → gemini-3.6-flash` (D-25). |
| 07/12/2026 | Local validation on 41 marriage-and-family items of VLegal-Bench task 4.2 (CC BY-NC-ND, local only, `data/eval/vlegal/`), retrieval + refusal step only, original questions. In-corpus 21 items (1 gold label of the dataset was wrong): R@1 9, R@5 16 (76%), R@10 17 (81%), no false refusal. Out-of-corpus 19 items: only 1 refused; the rerank score of out-of-corpus questions (-4.5…4.4) overlaps in-corpus ones (-2.9…5.3), so the score threshold alone cannot detect a missing legal basis (input to P3.5). |
| 07/12/2026 | Drafting chain reduced to `gemini-3.6-flash → openai/gpt-oss-120b`; hydrogen and 3.8-flash dropped as unreliable (D-24). |
| 07/12/2026 | Added Groq `openai/gpt-oss-120b` as the last fallback of the drafting chain (D-23): new adapter `llm/groq.py`, per-model providers in `FallbackChain`, drafting quota 60 → 1060 requests/day. |
| 29/11/2026 | Feature review of v1 against scope.md. Fixed: the answer context of an amended Điều now carries its amendment note (`ghi_chu_hieu_luc`), so the model applies it instead of quoting outdated original text (e.g. 'TAND cấp huyện' → 'TAND khu vực', Article 123). The article viewer no longer shows the note's internal bookkeeping ("sua_doi bởi vbpl N.", "Chủ dự án xác nhận…"). |
| 28/11/2026 | The conversation title is summarized from the first question by a light model, the history column drops the turn count (D-22); 4 old conversations were renamed. |
| 28/11/2026 | The citation card shows the abbreviated name of non-Luật (Law) documents ("khoản 1 Điều 2 TTLT 01/2016", D-21). |
| 27/11/2026 | Fixed the LLM for P3 (D-15): hydrogen writes the answer, fallback to 3.6-flash then 3.8-flash, flash-lite for light tasks; quotas 20/20/20/500 requests/day. Switched the UI to Next.js + AI Elements, replacing Chainlit (D-16). |
| 27/11/2026 | P2: embedder, index, hybrid search, evaluation script. The draft had a low R@5 (53%); error analysis showed most of it came from noisy labels. Added grouping by Điều, fixed the label-suggestion tool, changed the pass gate per question type (D-13, D-14). |
| 27/11/2026 | Technical part of P1.3–P1.6 done with the planner + executor workflow. HN&GĐ scope: 7 documents; dropped NĐ 123/2015 (D-12). Found Law 81/2025/QH15 amending clause 3 of Article 123 of the Luật HN&GĐ (Law on Marriage and Family 2014) (awaiting manual verification). |
| 27/11/2026 | P1.1 done. vbpl.vn allows crawling detail pages, the HTML already has the `prov-*` structure (Điều/Khoản/Điểm) and effect. phapdien blocks everything via robots.txt. Document relations come from the HF dataset `th1nhng0/vietnamese-legal-documents` (D-11). Found NĐ 126/2014 is partially expired. |
| 26/11/2026 | Fixed the scope: 3 domains (HN&GĐ, Civil, Labor), 2 modes (Tra cứu, Phân tích tình huống), free, runs in Docker. P0 completed. Problems resolved: PATH missing System32, port 5433 taken by the PostgreSQL installed on Windows (details in [environment.md](environment.md)). |
