# Web v1 Design: test page for Lookup mode

*Date 28/11/2026. Status: **approved by the project owner on 28/11/2026** (reviewer passed). Part of P3 (P3.1, P3.2, P3.3, P3.4). Related: D-03, D-13, D-15, D-16; [scope.md](../../scope.md), [architecture.md](../../architecture.md).*

## 1. Purpose and rationale

The project owner needs a web page to **test by themselves** the Lookup mode (Tra cứu) of the HN&GĐ (marriage & family) legal assistant on their own machine. The only user is the project owner; the page is open only on `127.0.0.1`.

The page serves two main purposes during testing:

- **Knowing at which stage an answer went wrong.** The Điều (Article) search stage may fail to find the right Điều, or find it correctly but the LLM composes it wrongly. So the page always shows technical details next to the answer.
- **Reviewing and comparing earlier questions.** After changing a prompt or switching a model, the project owner reopens an old question to see how the answer changed. So the history is stored durably in Postgres.

Later (P6), the end-user UI part is reused for citizens and students. Then only the technical details column needs to be turned off.

## 2. Goals, non-goals, anti-goals

**Goals:** meet the whole "Done when" list in section 7.

**Non-goals for v1** (the project owner decided not to do):
- Case-analysis mode (Phân tích tình huống) (Web v2, together with P4).
- Follow-up questions: each question is handled independently.
- Answer cache. Considered and dropped: every question always calls a fresh LLM.
- Storing Correct/Incorrect ratings.
- Login, multiple users.
- Phone UI: it only needs to look good on screens from 1280px.
- A screen comparing two answers side by side.
- Searching the history.

**Anti-goals.** Even if it runs, the result is still considered broken if any of the following happens:
- The page shows a citation that does not exist in the DB, or cites an Điều that is no longer in effect (hết hiệu lực) without saying so.
- The Gemini key appears in the browser (in the page's JS or in a response).
- A quota or overload error where the user sees only a raw technical error, or the page hangs without saying anything.
- A question that errored, was stopped, or ran out of quota disappears from the history.

## 3. Constraints

- **Gemini free-tier quota** (D-15), seen at aistudio.google.com/rate-limit on 27/11/2026:

  | Model | RPM | RPD |
  |---|---|---|
  | gemini-4-hydrogen | 5 | 20 |
  | gemini-3.6-flash | 5 | 20 |
  | gemini-3.8-flash | 5 | 20 |
  | gemini-3.5-flash-lite | 15 | 500 |

  - A call that fails with 503 **still counts against RPD**.
  - The quota resets at midnight Pacific time (`America/Los_Angeles`), about 15:00 Vietnam time in winter.
  - Google has no API that returns the remaining calls, so **the system must count by itself**.
- **Time:** searching for Điều (embed, hybrid, rerank 10 candidates on CPU) takes about 16–19 seconds; composing the answer about 4–7 seconds. Total about 25 seconds, over NF4's 15-second target. So step-by-step progress must be shown and the answer streamed. Speed optimization is not part of this design.
- **Project conventions** (CLAUDE.md):
  - Everything runs in Docker. Images and packages are all version-pinned.
  - Ports are open only on `127.0.0.1`.
  - Configuration goes through `.env` + `pydantic-settings`.
  - The LLM sits behind the `LLMProvider` interface.
  - Text is NFC-normalized.
  - Answers always carry the note "does not replace legal advice from a lawyer" ("không thay thế tư vấn luật sư").
- **Security:** the LLM key lives only in the `api` service. The `ui` service never calls Gemini.

## 4. Approaches considered

| Decision | Options | Result |
|---|---|---|
| UI technology | Chainlit (Python, ready-made chat frame) / **Next.js + AI Elements** | Next.js chosen (D-16): more flexible, directly usable when made public. |
| Information for the tester | End-user UI only / **end-user UI + technical details column** | Chose with technical details, to know whether the fault is in the search stage or the compose stage. |
| Where to put the details | Collapse/expand under each answer / **always-visible right column** / sliding drawer | Chose the right column: compare the answer with the verbatim Điều without scrolling. |
| Cache | Exact text / near-meaning / **no cache** | Cache dropped. Near-meaning cache risks returning the wrong answer, e.g. "nam" (male) and "nữ" (female) marriage age. |
| Store Correct/Incorrect ratings | Yes / **no** | Not stored. |
| History storage | localStorage / **Postgres** | Chose Postgres: durable across F5, Docker restarts, other browsers; can also store the technical details to compare old and new runs. History is for **one user, no login**. This is an exception to scope §5, to be recorded as D-17. |
| Wrong citations while the answer is streaming | Stream then strike through the wrong one at the end / do not stream, wait for the check / recompose on error / **stream, check each citation as soon as it is written, a wrong one is never sent out** | The project owner wants streaming but no wrong Điều/Khoản (Clause) may appear. The list of found Điều is available before the model writes, so every citation can be checked immediately (lookup, under 1 ms) without losing the stream. Recomposing was rejected because it costs quota. |
| How the model cites | Model writes `[Điều X, khoản Y]` itself / **model cites only by source code `[N1]`, `api` converts the code into Điều/khoản** | The project owner chose citing by code: the model cannot cite a nonexistent Điều or a Khoản that does not exist, because it can only pick from the list of real codes. The filter is kept as the last safety net. |
| Where the history sits | **Collapsible left column** / drawer sliding from a button in the header | Chose the left column: constantly switching between old questions. |

## 5. What was decided

### 5.1. Layout: three columns

```
┌─ Trợ lý pháp luật HN&GĐ ───────────────────── Lượt còn hôm nay: soạn 53/60 · viết lại 488/500 ┐
│ ☰ Lịch sử         │ Chat                                │ Chi tiết kỹ thuật                    │
│ + Câu hỏi mới     │            [câu hỏi của người dùng] │ Nguyên văn Điều đang chọn            │
│ HÔM NAY           │ Lần hỏi: [27/11 21:04] [28/11 09:15]│   (tình trạng hiệu lực, link vbpl)   │
│  Con trai 19… ×2  │ ┌ câu trả lời … [Điều 8, khoản 1] ┐ │ Câu hỏi sau viết lại                 │
│  Con dưới 36…     │ │ ⚠ không thay thế tư vấn luật sư │ │ Điều tìm được + điểm, ✓ đã trích     │
│ HÔM QUA           │ └─────────────────────────────────┘ │ Model đã dùng (và các lần dự phòng)  │
│  Tài sản riêng…   │ [Nhập câu hỏi…]            [Gửi]    │ Thời gian từng bước, kiểm tra tr.dẫn │
└───────────────────┴─────────────────────────────────────┴──────────────────────────────────────┘
```

The approved sketches are in `.superpowers/brainstorm/4924-1795795325/content/` (`layout.html` option B, `states.html`, `history.html` option A). This directory is not committed.

### 5.2. States

1. **Empty page:**
   - 3 sample questions, click one to ask it.
   - One line stating the data available, e.g. "Luật HN&GĐ 2014 và 6 văn bản hướng dẫn" ("Law on Marriage and Family 2014 and 6 guiding documents"). Taken from the DB, not hard-coded.
2. **Processing:**
   - Show each step: "Hiểu câu hỏi" → "Tìm Điều luật" → "Soạn câu trả lời". Each finished step has a ✓ and its time.
   - The first step must appear **within ≤ 2 seconds** of sending.
   - The details column shows the list of found Điều as soon as it is available, without waiting for composing to finish.
   - The answer appears gradually word by word (stream).
   - **Never show a wrong Điều/Khoản, even during streaming** (the project owner's requirement). Mechanism on the `api` side:
     - Ordinary text is sent immediately.
     - On `[`, hold it back unsent until `]`, then look the code up in the code table. If valid, send the corresponding Điều/Khoản label. If invalid, **send nothing of that citation**, and send a ⚠ marker instead.
     - Apply the same to the phrase "Điều N" (with khoản/điểm/document) appearing in the prose outside brackets. That span is also held back for checking before sending.
     - The check can be done while streaming because the list of found Điều is available before the model starts writing.
   - The input box is locked. There is a **Stop** button.
3. **Answered:**
   - Citations in the form `[Điều 8, khoản 1]` are clickable. Clicking shows in the right column the **verbatim text of that Điều taken from the DB**, with its legal effect status and a vbpl.vn link.
   - A line "Kiểm tra trích dẫn: n/n hợp lệ".
   - **Citing by code** (the project owner's choice):
     - The context given to the model is split into coded items. The code table comes from the DB (`dieu_khoan.cau_truc`, which already has all khoản and điểm), so every code is real. **Split down to the Điểm (Point) level** (the project owner's choice):
       - Each khoản has a code, e.g. `N1` = Điều 8 khoản 1. This code is used when citing the whole khoản, including the lead-in sentence of the khoản.
       - Each điểm in a khoản has a sub-code, e.g. `N1a` = điểm a khoản 1 Điều 8, `N1b` = điểm b.
       - An Điều with no khoản split gets one code for the whole Điều.
       - Codes are numbered continuously across the whole context (`N1`, `N2`, … across all Điều), not restarted for each Điều.
     - The prompt requires the model to cite **only** by code, in the form `[N1]` or `[N1, N3]`, and **not** to write Điều/khoản numbers itself.
     - `api` converts the code into a readable label before sending to the browser, e.g. `[N1a]` → `[điểm a khoản 1 Điều 8, Luật HN&GĐ 2014]`, `[N2]` → `[khoản 2 Điều 8, Luật HN&GĐ 2014]`. The label is clickable and opens the verbatim text in the right column.
   - **Last safety net (the streaming filter):** a code not in the code table (e.g. `[N9]` when only N1–N6 exist) is an invalid citation. If the model writes "Điều N" in prose despite being forbidden, it is also checked: if it matches an Điều in the code table it is kept, otherwise it is treated as invalid.
   - **When there is an invalid citation** *(Claude's decision)*:
     - That spot in the answer is a gray ⚠, with no Điều number.
     - After composing, the answer begins with the warning "Câu trả lời có trích dẫn không khớp văn bản gốc, đừng tin phần có dấu ⚠".
     - The technical details column lists the verbatim rejected citations, so the tester knows what the model fabricated. Only this column is allowed to show them, because it is a testing tool and will be turned off when made public.
     - The question is saved with status `xong` plus a citation-warning flag.
     - No recomposing, because it costs quota.
   - The lawyer disclaimer is always present.
4. **Errors and refusals:**
   - *The whole chain of compose models is out of quota:* a clear message with the time the quota resets. The found Điều are still shown, because the search runs locally and costs no quota.
   - *One model overloaded or out of quota:* automatically switch to the next model. The details pane records which models were tried.
   - *No basis* (the highest rerank score is below the threshold): answer "không tìm thấy quy định…", suggesting how to rephrase. The details pane records the score and threshold. This case **does not call** the compose model.

### 5.3. History

- Each **question** is one record in Postgres. The record contains:
  - the original question and the normalized question;
  - the time;
  - the status: `xong` / `het_luot` / `da_dung` / `khong_can_cu` / `loi`;
  - the answer after citation filtering (the part already sent out, if stopped midway), plus the original the model produced for comparison;
  - all technical details as JSON: the rewrite, the list of Điều with scores, the model and attempts, time per step, the citation-check result.
- **Every question is stored, including errored, stopped, or out-of-quota ones.**
- **Grouping:**
  - Questions with the same normalized question (NFC, lowercase, collapsed whitespace, trailing punctuation removed) are grouped into one item in the history column, shown as `×n`.
  - Inside the item there is a "Lần hỏi" row to switch between the askings. The details column shows exactly the figures of the selected asking.
  - Items are grouped by day: Today, Yesterday, then by specific date.
- **Each item has its own URL**, so F5 reopens exactly the item being viewed.
- An item can be **deleted**, meaning all questions of that item are deleted, with a confirmation prompt.
- The new tables are created with a **new Alembic migration**, in the same migration chain as `0001`. Table and column names follow the Vietnamese-without-diacritics convention.

### 5.4. Quota counting

- `api` records **every LLM call** (model, time, result, including 503 and 429) in Postgres.
- Remaining calls = configured RPD − number of calls in the current Pacific day.
- Each model's RPD goes through `.env`.
- The header shows two numbers:
  - **compose answer:** the total of the chain hydrogen → 3.6-flash → 3.8-flash;
  - **rewrite:** flash-lite.
- The two numbers update after each question.
- When the counter says a model is out of quota, **skip that model** and do not try it (a trial call still costs quota).
- **Two kinds of 429** *(Claude's decision)*:
  - Read the error body (quota id) to distinguish running out **per minute** from running out **per day**.
  - Out per minute: that question moves to the next model, but the model is **not** marked as exhausted for the whole day.
  - Out per day: mark as exhausted until the quota reset.
  - The counter also tracks the number of calls in the last 60 seconds. A model that has reached its RPM is skipped for the moment, to avoid a 429.
- **Every Gemini call by `api`** is written to the same log and counted in the same counter, including the CLI commands that run evaluation, because they share the key and the quota *(Claude's decision)*.

### 5.5. Architecture

```
Trình duyệt ──► ui (Next.js, 127.0.0.1:3000) ──(phía server)──► api (FastAPI, 8000) ──► embedder / Qdrant / Postgres / Gemini
```

- **`ui`:**
  - A new service at `services/ui`, Next.js + AI Elements (built on shadcn/ui), a version-pinned Node image, `package-lock.json` committed.
  - The browser talks only to `ui`. `ui` forwards to `api` **on the server side** (route handler). `api` needs no CORS, and the browser never knows the address or configuration of `api`.
- **`api`, new additions:**
  1. **`LLMProvider` + Gemini adapter (P3.1).**
     - Per [architecture.md](../../architecture.md) §5, add **streaming text generation**. Switching to a fallback model happens only **before** the first text is sent out. If a model fails midway, report the error and save what exists; do not splice text from two models.
     - The fallback chain comes from the existing configuration: `LLM_MODEL_ANSWER`, `LLM_MODEL_ANSWER_FALLBACKS`, `LLM_MODEL_LIGHT`.
     - On 503 or 429, switch **immediately** to the next model, do not retry the same model.
     - Groq is **not** done in v1. The interface still leaves room for it.
     - Business logic does not call the Gemini SDK directly.
  2. **`POST /ask` as an SSE stream (P3.2):**
     - Flow: rewrite the question (flash-lite) → the existing retrieval (hybrid + rerank + merge by Điều, D-13) → check the refusal threshold (P3.3) → compose the answer **only** from the found Điều, each point carrying a citation → check citations: every citation must match a found Điều that exists in the DB.
     - The SSE events sent back must be enough for `ui` to draw the states in 5.2: start/end of each step, the list of Điều, each text chunk **after citation filtering**, each checked citation (valid with the Điều to click, or rejected), the end with the question id and the check summary, classified errors.
     - When the client disconnects (the Stop button), `api` stops generating text (does not call the LLM if not yet called) and saves the question with status `da_dung`.
  3. **Read endpoints:**
     - the history list, grouped;
     - the detail of one item, including its questions;
     - delete one item;
     - the verbatim text of one Điều with legal effect status and vbpl link;
     - remaining calls;
     - the line describing the available data.
- The answer is produced **only** from the found Điều, filtered by legal effect as in D-13. An Điều with `tinh_trang = da_sua_doi` (amended) must be stated clearly in the answer or in the displayed verbatim text.

## 6. Left to the implementer

- The concrete format of the SSE events, and how `ui` converts them into a shape AI Elements / the AI SDK understands.
- The question-rewrite prompt and the answer-compose prompt. Requirements: easy-to-understand Vietnamese (NF8), use only the context, cite only by `[N…]` codes per 5.2. Codes split down to the điểm level (5.2).
- **The refusal threshold value:** set **provisionally** based on the draft evaluation set (not yet approved), written to `.env`. Web v1 **does not wait** for P2.4/P2.6 *(Claude's decision)*. Recalibrate once the evaluation set is approved. The official `ngoai_pham_vi` (out-of-scope) question set is written by the project owner in P3.5. For the demo in item 11, one obviously out-of-scope question is enough (e.g. about traffic law).
- The number of Điều put into the compose context. Suggestion: top-5 after rerank.
- The three sample questions: taken provisionally from the clearly labeled `tra_cuu` questions in the draft. Replaceable after approval.
- Table names, columns, endpoints, the `services/ui` directory structure, the Node and Next.js versions (stable LTS release, hard-pinned).
- How to write tests: unit tests for `LLMProvider` (simulating 503/429), for the fallback chain and the quota counter; one end-to-end Playwright test.

## 7. Done when

**It runs**
1. `docker compose up -d --build` starts the `ui` service. Opening `http://127.0.0.1:3000` shows the three-column page as in 5.1.

**Asking and answering**

2. The empty page has 3 clickable sample questions, and the data description line comes from the DB.
3. After sending:
   - the first step appears within ≤ 2 seconds;
   - the steps are ticked ✓ one after another;
   - the answer appears gradually, and at no moment does it show an invalid Điều/Khoản number.
4. The Stop button cancels a running question. The question is saved with status "đã dừng" (stopped).
5. Every answer has the "không thay thế tư vấn luật sư" note.

**Technical details column**

6. Shows the rewrite, the found Điều with scores (✓ for cited Điều), the model used and the models tried, time per step, the citation-check result.
6b. An invalid citation never appears on the chat screen, even while streaming. Instead there is a ⚠ marker and a warning line, and the details column lists the rejected citations. Tested with a fake LLM that streams out a code not in the table (e.g. `[N9]`) and the phrase "Điều 99" in prose, cut at various positions (e.g. `[N` | `9]`).
6c. The model cites by `[N…]` codes. The browser receives only the Điều/Khoản labels generated by `api` from the code table, never a raw code or a Điều number written by the model itself.
7. Clicking a citation shows the verbatim Điều from the DB, with legal effect status and a vbpl.vn link.

**Quota and errors**

8. The header shows the remaining calls (compose / rewrite), updated after each question.
9. If the main model reports 503 or 429, it switches automatically to the next model, and the details pane records it clearly. A "per-minute" 429 does not cause the model to be treated as exhausted for the whole day.
10. Whole chain out of quota: a clear message with the quota reset time, the found Điều are still shown.
11. No basis: answer "không tìm thấy", the details pane records the score and threshold. The compose model is not called.

**Safety and conventions**

12. The Gemini key does not appear in the browser. Checked with the Network tab and the page's JS code.
13. All ports open only on `127.0.0.1`. Images and npm packages are version-pinned. New variables are in `.env.example`.

**History**

14. The history column has a "+ Câu hỏi mới" button, grouped by day, collapsible or expandable.
15. Every question (including errored, stopped, out-of-quota, no-basis) is saved in Postgres together with its technical details.
16. The history survives F5, `docker compose down` then `up`, and opening in another browser. Each item has its own URL.
17. Asking exactly the same question again groups it into the old item (×n). The "Lần hỏi" row switches between askings, and the details column changes accordingly.
18. An item can be deleted, with a confirmation prompt.

**Automated testing**

19. There are unit tests for the fallback chain, the quota counter (simulating 503, per-minute 429 and per-day 429) and the citation filter during streaming. There is one Playwright test: ask a sample question, then see that the answer has citations, the details column has data, and a new item appears in the history.

**Documentation**

20. Update `roadmap.md` (P3.1–P3.4) and `architecture.md` (§2 the `ui` service, §3 the new tables, §4.2 the `/ask` flow with progress reporting via SSE, §5 `LLMProvider` with the fallback chain and quota counter). Record **D-17**: single-user history stored in Postgres, an exception to scope §5.

Outside this list: the quality metrics (correct citations ≥ 90%, correct answers ≥ 80%, correct refusals ≥ 90%) are the criteria of P3.5, not of Web v1.
