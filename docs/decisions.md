# Decision Log

Each decision records the context, the choice and the reasons. When changing a decision, **do not delete the old entry**: change its status to "Superseded by D-xx" and then add a new entry.

Legal terms (kept in Vietnamese, per the project convention): Điều (Article), Khoản (Clause), Điểm (Point), Luật (Law), Bộ luật (Code), Nghị định / NĐ (Decree), Thông tư / TT (Circular), Thông tư liên tịch / TTLT (Joint Circular), Luật HN&GĐ = Luật Hôn nhân và gia đình 2014 (Law on Marriage and Family 2014), hiệu lực (legal effect), số hiệu (document number).

---

### D-01. Zero cost, everything runs in Docker
- **Date:** 26/11/2026. **Status:** Active
- **Context:** A personal project, not ready to spend money. Wants a reproducible environment that is easy to deploy later.
- **Decision:** Use only open-source software, open models and free-tier APIs. Every service runs with docker compose.
- **Consequences:** Limited by the free API quota. Performance depends on the CPU. In return, deployment needs only docker compose.

### D-02. Scope: 3 domains, HN&GĐ (marriage & family), then Civil, then Labor
- **Date:** 26/11/2026. **Status:** Active
- **Context:** The initial proposal had 5 domains (Traffic, Labor, Civil, HN&GĐ, Land). The project owner chose 3.
- **Decision:** HN&GĐ goes first because it has few documents and many scenarios. Civil goes next because it is the base law that HN&GĐ refers to heavily. Labor goes last because of the many guiding documents and the figures that change. Add a procedure group (BLTTDS, the Civil Procedure Code; court fees) as an auxiliary.
- **Alternatives considered:** Traffic, Land, Criminal. Saved for a later phase.

### D-03. The main LLM uses a free API (Gemini), no local LLM
- **Date:** 26/11/2026. **Status:** Active
- **Context:** The machine has no GPU (i5-11320H, Iris Xe). A model of about 8B quantized to Q4 on CPU reaches only 4–7 tokens/second: a long analysis takes 2–3 minutes, and the legal reasoning of a small model is weak.
- **Decision:** The free-tier Gemini API is the main LLM. Groq or OpenRouter (free models) are the fallback. Ollama is an option when offline. Every provider sits behind the `LLMProvider` interface.
- **Consequences:** Depends on the network and quota. The free tier may use data to improve the product, so **do not send sensitive data**. This decision must be revisited before going public.

### D-04. bge-m3 embedding runs locally, hybrid search with Qdrant
- **Date:** 26/11/2026. **Status:** Active
- **Decision:** Use `BAAI/bge-m3` to produce both dense and sparse vectors, running on CPU. Qdrant stores both types and merges results with RRF. The reranker is `BAAI/bge-reranker-v2-m3`.
- **Reason:** No need to stand up Elasticsearch for BM25. The sparse vector keeps the ability to match keywords and document numbers. Local embedding costs no quota, and only needs to be indexed once.
- **Alternatives considered:** `bkai-foundation-models/vietnamese-bi-encoder`. Can be compared again in P2 if Recall is low.

### D-05. Chunk by legal structure (Điều/Khoản), not by token count
- **Date:** 26/11/2026. **Status:** Active
- **Reason:** The unit of legal citation is the Điều and the Khoản. Cutting by token would break the meaning and make correct citation hard.
- **Rule:** Each Điều is one chunk. A Điều longer than about 512 tokens is split by Khoản, and each Khoản chunk gets the Điều heading prepended.

### D-06. Postgres stores metadata and effect relations
- **Date:** 26/11/2026. **Status:** Active
- **Reason:** Answering from an expired document is risk number 1. Amending/replacing/guiding relations are relational data, so they are put in Postgres instead of being stuffed into the vector payload.

### D-07. Official data sources
- **Date:** 26/11/2026. **Status:** Active
- **Decision:** Use vbpl.vn (the national database of legal documents) and phapdien.moj.gov.vn (Legal Codification). **Do not crawl thuvienphapluat.vn** because its terms of use are restrictive.
- **Open item:** Check the robots.txt and terms of the official sources in P1.1. → Surveyed, see D-11.

### D-08. The MVP interface uses Chainlit
- **Date:** 26/11/2026. **Status:** ~~Active~~ **Superseded by D-16** (27/11/2026)
- **Reason:** It has a ready-made chat interface, can show the agent steps and the cited sources, and is written in Python. When going public it will be replaced by a dedicated web app.

### D-09. Location, ports and local security
- **Date:** 26/11/2026. **Status:** Active
- **Decision:**
  - The project lives at `D:\projects\vn-legal-agent`, Docker data lives on the D: drive (the C: drive is small).
  - Every port is opened only on `127.0.0.1`.
  - Postgres uses host port **15432**, because the machine has a PostgreSQL installed directly on Windows that holds 5433 (and most likely 5432 too).

### D-10. Python stack
- **Date:** 26/11/2026. **Status:** Active
- **Decision:**
  - Python 3.12 (image `python:3.12-slim`), FastAPI, `pydantic-settings`, `psycopg` 3, `qdrant-client`.
  - LangGraph for the agent (P4).
  - Each service has its own `requirements.txt`. Variable and function names in code are in English. Legal terms in the schema stay in Vietnamese without diacritics (`van_ban`, `dieu_khoan`) to match the business domain.

### D-11. Full text comes from vbpl.vn pages, document relations come from the HF dataset, phapdien dropped
- **Date:** 27/11/2026. **Status:** Active
- **Context:** Survey P1.1 ([data-sources.md](data-sources.md) §1.1):
  - The robots.txt of phapdien.moj.gov.vn is `Disallow: /`.
  - The vbpl.vn detail pages may be crawled, and the server-rendered HTML already has the full text split by Điều/Khoản/Điểm (`prov-*` classes) together with effect attributes.
  - Document relations (amending, replacing, guiding…) are not in the HTML. The browser loads them with JS from `vbpl-bientap-gateway.moj.gov.vn/api`, an API with no public documentation, while vbpl.vn blocks `/api/` in robots.txt.
- **Decision:**
  1. **Full text and effect metadata:** crawl the `vbpl.vn/van-ban/chi-tiet/...` pages. Look up URLs from the sitemap. Store the raw HTML.
  2. **Document relations:** taken from `relationships.parquet` of the dataset `th1nhng0/vietnamese-legal-documents` (CC BY 4.0, attribute the source). Used only as a **hint**. For in-scope documents, relations that affect effect (amend, replace, repeal, partial expiry) must be manually verified on the vbpl.vn interface in P1.2.
  3. **Do not call** the API gateway, do not crawl phapdien.moj.gov.vn.
- **Reason:** The robots.txt of vbpl.vn blocks `/api/` on the main domain. That shows they do not want bots to use the API, even if the gateway host has no robots.txt. The number of in-scope documents is small (a few dozen per domain), so manual verification is feasible.
- **Alternatives considered:**
  - Calling the gateway API directly: more automatic but a gray zone as to permission, and the API can change at any time.
  - Parsing the wording of the amending document ("sửa đổi, bổ sung Điều X của Nghị định Y", i.e. "amends and supplements Article X of Decree Y"): still needed in P1.6 to know **which Điều** is affected, because the dataset has relations only at the document level.
- **Consequences:**
  - The dataset is a snapshot (23/07/2026), so status is taken from the vbpl.vn page at crawl time.
  - Effect at the Điều level must be inferred from the content of the affecting documents.
  - The periodic update (P5.4) needs to revisit this decision.

### D-12. HN&GĐ scope, schema and the data-loading conventions
- **Date:** 27/11/2026. **Status:** Active
- **Context:** Carrying out P1.2–P1.6 per the plan [plans/p1-ingest-plan.md](plans/p1-ingest-plan.md). Q1–Q10 in the plan were accepted as defaults.
- **Decision:**
  1. **HN&GĐ scope (fixed by the project owner):** Luật 52/2014/QH13, NĐ 126/2014/NĐ-CP, TTLT 01/2016/TTLT-TANDTC-VKSNDTC-BTP, NĐ 207/2025/NĐ-CP, TT 38/2025/TT-BYT, NĐ 120/2025/NĐ-CP, TT 34/2017/TT-BYT. The list is declared in `services/ingest/scope/hngd.toml`.
  2. **Temporarily drop NĐ 123/2015/NĐ-CP (civil status):** this document was amended or repealed in parts by 4 other documents, so verification at the Điều level is too heavy for P1. Saved for an expansion round.
  3. **Split into two tables:**
     - `dieu_khoan`: one row per Điều, keeping the verbatim text. This is the source of truth for citations.
     - `chunk`: the unit used for retrieval. Qdrant point id = `chunk.id`.
  4. **DB tooling:** Alembic with migrations written in plain SQL. The code uses psycopg 3, no ORM. Migrations live in `services/ingest`.
  5. **Stable keys with uuid5** (by document, Điều number, order of appearance). Reloading works by delete then insert, in one transaction per document, so reloading produces no duplicate data (idempotent).
  6. **Effect at the Điều level:**
     - A "partially expired" (HHL1P) document: every Điều has status `chua_xac_dinh` until the project owner declares `[[tac_dong_dieu]]` and sets `da_xac_minh_dieu = true`.
     - An amended Điều: tagged `da_sua_doi`, the DB still keeps the original verbatim text.
  7. **Related out-of-scope documents:** stored as stubs (`trong_pham_vi = false`). Only the relations of the types affecting effect, guiding or consolidating are kept.
  8. **`LABEL_MAP`:** after a checkpoint check by issue date, the direction of the label "Văn bản dẫn chiếu" ("Referencing document") was fixed and 5 labels "đình chỉ" ("suspension") / "Công bố" ("Promulgation") were added.
- **Known limits:**
  - A Điều **newly added** by an amending document is not in the DB (for example Điều 10 added to TT 34/2017 by TT 30/2019).
  - The content after amendment has not been merged in. How to present it will be decided in P3.

### D-13. Retrieval P2: embedder, index, effect filter, grouping by Điều
- **Date:** 27/11/2026. **Status:** Active
- **Context:** Carrying out P2 per the plan [plans/p2-retrieval-plan.md](plans/p2-retrieval-plan.md). The proposals Q11–Q17 in the plan were accepted.
- **Decision:**
  1. **Service `embedder`** (port 8001):
     - Self-written with transformers + torch CPU. bge-m3 dense+sparse and bge-reranker-v2-m3, revision pinned to a commit, model cache in the volume `hf_models` (about 4.6GB).
     - Has a parity test against the BAAI README values.
     - FlagEmbedding is not used (many dependencies); fastembed has no bge-m3.
  2. **Index / search / eval live in `services/api`.** The evaluation-set builder lives in `services/ingest`.
  3. **Qdrant payload:** does not contain the full text; text comes from Postgres. Index is idempotent by `embed_text_sha256`.
  4. **Default filter:** `tinh_trang ∈ {con_hieu_luc, da_sua_doi}`, `trong_pham_vi`. Excludes `chua_xac_dinh` until P1.2 verification.
  5. **Grouping by Điều (`RETRIEVAL_DEDUP_DIEU=true`):** top-k is k different Điều; each Điều keeps its highest-scoring chunk. The rerank candidates are also different Điều. Measured on the draft: hybrid R@5 rose from 53.4% to 56.8%. Q19 changes accordingly: Recall is computed over the top-k Điều.
  6. **Rerank:** provisionally 10 candidates, `RERANK_MAX_LENGTH=512` (Q21). Measured at about 16–19 seconds per query on CPU, above the P3 target of ≤ 15 seconds. To be finalized once the approved evaluation set exists.
  7. **`qdrant-client`:** pinned to 1.15.1 to match the server.

### D-14. HN&GĐ evaluation set and the P2 pass gate
- **Date:** 27/11/2026. **Status:** Active. Replaces the view "datasets only for a quick test" in data-sources §1.2.
- **Context:**
  - The project owner wants to reuse the existing datasets.
  - The first draft reached hybrid R@5 of 53%. Error analysis (hand-reading 50 missed questions) showed about 60% of the misses were due to noisy labels, or because the top-5 was already right while the label lacked the Điều.
  - Long scenario questions can hardly reach 85% without an LLM.
- **Decision (fixed by the project owner):**
  1. **Question sources:**
     - Zalo AI 2021 (MIT) and PBGDPL (Legal Q&A of the Ministry of Justice, license "other", local only).
     - Plus self-written questions for documents that have none yet.
     - Skip ALQAC (gated dataset).
     - Take only the questions and the Điều labels; the answers are written by the project owner in P3.5.
  2. **Review all** PBGDPL and Zalo questions (134 items), not just a sample. The checklist is produced with `services/ingest/scripts/review_checklist.py`.
  3. **Label rules:**
     - A label is the Điều that directly answer(s) the question.
     - A question whose main issue is outside the scope of the loaded documents is **rejected**.
     - A Điều of a guiding document is **not** automatically counted as a hit in place of the base-law Điều, it must be in the label.
  4. **Label-suggestion tool:** also catches the forms "Luật này" ("this Law"), "Luật HN&GĐ" without a year (with 2014 context), "(Điều N)". Every inferred label carries the flag `suy_luan` for checking.
  5. **The P2 "Done when" gate (replacing R@5 ≥ 85% over everything):**
     - **Gate:** `tra_cuu` questions reach R@5 ≥ 85% on the approved test set.
     - **Separate target, non-blocking:** `tinh_huong` questions reach R@10 ≥ 80%; raised gradually in P3/P4 (LLM question rewriting, an agent that splits the issues).
     - Command: `eval-retrieval --gate-tra-cuu-r5 0.85 --target-tinh-huong-r10 0.80`.

### D-15. Choosing the Gemini model for each step
- **Date:** 27/11/2026. **Status:** Active. Makes D-03 concrete. May change after the comparison round in P3.5.
- **Context:** The project's key sees about 50 models. A test question in Vietnamese (marriage age, with Điều 5 and Điều 8 of the Luật HN&GĐ as context) was sent to 6 models:
  - `gemini-4-hydrogen`: correct, complete, cited [Điều 8, khoản 1], 4–7 seconds. The first call returned 503, later calls all worked.
  - `gemini-3.6-flash`: correct, concise, 4.5 seconds.
  - `gemini-3.5-flash-lite`: 1.9 seconds, but the answer contradicted itself ("không tìm thấy căn cứ" ("no basis found") and then still cited Điều 8).
  - `gemini-3.1-flash-lite`: correct, but took 39 seconds.
  - `gemini-3.8-flash` and `gemma-4-31b-it`: returned 503 "high demand" 3 out of 3 times.
- **Decision (fixed by the project owner):**

  | Step | Model |
  |---|---|
  | Drafting the answer | `gemini-4-hydrogen` |
  | Drafting the answer when hydrogen fails | `gemini-3.6-flash` |
  | Third fallback when both fail | `gemini-3.8-flash` |
  | Rewriting the question, splitting the issues | `gemini-3.5-flash-lite` |

  Groq remains the last fallback per D-03. Model names go through `.env`, not hard-coded in the code.
- **Consequences:**
  - `LLMProvider` must switch to the fallback model on **both 503 (overloaded) and 429 (quota exhausted)**, not only 429.
  - Do not use `gemini-3.5-flash-lite` to draft the final answer.
  - **Free-tier quota** (captured by the project owner from aistudio.google.com/rate-limit on 27/11/2026):

    | Model | RPM | TPM | RPD |
    |---|---|---|---|
    | `gemini-4-hydrogen` | 5 | 250K | 20 |
    | `gemini-3.8-flash` | 5 | 250K | 20 |
    | `gemini-3.6-flash` | 5 | 250K | 20 |
    | `gemini-3.5-flash-lite` | 15 | 250K | 500 |

  - **A call that fails with 503 still counts against RPD** (3.8-flash showed 3/20 after 3 503s). On a 503, switch immediately to the fallback model, **do not retry the same model**.
  - The project owner also chose `gemini-3.8-flash` as the third fallback (27/11/2026). At most about 60 answers/day (3 models × 20). This model often returns 503, so it goes last in the chain.
  - P3.5 (end-to-end): run on a rolling basis over several days, about 30 questions a day, caching results by question id. The LLM-judge uses `gemini-3.5-flash-lite`.
  - P4 (agent): the intermediate steps use `gemini-3.5-flash-lite`. Only the conclusion step uses the answer-drafting model. *(Replaced by D-26: step ②b uses gpt-oss-120b.)*
  - A per-model/per-day call counter is needed to know before the quota runs out, instead of waiting for a 429.

### D-16. A self-built Next.js web interface, replacing Chainlit (supersedes D-08)
- **Date:** 27/11/2026. **Status:** Active
- **Context:** The project owner wants to write the web page himself to use the agent, instead of a ready-made interface. Two directions were compared: (A) keep Chainlit, faster, all Python; (B) self-built Next.js, more flexible and directly usable when going public (P6).
- **Decision (the project owner chose direction B):**
  - A new service `ui` at `services/ui`: Next.js + [AI Elements](https://skills.sh/vercel/ai-elements/ai-elements) (AI chat components, built on shadcn/ui). Runs in Docker, pinned Node image, port `127.0.0.1:3000`.
  - The `ui` service **does the interface only**. All logic (retrieval, `LLMProvider`, citation checking, agent) stays in the `api` service (FastAPI). `ui` calls `api` over HTTP.
  - `/ask` returns a stream (SSE) so the answer appears gradually. The agent in P4 additionally streams each step (so the UI can show the current step).
  - Supporting skills installed (global): `fastapi`, `ai-elements`, `shadcn`.
- **Consequences:**
  - A Node.js/TypeScript stack is added to the project. npm dependencies are pinned in `package-lock.json`, no `latest` (also applies to the `npx shadcn@...` command when adding components).
  - The LLM key is not sent down to the browser: `ui` never calls Gemini directly.
  - CORS must be configured in `api` for the origin of `ui`, or `ui` proxies requests to `api` on the server side.

### D-17. Single-user Q&A history, stored in Postgres (an exception to scope §5)
- **Date:** 28/11/2026. **Status:** Active
- **Context:** The Web v1 spec (§4) needs a history column to review the questions already asked, click to reopen an answer and its details, and survive F5. [scope.md](scope.md) §5 excludes user accounts and personal conversation storage at this stage.
- **Decision:**
  - The history is **one shared user for the whole server**: no login, no user separation. Every browser that opens `127.0.0.1:3000` sees the same list. This is a deliberate exception to scope §5, acceptable only when running locally.
  - Stored in Postgres: the table `lan_hoi` (one row per question, with technical details and `tra_loi_goc` stored in the DB only) and `nhat_ky_goi_llm` (every model call).
  - Deleting a history entry deletes that entry's `lan_hoi` rows. Rows in `nhat_ky_goi_llm` are **not deleted** (`ON DELETE SET NULL`), so deleting history does not reduce the number of calls already used.
  - *The way of grouping entries by identical question was replaced by D-20 (grouping by conversation).*
- **Consequences:**
  - When doing P6 (auth, public) this must be redesigned: link `lan_hoi` to a user, and do not expose one person's history to another.
  - The LLM call log is independent of the history: history can be deleted, but the RPD/RPM counters stay correct.

### D-18. Web v1 implementation details
- **Date:** 28/11/2026. **Status:** Active
- **Context:** Specific details that came up while building Web v1 (plan `docs/superpowers/plans/2026-11-28-web-v1.md`, spec `docs/superpowers/specs/2026-11-28-web-v1-design.md`).
- **Decision:**
  - **Gemini is called through httpx**, not the google-genai SDK. Reasons: (1) httpx is already pinned in api, no big new dependency; (2) the full body of the 429 error (`google.rpc.QuotaFailure`) must be read to tell quota exhausted within the minute from within the day; (3) full control over not retrying is needed, because every SDK automatic retry is deducted from RPD; (4) easy to mock with `httpx.MockTransport`. The key is sent in the header `x-goog-api-key`, not in the URL; error messages record only the exception type name, not `str(exc)`.
  - **Citations by code down to the point level.** The drafting model writes `[N8]` or `[N8a]`; `N…` is a code built by api from `dieu_khoan.cau_truc` (Điều, Khoản, Điểm), not a self-written Điều number. The filter runs on each token while streaming: a valid code is turned into a label made by api, a code or "Điều N" that does not match has its number dropped and is replaced with ⚠, even when listed as "Điều 8, 9". The browser never receives a raw code.
  - **A 429 of unknown type** (the `quotaId` cannot be read as per-minute or per-day) is treated as "within the minute": only wait and switch model, do not mark the day as exhausted. This avoids a temporary error being mistaken for the whole day's quota being used up.
  - **Provisional refusal threshold -4.5.** Measured on 28/11/2026 on the rerank score (logit, not passed through sigmoid): 5 out-of-scope questions have a highest score of at most -4.73; 118 in-scope draft questions have a lowest score of -4.32 (5th percentile is -3.56). Placed in the middle of the gap. To be recalibrated in P3.5 when the evaluation set has been approved.
  - **A failed rewrite uses the original question** and carries on, recording the error in the detail column (does not stop the whole question).
  - **Playwright uses a fake provider.** The e2e tests do not call Gemini and cost no quota. `LLM_PROVIDER=fake` is used only for the service `api-e2e` (and `api-e2e-het-luot`), sharing the real Postgres, Qdrant and embedder, so retrieval is still real. The fake provider's log lives in memory. Each test deletes the history entry it created. A similar rule for `api-e2e`: RPD/RPM are raised so repeated runs do not run out of quota by themselves; `api-e2e-het-luot` sets the drafting RPD to 0 to test the quota-exhausted notice.
  - **shadcn is built on Radix (`base` Radix), not Base UI.** The AI Elements components rely on the Radix API; Base UI is not compatible.
  - **The data description counts by `van_ban.loai`.** Luật is written with `ten_ngan`; other documents are counted by type (nghị định, thông tư, thông tư liên tịch). The DB has no document-role column; the role lives only in `scope/hngd.toml`, so it is not used here.

### D-19. A model that breaks mid-stream is followed by the next model rewriting from the start; the answer is displayed as Markdown
- **Date:** 28/11/2026. **Status:** Active (partially amends the rule "only switch before the first token" of D-15/D-18)
- **Context:** Real test on 28/11/2026: `gemini-4-hydrogen` broke after 67 seconds while writing, the answer stopped midway and only an error was shown. It was also seen that the model writes Markdown (`**…**`, `* …`) but the interface showed the raw characters.
- **Decision:**
  - The drafting step calls `FallbackChain.stream(..., restart_mid_stream=True)`: a model that breaks after already emitting text switches to the next model and **rewrites from the start**. The text of two models is still never stitched together: right before the first token of the new model, the chain emits a `RestartEvent`, api sends the SSE `lam_lai` and drops the partial part (segments, `tra_loi_goc`, the "cited" marker, the citation filter is refreshed). The partial part stays visible until then.
  - If no model is left that can rewrite, keep the partial part and the status `loi_giua_chung` as before. The error notice has a "Hỏi lại" ("Ask again") button (except for quota exhausted for the day and wrong configuration, since asking again immediately is useless).
  - The answer is rendered with Streamdown (Markdown, tolerates unclosed Markdown while streaming). Citations are inserted into the text with a placeholder link `#trich-dan-<i>` and then replaced by the citation card. HTML written by the model is not rendered (`skipHtml`, rehype-raw dropped); links written by the model appear only as text. The prompt allows bold and bullets, forbids headings, tables, links, HTML.
- **Consequences:** One break costs an extra RPD of the next model. Answer time can double when the break comes late. The fake provider has the code `GIAN_DOAN` so e2e can test this flow.

### D-20. Multi-turn conversations; a follow-up question is rewritten using context (replaces the grouping of D-17)
- **Date:** 28/11/2026. **Status:** Active
- **Context:** Each question was processed independently, so a follow-up ("Còn nữ thì sao?" ("What about women?")) was searched as a standalone question; the history grouped by identical question rather than by conversation. Spec `docs/superpowers/specs/2026-11-28-hoi-thoai-design.md`, plan `docs/superpowers/plans/2026-11-28-hoi-thoai.md`.
- **Decision:**
  - A table `hoi_thoai`; `lan_hoi` becomes the turns (`hoi_thoai_id`, `thu_tu`), migration 0003. Old data: each `cau_hoi_chuan_hoa` group becomes one conversation. The history column lists conversations; deleting deletes the whole conversation.
  - **Memory at the rewrite step (option A, chosen by the project owner):** flash-lite reads at most the **3 most recent finished turns** (the question, the rewritten question, the first **600 characters** of the displayed answer, with no `N…` codes or `tra_loi_goc`) and writes the current question as a full question; that question is used to find Điều and is passed into the drafting step. The drafting step does **not** receive old answers. No extra LLM call is added.
  - A turn with no finished turn before it uses the **old prompt, not changed by a single byte**, so finding Điều for a standalone question does not change. A follow-up turn uses `REWRITE_FOLLOWUP_SYSTEM` and its own drafting message.
  - Preventing old facts (figures, conditions, conclusions of the previous answer) from being carried into the rewritten question is done by prompt rules in both steps, plus showing the rewritten question in the technical column; there is **no** code-based checker.
  - A rewrite failure in a follow-up turn: the Điều search query = the rewritten (or original) question of the most recent finished turn + the current question; the drafting step uses the old message with the original question.
  - Interface: URL `/hoi-thoai/[id]`, the chat frame shows every turn, click a turn to see its technical details, the "Lần hỏi" ("Question turns") tab is dropped; "Hỏi lại" adds a new turn at the end of the conversation.
- **Consequences:** Real test 28/11/2026: "Còn nữ thì sao?" after "Nam bao nhiêu tuổi thì được kết hôn?" ("At what age may a man marry?") was rewritten as "Nữ bao nhiêu tuổi thì được kết hôn theo pháp luật Hôn nhân và gia đình?" ("At what age may a woman marry under the law on marriage and family?") (without carrying the old figure), answered correctly with điểm a khoản 1 Điều 8, 5/5 citations valid. E2E with the fake provider cannot stitch context together, so the context-based rewrite path is covered only by unit tests and the real test.

### D-21. The citation card shows the abbreviated name of a non-Luật document
- **Date:** 28/11/2026. **Status:** Active
- **Context:** The citation card showed only a short label ("khoản 1 Điều 2"). In a real answer, that card belonged to TTLT 01/2016 but readers easily took it for Điều 2 of the Luật HN&GĐ, because the document name was only in the tooltip.
- **Decision:**
  - `CodeRef.to_public` gets an extra `ten_viet_tat` (abbreviated name), computed from the số hiệu: `{type code} {number}/{year}` ("NĐ 126/2014", "TT 34/2017", "TTLT 01/2016"). Luật and Bộ luật (type code starting with `QH`) have `ten_viet_tat = null`, and the card keeps "khoản 1 Điều 8". A số hiệu that does not match the pattern is used as is.
  - The citation card merges entries of the same document: "khoản 1, khoản 2 Điều 2 TTLT 01/2016"; different documents are separated by "; ".
  - Prose-style citations ("theo Điều 8…" ("under Điều 8…")) keep their wording as is, because the model usually writes the document name right after.
  - Old turns in the history have no such field, so they still show the short label as before.
- **Consequences:** When Civil and Labor are added (P5), the Luật will all have no name on the card; the rule "Luật without a name" must be revisited then (for example, show the abbreviated name when the answer cites two or more Luật).

### D-22. The conversation title is summarized by a light model from the first question; the history column shows only the title
- **Date:** 28/11/2026. **Status:** Active (amends the display part of D-20)
- **Context:** The conversation title was the verbatim first question, truncated in the history column, with a "×N" badge for the number of turns. The project owner wants the title to be a summary of the first question, and the history column to have only the conversations with their titles.
- **Decision:**
  - The first turn of each conversation adds one call to the light model (`LLM_MODEL_LIGHT`, sharing the chain and quota with the rewrite step) with `TITLE_SYSTEM`: a title of at most 8 words, stating the legal topic, not answering, not stating figures. The call runs in parallel with the steps of the turn, and the pipeline waits at most 10 seconds before `ket_thuc` so that the browser reloading the list sees the new title.
  - The result goes through `clean_title` (one line, quotes removed, prefix "Tên:" ("Title:") removed, trailing period removed, at most 80 characters) and is then written to `hoi_thoai.tieu_de`. On quota exhausted, overload, empty result or timeout the question itself is kept as the title; the question turn is not affected. The title is set even when the first turn is refused or the drafting fails, because the title depends only on the question.
  - The rewrite prompt and the drafting prompt do not change. A follow-up turn does not rename.
  - The history column drops the turn-count badge. The delete confirmation box still states the number of turns that will be deleted.
  - The command `python -m app.cli dat-ten-cuoc [--thu]` sets titles for old conversations that still use the verbatim question as the title. Run on 28/11/2026 for 4 conversations.
- **Consequences:** Each new conversation costs 1 extra RPD of the light model (500/day). E2E with the fake provider returns the question itself, so the title in e2e is still the question.

### D-23. Add Groq `openai/gpt-oss-120b` as the last fallback of the drafting chain
- **Date:** 07/12/2026. **Status:** Active (extends D-15)
- **Context:** Gemini often fails: `gemini-4-hydrogen` mostly returns 503, `gemini-3.8-flash` timed out at 60 s on both real calls. The project owner created a free Groq key and asked to add `gpt-oss-120b`. Free tier checked from the response headers on 07/12/2026: 1000 requests/day, 8000 tokens/minute (RPM 30 per Groq's published limits, not in the headers). A real Vietnamese streaming call answered in about 1 s.
- **Decision:**
  - New adapter `llm/groq.py` over Groq's OpenAI-compatible `chat/completions` with httpx, same error mapping as Gemini (503 overloaded, 429 split per day/per minute from the message, 400/401/403 fatal, others transient). Only `content` is kept; the model's `reasoning` is dropped; `reasoning_effort = "low"`.
  - `FallbackChain` takes optional per-model provider overrides (`providers`); `LLM_GROQ_MODELS` lists which models go to Groq, every other model still goes to Gemini. The ledger records `provider = groq` for these calls.
  - Chain order: `gemini-4-hydrogen → gemini-3.6-flash → gemini-3.8-flash → openai/gpt-oss-120b`. The light model (rewrite, titles) stays on Gemini. The order can be changed in `.env` without code changes.
- **Consequences:** The daily drafting quota goes from 60 to 1060. Questions go to one more third party (allowed by scope.md §7). The quota day is still counted at midnight America/Los_Angeles, while Groq's daily window may differ, so the counter can be slightly off near the reset (a real 429 per day still moves on to the next model). With 8000 tokens/minute, a long context may get 413/429 from Groq; the chain then reports that every model failed, as before. Vietnamese answer quality and citation discipline of gpt-oss-120b are not yet evaluated (P3.5).

### D-24. Drop `gemini-4-hydrogen` and `gemini-3.8-flash` from the drafting chain
- **Date:** 07/12/2026. **Status:** Active (replaces the chain order of D-15 and D-23)
- **Context:** Ledger 27–28/11/2026: hydrogen succeeded 1 of 10 calls (8 × 503, 1 broken mid-stream after 67 s); 3.8-flash 0 of 3 (2 timeouts at 60 s, 1 × 503); 3.6-flash 5 of 8 (avg 17 s). 3 of the owner's 6 questions ended in "quá tải" (overloaded). Each failing model also adds waiting time before the next one is tried.
- **Decision:** Drafting chain `gemini-3.6-flash → openai/gpt-oss-120b` (decided by the project owner). The light model stays `gemini-3.5-flash-lite`. The RPD/RPM entries of the dropped models stay in the defaults, so putting them back is a `.env` change only. Unit tests pin their own chain in `tests/conftest.py`, independent of the production default.
- **Consequences:** Daily drafting quota 1020 (20 + 1000). The head-to-head quality comparison of 3.6-flash and gpt-oss-120b (proposed 07/12/2026) is still open; the chain order may change after it.

### D-25. `openai/gpt-oss-120b` (Groq) is the main answer model, for Tra cứu now and Phân tích tình huống later
- **Date:** 07/12/2026. **Status:** Active (replaces the chain order of D-24)
- **Context:** Decided by the project owner. Gemini answer models are limited to 20 requests/day each and often return 503; gpt-oss-120b has 1000 requests/day and answered a real call in about 1 s.
- **Decision:** Drafting chain `openai/gpt-oss-120b → gemini-3.6-flash`. The light steps (question rewrite, conversation title) stay on `gemini-3.5-flash-lite` (15/15 successful calls, 500/day). P4 (Phân tích tình huống) will use gpt-oss-120b as its main model.
- **Consequences:** Groq's free tier allows 8000 tokens/minute: a long context or several questions in the same minute get 413/429 and fall back to 3.6-flash. Answer quality and citation discipline of gpt-oss-120b on real questions are not yet measured (VLegal-Bench step B, P3.5).
  - Measured 08/12/2026 (P4.3): the free tier also caps gpt-oss-120b at **200,000 tokens/day**. With one flow (D-26) a question uses ~5.5k Groq tokens, so the real daily capacity is ~36 questions, not 1000; after that the chain falls back to gemini-3.6-flash (20/day). The quota counter (`/quota`) only tracks requests, not tokens.
  - Changed 10/12/2026 (project owner): the drafting chain (②c) calls gpt-oss-120b with `reasoning_effort: medium` (`GROQ_REASONING_EFFORT_ANSWER`, default `medium`); every other Groq call stays `low`. With `low`, "Bán nhà ở duy nhất là tài sản riêng của chồng có cần vợ đồng ý?" merged the general rule of Điều 31 with its exception for one spouse's own house and answered "needs the wife's consent" in 5 of 6 runs; with `medium` 2 of 3 runs were right, and the "thông gia" question too. Cost measured: 265–728 reasoning tokens per answer, ②c 3.1–4.5k tokens, 1.7–3 s; about +400 Groq tokens per question, so ~33 questions/day instead of ~36.

### D-26. One flow: every question is looked up, then analysed (replaces the two modes)
- **Date:** 08/12/2026. **Status:** Active. It replaces the two-mode wording in scope.md and in D-16 (consequences), the D-15 line "P4 intermediate steps use flash-lite", and NF4.
- **Context:** The project owner clarified that "Tra cứu first, Phân tích tình huống later" means build order, not two modes the user picks. Lookup finds the Điều; the analysis uses them to answer the user's situation. Spec: [superpowers/specs/2026-12-08-phan-tich-design.md](superpowers/specs/2026-12-08-phan-tich-design.md).
- **Decision (project owner):**
  - **One input box, one flow.** Every question goes through ① lookup (rewrite, search, rerank, refusal threshold; unchanged) and then ② analysis. There is no classifier and no mode switch; the owner rejected an automatic simple/situation classifier.
  - **② has 3 steps** ("cách 2"):
    - ②a facts (flash-lite, fallback gpt-oss-120b since 09/12/2026: flash-lite 503ed on 7 of 41 P4.3 questions);
    - ②b issues + coverage check over Điều titles only (gpt-oss-120b, fallback flash-lite);
    - at most 1 supplementary search (≤ 3 extra Điều, context ≤ 9,000 characters; was 12,000 until the 08/12 real-question check);
    - ②c apply + conclude in one streamed call (answer chain).

    At most 2 answer-model calls per question. The owner rejected a 4-step version with separate "apply" and "conclude" because it uses about twice the Groq tokens (8000 TPM limit).
  - **Missing facts** (option B): the answer covers at most 3 cases ("Nếu …") and asks the user for the missing fact; the next message goes through the follow-up flow (D-20). The agent does not pause mid-run, so there is no `interrupt()` and no checkpointer.
  - **LangGraph** (`langgraph==1.2.25`) runs only the preparation steps of ②. The streamed ②c keeps the existing drafting code (citation filter, restart, error handling).
  - **Time target:** ≤ 120 s per question (typical 30–50 s), replacing NF4's "Tra cứu ≤ 15 s, Phân tích ≤ 60 s".
- **Consequences:**
  - Simple questions are about 10–20 s slower than before and use 2 gpt-oss calls instead of 1 (about 500 questions/day on Groq's 1000 RPD).
  - The ledger gets `buoc='phan_tich'` (migration 0004). SSE gets the steps `trich_du_kien`, `xac_dinh_van_de`, `tim_bo_sung` and the event `phan_tich`.
  - The tools `find_guiding_docs` and `check_validity` (roadmap P4.2) are left for later.

### D-27. Grade the analysis on in-corpus questions only; no "missing law" prompt for now
- **Date:** 08/12/2026. **Status:** Active.
- **Context:** In P4.3, 19 of the 41 VLegal-Bench HN&GĐ cases rest on laws not in the corpus (Luật Hộ tịch, NĐ 82/2020, NĐ 144/2021, BLDS, BLTTDS, BLHS, Luật PCTBLGĐ). 9 of them were answered by stretching HNGĐ articles. One proposed fix was a ②b/②c prompt rule to name the missing law instead.
- **Decision (project owner):** For now the corpus stays marriage-and-family only. The prompt change is not made, because it would push the agent to over-focus on HNGĐ. Out-of-corpus cases are excluded from the analysis metric; they are graded again when the needed laws are added (P5).
- **Consequences:** The P4.3 result counts only the 22 in-corpus cases. Questions that need a law outside the corpus can still get answers that stretch HNGĐ articles; the citation check does not catch this, because it only checks that the cited Điều is in the context.

### D-28. Trial users reach the web through Tailscale Funnel, behind a shared password
- **Date:** 09/12/2026. **Status:** Active until P6 (accounts, per-user history).
- **Context:** The project owner wants the web usable by the owner and a few acquaintances, outside the local machine, at no cost. Cloudflare Pages/Workers cannot run the Python api, embedder (10 GB), Postgres and Qdrant. Cloudflare Quick Tunnels do not support SSE ("Quick Tunnels do not support Server-Sent Events (SSE)", Cloudflare docs), which the answer stream needs. A named Cloudflare Tunnel with Cloudflare Access needs a domain on Cloudflare, and free domains (eu.org) are slow or closed to new registrations.
- **Decision (project owner):** Tailscale Funnel (free Personal plan) gives a fixed public HTTPS link `https://vn-legal-agent.<tailnet>.ts.net`. A `tailscale` container (profile `public`, `network_mode: service:ui`) runs it; trial users install nothing. The ui asks for one shared password with HTTP Basic (`services/ui/src/proxy.ts`, env `UI_PASSWORD`; empty = no gate, as locally and in e2e). The `tailscale` container refuses to start while `UI_PASSWORD` is empty. Rejected: Tailscale private sharing (every user installs the app), Cloudflare Tunnel + Access (needs a paid domain).
- **Consequences:**
  - The laptop and Docker must be running for the link to work.
  - One password for everyone; no rate limit beyond the quota counter. Trial users share Groq's ~36 questions/day (D-25).
  - History stays shared (D-16 exception): trial users see each other's questions. Tell them before sharing the link.
  - Questions go to Groq and the free Gemini tier, which may use data to improve the product (D-03): trial users must not enter sensitive personal data.
  - Funnel bandwidth limits are not published; SSE through Funnel must be checked on the first real use.
