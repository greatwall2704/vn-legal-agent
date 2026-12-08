# Design: one flow "lookup, then analyse" (P4, LangGraph)

*Status: draft for owner review, 08/12/2026. Decisions marked **(owner)** were made by the project owner in conversation; decisions marked **(Claude's call)** can be overridden.*

## 1. Intent

The project owner wants **one flow**, not two modes the user picks. Every question first goes through the existing lookup (Tra cứu) pipeline, which finds the relevant Điều. Then an analysis stage uses those Điều to analyse the user's situation and write the final answer. Lookup is the foundation; case analysis builds on its result. That is what "Tra cứu first, Phân tích tình huống later" in the roadmap means **(owner)**.

This replaces the earlier picture in scope.md and architecture.md of two separate modes with a mode switch.

## 2. Goals, non-goals, anti-goals

**Goals**
- Every question goes through ① lookup and then ② analysis. There is no classifier and no mode switch **(owner)**.
- A question that describes a situation gets an answer structured as facts → legal issues → applicable rules → analysis → conclusion and course of action (rubric in evaluation.md §3).
- When an important fact is missing, the answer covers the cases, e.g. "if the money was common property… / if it was the husband's own…" (at most 3 cases), and ends by asking the user for the missing fact. The user's next message goes through the existing follow-up flow (D-20). The agent does **not** pause mid-run to ask **(owner, option B)**.
- At most **2 gpt-oss calls** per question; at most **1 supplementary search** **(owner, option A + option 2)**.
- The UI shows every step as it runs.

**Non-goals**
- Pausing the graph and resuming it (`interrupt()`), and a Postgres checkpointer. They are not needed with option B.
- The tools `find_guiding_docs` and `check_validity` as separate LLM tools. ① already filters by effect status, and `build_context` already adds the amendment note. These stay listed in roadmap P4.2 as later work.
- Domains other than HN&GĐ, and any change to retrieval or reranking.
- Changing the light-model steps of ① (rewrite and title).

**Anti-goals** (a failure even if it works)
- Any legal claim without a [N] citation that maps to a real chunk. The citation filter must cover the whole visible answer, as today.
- A simple question ("Tuổi kết hôn là bao nhiêu?") answered with empty IRAC headings ("Dữ kiện: không có"). The pipeline is uniform; the output format is not.
- One question alone pushing Groq over 8000 TPM in normal cases.
- Breaking existing turns in history (turns saved before this change must still render).

## 3. Constraints

- Groq free tier for `openai/gpt-oss-120b`: 1000 RPD, 8000 TPM (input + output, reasoning included), RPM 30 (assumed). The chain only counts RPM/RPD. A Groq 429 "per minute" is already classified as `phut`, so the chain skips to `gemini-3.6-flash` (20 RPD).
- Context size: a current Điều is 616 characters at p50 and about 1,500 at p90 (measured 08/12/2026). Five Điều come to about 1–3k tokens. These token figures are estimates (2.5–3.5 characters per token) and have not been measured with a tokenizer.
- Each search takes 17–30 s on CPU (rerank of 10 candidates). This is the dominant cost.
- Time target: ≤ 120 s for every question; typical 30–50 s. This replaces NF4 ("Tra cứu ≤ 15 s, Phân tích ≤ 60 s") **(owner agreed with the proposal to raise it to 120 s)**. The e2e timeout is 150 s.
- Every project rule still applies: NFC, citations only via [N] codes, the lawyer disclaimer added by the api, no LLM SDKs (all calls go through `FallbackChain`), pinned versions, everything in Docker.
- LangGraph: `langgraph==1.2.25` (PyPI, 08/12/2026). It depends on `langchain-core`; we use only the graph runtime, never LangChain chat models **(owner: LangGraph only for this stage; Tra cứu code stays as is)**.

## 4. Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| Mode | Two modes chosen by the user | User must know which to pick; two code paths | Rejected by owner |
| | One flow with an automatic classifier (simple → lookup answer only) | Saves gpt-oss calls; misclassification loses the analysis | Rejected by owner: "cứ dùng chung" |
| | **One flow, every question through ① and ②** | About 10–20 s slower for simple questions; 2 gpt-oss calls each | **Chosen (owner)** |
| Missing facts | Pause and ask (`interrupt` + checkpointer) | Precise, but nothing useful after 20–30 s; more machinery | Rejected |
| | **Answer per case, then invite the missing fact** | Useful at once; long answer if many cases (cap 3) | **Chosen (owner)** |
| Search depth | **A: one query per issue at most, 1 supplementary search** | Near the time target; complex cases may say "not enough basis" | **Chosen (owner)** |
| | B: deep (2 queries per issue, 2 rounds) / C: one merged search | 2–4 min and TPM risk / second issue crowded out | Rejected |
| Steps of ② | 4 steps: facts, issues, apply, conclude (apply and conclude both carry the Điều text) | 3 gpt-oss calls, about 5–8k tokens per question, close to the TPM limit | Rejected |
| | **3 steps: facts, issues + coverage check (Điều titles only), apply + conclude in one streamed call** | 2 gpt-oss calls, about 3–5k tokens; the coverage check sees titles, not full text | **Chosen (owner, "cách 2")** |

## 5. The flow

```
question
 ① hieu_cau_hoi   rewrite (flash-lite), unchanged; follow-ups use REWRITE_FOLLOWUP_SYSTEM as today
 ① tim_dieu       hybrid search + rerank, top 5 Điều, unchanged
    └ top rerank < ASK_REFUSAL_THRESHOLD → refusal text, ② skipped (unchanged behaviour)
 ② trich_du_kien  flash-lite: legally relevant facts from the question
 ② xac_dinh_van_de gpt-oss: issues (≤3), missing facts, and whether the found Điều cover each issue
 ② tim_bo_sung    code only: one extra search if ②b asked for it, otherwise "bo_qua"
 ② soan           gpt-oss, streamed: apply + conclude, through the existing CitationStreamFilter
```

### 5.1. ②a `trich_du_kien` (light chain, `generate`)
- Input: the user's question. In a follow-up turn, use the rewritten full question as well (the same thing `answer_messages_followup` receives). Old answers are not passed (D-20).
- Output: a short list of facts in plain lines, or the exact marker `KHONG_CO` when the question is about a general rule with no person-specific facts.
- On failure (quota, overload, fatal, empty): the step is `bo_qua`, and ②b receives the question alone.

### 5.2. ②b `xac_dinh_van_de` (answer chain, `generate`, JSON output)
- Input: question, facts from ②a, and the **list of found Điều by label and title only** (e.g. `D1. Điều 33 Luật HNGĐ 2014: Tài sản chung của vợ chồng`), not their text.
- Output JSON (validated in code):
  ```json
  {"van_de": ["..."], "doi_chieu": ["..."], "thieu_du_kien": ["..."], "truy_van_bo_sung": "..." | null}
  ```
  - `van_de`: 1–3 legal issues; for a general question it is just the question itself;
  - `doi_chieu`: per issue, "<core rule needed> -> <listed Điều that governs it directly, or THIẾU>"; it only forces the coverage check and is not parsed (added 08/12 after the real-question check, where ②b judged coverage enough without Điều 59);
  - `thieu_du_kien`: facts whose absence changes the answer (0–3);
  - `truy_van_bo_sung`: one search query for the most important THIẾU line, or null.
- On failure or invalid JSON: the step is `bo_qua`, there is no supplementary search, and ②c works from the question and facts. The fallback model is flash-lite (§10).

### 5.3. ②b′ `tim_bo_sung` (code only)
- Runs only if `truy_van_bo_sung` is not null. It uses the same retriever, filters and `top_k` as ①.
- New Điều (not already in the list) whose rerank score is ≥ the refusal threshold are **appended** to the article list, at most 3, so the total is at most 8. Because `build_code_table` numbers in input order, the [N] codes of ① Điều do not change.
- It emits a second `dieu` event with the full list. A search error makes the step `loi`, and the flow continues with the ① Điều (no failure of the whole turn).
- **Why not compare the score with ①:** the threshold is a cheap guard against off-topic additions. Its known weakness (it cannot detect missing basis) is accepted.

### 5.4. ②c `soan` (answer chain, `stream`, `restart_mid_stream=True`)
- Replaces today's drafting step. It uses the same chain, citation filter, amendment note, error handling and SSE events (`chu`, `trich_dan`, `lam_lai`, `loi`) as today.
- System prompt: the 7 rules of `ANSWER_SYSTEM`, kept as they are, plus answer-shape rules:
  - if the facts are `KHONG_CO` or ②a was skipped, answer concisely, as Tra cứu does today, with no IRAC headings;
  - otherwise use bold section labels **Dữ kiện**, **Vấn đề pháp lý**, **Quy định áp dụng**, **Phân tích**, **Kết luận và hướng xử lý** (no `#` headings, matching rule 7);
  - if `thieu_du_kien` is not empty, split the analysis into at most 3 cases ("Nếu …"), then end with one sentence asking for the missing facts;
  - if an issue has no basis in the context, say so for that issue instead of guessing.
- User message: context (`build_context` over all Điều), question (plus full question in follow-ups), facts, issues and missing facts.

## 6. LangGraph's role **(Claude's call)**

- The graph covers the preparation part of ②: `trich_du_kien → xac_dinh_van_de → (tim_bo_sung if a query exists)`. ① stays as the existing code in `pipeline.py`, so Tra cứu is untouched. `pipeline.py` runs the graph between the refusal check and its step 6. Step 6 (the streamed `soan`) keeps the existing code (filter, restart, error handling) and only switches its prompt to the analysis prompt and its article list to the graph's result. *(Amended while planning, 08/12/2026: moving the proven streaming and error-handling code into a node would add risk and gain nothing.)*
- Nodes are plain async functions that call `FallbackChain`. Graph state is a TypedDict (question, full question, facts, issues, missing facts, query, articles, code table).
- Nodes push SSE events (`buoc`, `thu_model`, `phan_tich`, `dieu`, segments) through LangGraph's custom stream mode, so the existing event order and the browser contract are kept. The builder verifies the exact streaming API (`stream_mode="custom"` / `get_stream_writer`) against the docs of the pinned version.
- Client disconnect: polled between nodes and during each LLM call, as `_guard` does today. If the client is gone, do not start the next LLM call.
- There is no checkpointer and no new tables for graph state.
- **Honest note:** with option B the graph is almost linear. LangGraph is chosen as the base for later branches (Dân sự, Lao động, guiding-document lookups), not because this version needs it.

## 7. Interfaces and data

- **SSE:**
  - new `buoc` ids `trich_du_kien`, `xac_dinh_van_de`, `tim_bo_sung`, plus the existing `soan`;
  - a new event `phan_tich` `{du_kien: [...]|null, van_de: [...], thieu_du_kien: [...], truy_van_bo_sung: str|null}`, sent after ②b;
  - `dieu` may be sent twice.
- **`lan_hoi.chi_tiet`:**
  - adds `phan_tich` (the same object as the event, plus the ②a and ②b models);
  - `thoi_gian_ms` gains the three new step keys.
  - No schema migration for `lan_hoi` (`chi_tiet` is JSON).
- **Ledger:** migration `0004` adds `'phan_tich'` to `nhat_ky_buoc_chk`. ②a and ②b log with `buoc='phan_tich'` and ②c with `'soan'`, so Groq use per step can be measured. This needs two more `FallbackChain` instances, both with `buoc='phan_tich'`: one for ②a (light model) and one for ②b (`gpt-oss-120b → flash-lite`, see §10).
- **UI:**
  - steps list: Hiểu câu hỏi → Tìm Điều luật → Trích dữ kiện → Xác định vấn đề → Tìm bổ sung → Phân tích và kết luận (the `soan` label changes);
  - the details panel shows facts, issues, missing facts and the supplementary query;
  - turns saved before this change (no `phan_tich`, no new step keys) render as they do today, with the new steps hidden, not shown as pending.
- **Fake provider (e2e and unit tests):** `DemoFakeProvider` must return a valid `KHONG_CO` or fact list for ②a and valid JSON for ②b, so e2e runs without quota.

## 8. Docs to update with the code

- **decisions.md:** D-26, one flow lookup → analysis. It supersedes:
  - the two-mode picture in D-16 (consequences) and scope;
  - the line in D-15 "P4 intermediate steps use flash-lite" (②b now uses gpt-oss);
  - NF4.

  It also records the option-B and "cách 2" choices.
- **scope.md** §2 (two modes) and NF4; **architecture.md** §4.3; **roadmap.md** P4 items; root **CLAUDE.md** first paragraph ("two modes").

## 9. Acceptance

1. Unit tests with the fake provider:
   - each node's success and failure (②a and ②b failures degrade without ending the turn);
   - invalid JSON from ②b;
   - supplementary search appends without changing earlier codes and is capped at 3;
   - refusal still skips ②;
   - at most 2 answer-model calls per question;
   - disconnect between nodes makes no further LLM call.
2. Existing api unit, DB and e2e tests pass. The e2e steps assertions are updated for the new step list.
3. A manual check on 3–5 real questions (1 simple, 2–3 situations from VLegal, 1 follow-up), **only with the owner's consent** because it uses quota. Record the time per step and the token use reported by Groq. If one question uses more than 6k tokens, cap context or reasoning before shipping.
4. Grading the 41 VLegal items with the evaluation.md §3 rubric is the follow-up (roadmap P4.3), not part of this change.

## 10. Settled after the builder check (08/12/2026)

- **Baseline:** the Groq adapter and the per-model providers in `FallbackChain` (D-23..D-25, uncommitted at the time of writing) are finished and tested (234 api unit tests pass). This change builds on them. The new chains reuse the existing settings (`llm_model_light`, `answer_models()`); there are no new env variables.
- **②b fallback (Claude's call):** the ②b chain is `openai/gpt-oss-120b → gemini-3.5-flash-lite`, **not** the answer chain's `gemini-3.6-flash`. The 20 RPD of 3.6-flash is kept for ②c. ②a stays on the light chain alone (changed 09/12/2026: ②a is `flash-lite → gpt-oss-120b`, after flash-lite 503ed on 7 of 41 P4.3 questions).
- **Time (Claude's call):** 120 s is a target, not a hard deadline. There is no time-based skip of the supplementary search.
- **②c shape (Claude's call):** the prompt branches only on the facts. If the facts are `KHONG_CO` or ②a was skipped, use the concise shape. Otherwise use the IRAC labels; if ②b gave no issues, ②c states the issues itself.
- **Fake provider (Claude's call):** `DemoFakeProvider` picks its reply from a marker in the system prompt, as it already reads `system` today. The `LLMProvider` interface does not change.
- **Follow-ups (Claude's call):** ②b's list of Điều comes only from this turn's ① search (plus its own supplementary search). No articles carry over from earlier turns, consistent with D-20.
- **Token guard up front (Claude's call):** supplementary Điều are appended only while the total `build_context` text stays ≤ 9,000 characters (12,000 at first; lowered after the real-question check measured ~6.3k Groq tokens).

## 11. Left to the builder

- The exact Vietnamese wording of the ②a, ②b and ②c prompts, within §5.
- The JSON parsing approach for ②b (strip code fences, tolerate trailing text), and whether to set `max_output_tokens` per step.
- File layout under `services/api/app/` (suggested: `agent/` with `graph.py`, `nodes.py`, `prompts.py`).
- How the UI hides new steps for old turns.
