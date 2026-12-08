# System architecture

*Status: P0–P2 and Web v1 (P3.1–P3.4) are implemented. Parts marked (planned) will be done in later phases. See [roadmap.md](roadmap.md).*

## 1. Overview

```
                         ┌──────────────────────────────┐
  User ────────────────► │ ui (Next.js)         (planned, P3) │
                         └──────────────┬───────────────┘
                                        │ HTTP
                         ┌──────────────▼───────────────┐
                         │ api (FastAPI + LangGraph)     │──────► LLM provider
                         │  ① Tra cứu (RAG)              │        (Gemini free / Groq /
                         │  ② Phân tích (LangGraph)      │         OpenRouter / Ollama)
                         └──┬──────────────┬─────────┬───┘
                            │              │         │
               embed/rerank │     search   │         │ metadata, effect
                 ┌──────────▼───┐  ┌───────▼──────┐ ┌▼─────────────┐
                 │ embedder     │  │ qdrant       │ │ postgres     │
                 │ (planned, P2) │  │ dense+sparse │ │ documents,   │
                 │ bge-m3 +     │  │ vectors      │ │ articles,    │
                 │ reranker     │  └───────▲──────┘ │ relations    │
                 └──────▲───────┘          │        └──────▲───────┘
                        │                  │               │
                 ┌──────┴──────────────────┴───────────────┴──────┐
                 │ ingest (on-demand job)             (planned, P1) │
                 │ crawl → store raw → parse Điều/Khoản → metadata │
                 │ → embed → upsert Qdrant                          │
                 └─────────────────────────────────────────────────┘
                        ▲
            vbpl.vn, phapdien.moj.gov.vn
```

Every question runs ① Tra cứu (Lookup) then ② Phân tích (Analysis), D-26. Điều = Article, Khoản = Clause.

## 2. Services (docker compose)

| Service | Image / build | Port (host) | Role | Status |
|---|---|---|---|---|
| `postgres` | `postgres:16` | `127.0.0.1:15432` | Metadata of documents, articles, effect relations. Later adds users and chat history. | ✅ P0 |
| `qdrant` | `qdrant/qdrant:v1.15.1` | `127.0.0.1:6333` (REST), `6334` (gRPC) | Vector DB, hybrid search | ✅ P0 |
| `api` | `services/api` | `127.0.0.1:8000` | RAG and agent logic, endpoints for the UI | ✅ P0 (skeleton + `/health`) |
| `ingest` | `services/ingest` | — | Crawl, parse, index. Run with `docker compose run`. | P1 |
| `embedder` | `services/embedder` | `127.0.0.1:8001` | Serves bge-m3 (dense + sparse) and bge-reranker-v2-m3 | P2 |
| `ui` | `services/ui` | `127.0.0.1:3000` | Next.js + AI Elements web chat, UI only (D-16). The browser calls the ui's `/api/*`, a server-side route handler forwards to `api` via `API_INTERNAL_URL`. No `env_file: .env`, never calls Gemini. Text keeps the browser's default size (not scaled with the window: tried, the text was far too large when Windows/Chrome has zoom); the columns split by window ratio with clamps: ≥1280px three columns (history `clamp(15rem,16vw,20rem)`, technical `clamp(22rem,26vw,32rem)`, reading frame at most 48rem, 56rem from 1536px); <1280px the technical column becomes a slide-in drawer (button at the top of the page, opens by itself when a citation is clicked); <1024px the history column collapses by itself, <768px when opened it covers the chat. | ✅ P3 |
| `tailscale` | `tailscale/tailscale:v1.106.4` | — (public `https://vn-legal-agent.<tailnet>.ts.net`) | Tailscale Funnel link for trial users (D-28). Profile `public`, shares the network of `ui` (`network_mode: service:ui`), refuses to start while `UI_PASSWORD` is empty. The ui gates every page and `/api/*` with HTTP Basic (`src/proxy.ts`) when `UI_PASSWORD` is set. | D-28 |
| `ui-dev` | `node:26.13.1-bookworm-slim` | `127.0.0.1:3001` | Runs Next dev with hot reload, enabled with `--profile dev` | Optional |
| `api-e2e`, `api-e2e-het-luot` | `services/api` | — | Same `api` code but `LLM_PROVIDER=fake` (`DemoFakeProvider`), sharing Postgres, Qdrant, embedder. `api-e2e-het-luot` sets the drafting RPD to 0 to test the quota-exhausted notice. Profile `tools`, no published port (D-18). | ✅ P3 |
| `ui-e2e`, `ui-e2e-het-luot` | `services/ui` | — | `ui` pointing to `api-e2e` / `api-e2e-het-luot`. Profile `tools`, no published port. | ✅ P3 |
| `e2e` | `mcr.microsoft.com/playwright:v1.65.1-noble` | — | Playwright tests (`services/ui/e2e`), run with: `docker compose --profile tools run --rm e2e`. Profile `tools`. | ✅ P3 |
| `ollama` | `ollama/ollama` | `127.0.0.1:11434` | Offline LLM, enabled with a compose profile (optional) | Optional |

General principles:
- Each service has its own directory in `services/<name>/`, with its own Dockerfile and requirements.
- Configuration is read from `.env` through `pydantic-settings`.
- HuggingFace models are cached in a volume so they are not downloaded again.

## 3. Data model (fixed in P1.3, D-12)

### Postgres

Source of truth: migration `services/ingest/migrations/versions/0001_khoi_tao_schema.py`. Summary:

```
van_ban            -- one document; vbpl_id (text, number or UUID) UNIQUE; so_hieu is NOT unique
                   -- tinh_trang: con_hieu_luc | het_hieu_luc | het_hieu_luc_mot_phan | chua_co_hieu_luc |
                   --             ngung_hieu_luc | ngung_hieu_luc_mot_phan | khong_con_phu_hop | chua_xac_dinh | khac
                   -- tinh_trang_goc (CHL, HHL1P...), nguon_metadata (vbpl | hf_dataset), trong_pham_vi, linh_vuc[]
                   -- nguon_url, raw_path, raw_sha256, issue/effective/expiry dates
dieu_khoan         -- ONE row = ONE Điều (verbatim, source of truth for citations and get_article)
                   -- id uuid5; dieu_so ("8", "8a"), lan_xuat_hien, phan/chuong/muc, dieu_tieu_de, noi_dung,
                   -- cau_truc jsonb (opening, khoản, điểm), trich_dan, co_bang
                   -- tinh_trang: con_hieu_luc | het_hieu_luc | da_sua_doi | ngung_hieu_luc | chua_co_hieu_luc | chua_xac_dinh
                   -- tinh_trang_nguon: theo_van_ban | thu_cong | trong_van_ban
chunk              -- retrieval unit (a whole Điều, or each Khoản if the Điều is > ~512 tokens, D-05)
                   -- id uuid5 = Qdrant point id; dieu_khoan_id, vi_tri, khoan_so, noi_dung, trich_dan, so_token_uoc_tinh
quan_he_van_ban    -- nguon_id (affecting) -> dich_id (affected); normalized loai + nhan_goc[] (dataset labels)
                   -- pham_vi, ngay_hieu_luc, nguon_du_lieu (hf_relationships | thu_cong), da_xac_minh

hoi_thoai          -- ONE row = ONE conversation (migration 0003, D-20). id uuid (URL /hoi-thoai/<id>),
                   -- tieu_de (name set by a light model from the first question, D-22; on failure it is the whole question), tao_luc, cap_nhat_luc (sorts the history column)
lan_hoi            -- ONE row = ONE question turn in a conversation (migration 0002, 0003; D-17, D-20). No login.
                   -- id uuid, hoi_thoai_id (FK ON DELETE CASCADE), thu_tu (1, 2, 3… UNIQUE within the conversation)
                   -- cau_hoi (NFC), cau_hoi_chuan_hoa (kept, no longer used for grouping)
                   -- tao_luc, xong_luc (NULL = running or interrupted)
                   -- trang_thai: xong | het_luot | da_dung | khong_can_cu | loi (CHECK)
                   -- loai_loi, canh_bao_trich_dan, tra_loi (after the filter), tra_loi_doan jsonb (segments already sent out)
                   -- tra_loi_goc: verbatim model output, with N… codes; stored in the DB only, NOT returned through the API
                   -- model_soan, chi_tiet jsonb (rewrite, Điều, threshold, timings, citation check, bi_loai)
                   -- Deleting an entry = deleting the lan_hoi rows with the same cau_hoi_chuan_hoa

nhat_ky_goi_llm    -- ONE row = ONE request sent to a model (every call, including CLI commands)
                   -- provider, model, buoc (viet_lai | soan | khac | phan_tich, migration 0004), nguon (web | cli)
                   -- lan_hoi_id uuid REFERENCES lan_hoi ON DELETE SET NULL: deleting history does NOT delete the log
                   -- bat_dau_luc, ket_thuc_luc, ngay_quota (America/Los_Angeles day at call start)
                   -- ket_qua: dang_goi | thanh_cong | loi_503 | loi_429_phut | loi_429_ngay | loi_429_khac
                   --          | loi_khac | loi_giua_chung | bi_huy
                   -- ma_http, quota_id, thong_diep_loi (sanitized, no key), thoi_gian_ms
                   -- The RPD/RPM counters read from here: every row is counted, including 503, 429 and dang_goi.
```

### Qdrant: collection `legal_chunks`

- Named vectors:
  - `dense`: 1024 dimensions, cosine (bge-m3)
  - `sparse`: sparse vector (bge-m3 lexical weights)
- The point id equals `chunk.id` (D-12).
- Payload used for filtering and display: `van_ban_id`, `so_hieu`, `loai`, `linh_vuc`, `tinh_trang`, `dieu_so`, `khoan_so`, `trich_dan`, `ngay_hieu_luc`.
- Hybrid query: prefetch dense + sparse, merge with RRF, filter `tinh_trang = con_hieu_luc` and `linh_vuc` if it can be determined.

## 4. Processing flows

### 4.1. Ingest (P1, P2)

1. **Crawl:** download the document page and store the original in `data/raw/<nguon>/<so_hieu>.html`. Space out requests and respect robots.txt.
2. **Parse:** split the structure Phần (Part), Chương (Chapter), Mục (Section), Điều (Article), Khoản (Clause), Điểm (Point) using regex and rules. Normalize Unicode to NFC.
3. **Metadata:** write to `van_ban` and `quan_he_van_ban`, including effect (hiệu lực) and amending/guiding documents.
4. **Chunk:** each Điều is one chunk. A Điều longer than about 512 tokens is split by Khoản, and each Khoản chunk gets the Điều heading prepended.
5. **Embed and index:** call the embedder, then upsert into Qdrant.

The pipeline must be re-runnable many times without producing duplicate data: upsert by `so_hieu` and position.

### 4.2. Tra cứu mode (P3, Web v1)

Flow of `POST /ask` (`services/api/app/ask/pipeline.py`), returned as SSE:

```
question (NFC, strip)
 → save the lan_hoi placeholder IMMEDIATELY, synchronously, before anything else (not lost on reload or Stop)
 → (flash-lite) rewrite the question; on failure use the original and carry on (Q5)
 → hybrid search (dense + sparse, RRF) taking RETRIEVAL_PREFETCH_LIMIT candidates, filter tinh_trang and
   trong_pham_vi (D-13), rerank RETRIEVAL_RERANK_CANDIDATES candidates, group by Điều
 → threshold: highest rerank score < ASK_REFUSAL_THRESHOLD (-4.5, provisional) then khong_can_cu, do NOT call the drafting model
 → (drafting chain: Groq gpt-oss-120b → gemini-3.6-flash, D-25) stream an answer based on ASK_CONTEXT_TOP_K Điều,
   the model writes citations as N… codes (down to Điều/Khoản/Điểm level, taken from dieu_khoan.cau_truc)
 → per-token citation filter: valid code → label made by the api; code/Điều that does not match → ⚠, number dropped,
   recorded in chi_tiet.kiem_tra_trich_dan.bi_loai. The browser never receives a raw code
 → write lan_hoi (tra_loi, tra_loi_doan, tra_loi_goc DB only, chi_tiet) then send ket_thuc
```

The drafting model chain switches model as soon as it meets a 503 or 429 before the first token; if a model breaks mid-stream, the next model rewrites from the start (D-19), without retrying the same model. A model that is out of quota for the day, or has already reached its RPM in the last 60 seconds, is skipped. When the whole chain is exhausted the status is `het_luot`, and the Điều already found are still shown.

SSE events (in order of appearance):

| Event | Content |
|---|---|
| `lan_hoi` | `{id, cau_hoi, hoi_thoai_id, thu_tu}`, sent as soon as the placeholder exists. For a new conversation the browser changes the URL to `/hoi-thoai/<hoi_thoai_id>` |
| `buoc` | `{buoc, trang_thai: bat_dau \| xong \| bo_qua \| loi, ms}` for `hieu_cau_hoi`, `tim_dieu`, `soan` |
| `viet_lai` | The question after rewriting (or the rewrite error) |
| `dieu` | List of Điều found, threshold, highest score |
| `thu_model` | One model attempt: step, model, result (`thanh_cong`, `loi_503`, `bo_qua_het_ngay`...), ms |
| `lam_lai` | Model `tu_model` broke mid-stream, `model` rewrites from the start: the browser discards the partial text (D-19) |
| `chu` | A text segment that has passed the filter |
| `trich_dan` | A citation segment: `refs` (label, `dieu_khoan_id`, khoản, điểm), `van_xuoi` |
| `canh_bao` | An invalid citation was changed to ⚠ |
| `loi` | `{loai, thong_bao, dat_lai_luc}`: `het_luot_ngay`, `gioi_han_phut`, `qua_tai`, `loi_giua_chung`, `cau_hinh`, ... |
| `ket_thuc` | `{lan_hoi_id, trang_thai, canh_bao_trich_dan, luu_y, kiem_tra, chi_tiet}` |

`POST /ask` accepts `{cau_hoi, hoi_thoai_id}` (`null` = new conversation; a nonexistent id → 404 before streaming). If the conversation has at least one earlier finished turn, the rewrite step reads at most the 3 most recent turns (question, rewritten question, first 600 characters of the displayed answer) and writes the current question as a full question; that question is used to find Điều and is the "CÂU HỎI CẦN TRẢ LỜI" ("QUESTION TO ANSWER") in the drafting step. The drafting step never receives old answers. A turn without context uses the old prompt as is (D-20).

The paths `GET /history` (list of conversations), `GET /history/{hoi_thoai_id}` (`{id, tieu_de, luot[]}`), `DELETE /history/{hoi_thoai_id}`, `GET /articles/{id}`, `GET /quota`, `GET /meta` serve the UI. `GET /articles/{id}` returns the verbatim Điều from the DB, not the raw source.

If the highest rerank score is below the threshold, answer that no legal basis was found and suggest how to rephrase the question.

### 4.3. Step ② Phân tích (Analysis) (P4, LangGraph, D-26)

Every question that passes the refusal threshold of §4.2 runs ② in `/ask`. Code: `services/api/app/agent/` (`graph.py`, `prompts.py`, `parse.py`). `pipeline.py` runs the graph between the refusal check and its drafting step.

| Step (SSE `buoc`) | Who | What |
|---|---|---|
| `trich_du_kien` | flash-lite → gpt-oss-120b (`buoc='phan_tich'` in the ledger) | Facts as lines, or `KHONG_CO` for a general question. On failure: `bo_qua`. |
| `xac_dinh_van_de` | gpt-oss-120b → flash-lite (`phan_tich`) | JSON `{van_de ≤3, doi_chieu, thieu_du_kien ≤3, truy_van_bo_sung}`; `doi_chieu` (one "rule needed -> Điều or THIẾU" line per issue) only forces the coverage check and is not parsed. It sees only the **titles** of the Điều found. On failure or invalid JSON: `bo_qua`. |
| `tim_bo_sung` | code | Only if a query was given: one search, which appends ≤ 3 new Điều with rerank ≥ threshold while the context stays ≤ 9,000 characters. Appending keeps the [N] codes of ①. A second `dieu` event is sent. |
| `soan` | answer chain (`soan`) | The existing streamed drafting step, with `ANALYSIS_SYSTEM` = `ANSWER_SYSTEM` + layout rules. With no personal facts: a concise answer. Otherwise: **Dữ kiện / Vấn đề pháp lý / Quy định áp dụng / Phân tích / Kết luận và hướng xử lý**. When facts are missing: ≤ 3 cases "Nếu …", then a request for the missing fact. |

- **Graph:** the preparation steps are LangGraph nodes (plain async functions calling `FallbackChain`). Events are pushed through `get_stream_writer()`, and the graph runs with `astream(stream_mode=["custom", "values"])`.
- **No pausing:** there is no checkpointer and no `interrupt()`. Missing facts are answered by case (D-26, option B).
- **Disconnect:** each node checks `is_disconnected()` before its LLM call and polls it during the call. A stop saves the turn as `da_dung`, with no drafting call.
- **SSE additions:**
  - event `phan_tich` `{du_kien, van_de, thieu_du_kien, truy_van_bo_sung}`;
  - the three step ids above.
- **`lan_hoi.chi_tiet` additions:**
  - `phan_tich` (plus `model_du_kien`, `model_van_de`; null if ② did not run);
  - `trang_thai_buoc`;
  - the three new `thoi_gian_ms` keys.
  - Turns saved before D-26 have none of these, and the UI hides the new steps for them.
- **Later (roadmap P4.2):** `find_guiding_docs(so_hieu, dieu)` and `check_validity(so_hieu, dieu?)` as extra graph steps.

## 5. Interfaces for swapping components

The LLM part was done in Web v1 (`services/api/app/llm/`, D-17, D-18):

```python
class LLMProvider(Protocol):           # types.py. Adapters: gemini.py (httpx), groq.py (httpx, D-23), fake.py (DemoFakeProvider)
    name: str
    async def generate(self, model, messages, *, system=None, temperature=0.2, max_output_tokens=None) -> LLMResult: ...
    def stream(self, model, messages, *, system=None, ...) -> AsyncIterator[str]: ...
    # Classified errors: LLMOverloaded (503), LLMRateLimited (429, with quota_id if readable),
    # LLMTransientError, LLMFatalError (wrong key or model, does not switch model)

class FallbackChain:                    # chain.py. The only path allowed to call the LLM in business logic.
    # Tries models in turn; on 503 or 429 it switches IMMEDIATELY to the next model, without retrying the same model.
    # By default it only switches before the first token (afterwards the error becomes MidStreamError). The drafting step enables
    # restart_mid_stream: on a mid-stream break the next model rewrites from the start, emitting a RestartEvent (SSE lam_lai), D-19.
    # Skips models that are out of quota for the day or have reached RPM in 60 seconds. Records every call in nhat_ky_goi_llm.
    # When no model is left: ChainExhausted (all_day_exhausted | minute_limited)

class QuotaCounter:                     # quota.py. Counts RPD/RPM from nhat_ky_goi_llm (CallLedger)
    # The quota day follows America/Los_Angeles. A 429 of unknown type = "within the minute", does not mark the day as exhausted.
    # When LLM_PROVIDER=fake: in-memory ledger (InMemoryLedger), does not touch Postgres.

class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[HybridVector]: ...   # dense + sparse

class Reranker(Protocol):
    def rerank(self, query: str, docs: list[str]) -> list[float]: ...

class Retriever(Protocol):
    def search(self, query: str, filters: Filters, k: int) -> list[Chunk]: ...
```

The provider is chosen through the environment variable `LLM_PROVIDER`. Currently there are `gemini` (default) and `fake` (for e2e only). Groq, OpenRouter, Ollama are later fallbacks (D-03).

## 6. Scaling directions

| Need | Change |
|---|---|
| More users | Add auth and rate limiting at the API (the Next.js web has existed since P3, D-16) |
| LLM quality | Paid plan (Gemini/Claude/GPT), only the adapter changes |
| Embed/rerank speed | GPU or a paid embedding API, only the adapter changes |
| Large data | Qdrant cluster or Qdrant Cloud; managed Postgres |
| Deployment | VPS + docker compose, then Kubernetes if needed |
