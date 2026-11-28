# Design: Multi-turn conversations for Lookup mode

- **Date:** 28/11/2026
- **Status:** Awaiting project owner approval
- **Related:** Web v1 (`2026-11-28-web-v1-design.md`), D-15, D-17, D-18, D-19

## 1. Purpose

Currently each question is handled independently: the model does not know the earlier questions. If the user asks "Nam bao nhiêu tuổi được kết hôn?" ("At what age can a man marry?") and then "Còn nữ thì sao?" ("What about women?"), the second question is searched as a standalone question and easily ends in "not found" or the wrong Điều (Article). The history is also only a list of questions (grouped by identical question), not conversations.

The project owner wants:
- The history column to be a **history of conversations**. Each conversation has several questions and the matching answers.
- Within one conversation, follow-up questions are understood in light of the previous turns.

Users: only the project owner, testing on `127.0.0.1` (as in Web v1). This foundation will also be reused later for Case-analysis mode.

## 2. Goals, non-goals, anti-goals

**Goals**
- Follow-up questions ("Còn nữ thì sao?", "Trường hợp đó có ngoại lệ không?" ("Is there an exception in that case?")) are understood correctly and find the right Điều.
- The history column lists conversations; reopening one shows all its turns; F5 does not lose anything.
- It is visible what the model understood the follow-up question to be (technical details column).

**Non-goals (this time)**
- Memory across different conversations.
- Summarizing long conversations with a separate LLM call.
- Renaming, pinning, searching conversations.
- Multiple users (still per D-17: one shared history for the server).

**Anti-goals (count as broken even if they run)**
- The answer makes a legal assertion taken from an old answer without a citation from an Điều found in this turn.
- Extra Gemini calls for every question (the compose-step quota is only 60/day).
- The raw `N…` code or `tra_loi_goc` leaks to the browser or into the prompt of a later turn.

## 3. Constraints

- The project's general constraints still hold: runs in Docker, CPU only, free, ports open only on `127.0.0.1`, pinned versions, Unicode NFC, the Gemini key never reaches the browser.
- No increase in LLM calls per turn: still 1 rewrite (flash-lite) and 1 compose (with a fallback chain as in D-15, D-19).
- The migration lives in `services/ingest/migrations` (alembic, like 0001 and 0002).
- Existing history data must not be lost.

## 4. Approaches considered

| Approach | Description | Gains | Costs |
|---|---|---|---|
| **A. Memory at the rewrite step** (chosen) | Flash-lite reads the 3 most recent turns and rewrites the current question into a full, self-contained question. Searching for Điều and composing use only that full question. | Keeps the citation principle intact; almost no extra tokens; easy to inspect (the rewritten question shows in the technical column) | The answer does not refer back ("as said before"); a bad rewrite breaks the whole turn |
| B. Put the history into the compose step | Hydrogen reads the earlier turns together with the Điều context | More fluent answers | Easily restates old content without citations; costs tokens on the model with the least quota |
| C. A + carry over the previous turn's Điều | The context contains this turn's Điều and the previous turn's Điều | More tolerant of a poor rewrite | Noisy context, easily skewed when the topic changes |

The project owner chose **A** (28/11/2026). If in use it proves to misunderstand, upgrade to C later.

## 5. Design

### 5.1 Data

New table `hoi_thoai`:

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `tieu_de` | text NOT NULL | The first question (NFC, stripped) |
| `tao_luc` | timestamptz NOT NULL DEFAULT now() | |
| `cap_nhat_luc` | timestamptz NOT NULL DEFAULT now() | Updated on each new turn; used to sort the history column |

Table `lan_hoi` gains:
- `hoi_thoai_id uuid NOT NULL REFERENCES hoi_thoai(id) ON DELETE CASCADE`
- `thu_tu int NOT NULL` (1, 2, 3… within the conversation), `UNIQUE (hoi_thoai_id, thu_tu)`
- Index `(hoi_thoai_id, thu_tu)`.

`cau_hoi_chuan_hoa` is kept (no longer used for grouping); the column is not dropped this time. `nhat_ky_goi_llm` is unchanged: deleting a conversation deletes its `lan_hoi` by cascade, the log is kept (`ON DELETE SET NULL`), the quota counter is unchanged.

**Migration 0003** (`services/ingest/migrations/versions/0003_hoi_thoai.py`):
1. Create `hoi_thoai`; add the two columns to `lan_hoi` (temporarily nullable).
2. Migrate old data: each existing `cau_hoi_chuan_hoa` group becomes one `hoi_thoai`. `tieu_de` = the `cau_hoi` of the earliest question, `tao_luc` = earliest, `cap_nhat_luc` = latest. The group's `lan_hoi` become turns, `thu_tu` by ascending `tao_luc`.
3. Set `NOT NULL`, add the constraint and index.
4. `downgrade`: drop the two columns and the `hoi_thoai` table (the group data is re-derived from `cau_hoi_chuan_hoa` as before).

### 5.2 Model memory (approach A)

**Conversation context** fed to the rewrite step: at most the **3 most recent finished turns** (`xong_luc IS NOT NULL`) with a `thu_tu` lower than the current turn in the same conversation, ordered old → new. Unfinished turns (running, or placeholders of a dead process) are skipped and do not take one of the 3 slots. If no turn qualifies, the current turn is handled **exactly like a first question** (no context block, no "CÂU HỎI ĐẦY ĐỦ" line). *(Claude's decision after the review round.)* Each turn consists of:
- the original question;
- that turn's rewritten full question (if any, taken from `chi_tiet.cau_hoi_viet_lai`);
- the answer: only when the status is `xong`, take the display text (`tra_loi`, citation labels are the Điều name, no `N…` code), drop the lawyer disclaimer line, truncate to the first **600 characters** (append "…" if truncated). A `khong_can_cu` turn is written as "(không tìm thấy quy định phù hợp)"; an errored, stopped, or out-of-quota turn is written as "(không có câu trả lời)".

`tra_loi_goc` is never used. A running turn (`xong_luc IS NULL`) is not included.

**A turn without context** (the first question, or no earlier turn qualifies): **kept byte-for-byte** as today: same `REWRITE_SYSTEM`, same `rewrite_messages`, same `ANSWER_SYSTEM` and `answer_messages`. This way the Điều search for a standalone question does not change and the evaluation set does not need re-measuring. *(Claude's decision after the review round.)*

**A turn with context** uses its own prompts, without editing the old ones:
- **Rewrite** with `REWRITE_FOLLOWUP_SYSTEM` (new): receives the conversation context and the current question, returns **one full question that is self-contained** when standing alone: replace "đó", "vậy còn…", "trường hợp này" with concrete content from the earlier turns, use legal terms where appropriate, do not answer the question, one line. **Rule against carrying over old facts:** from the earlier turns take only the *topic, people, situation* being discussed; do not put into the rewrite the numbers, conditions, or legal conclusions that appear in the old answer (for example do not write "Nữ từ đủ 18 tuổi có được kết hôn không?" ("Can a woman from the age of 18 marry?") but write "Nữ bao nhiêu tuổi thì được kết hôn?" ("At what age may a woman marry?")).
  - Message sent to the model: the conversation context sits in a separate block ("CÁC LƯỢT TRƯỚC: …"), and the current question is the **last** user message (the fake provider `DemoFakeProvider` returns the last user message verbatim, so e2e still works).
  - The rewritten question is used for **Điều search** (as now) and for the **compose step**.
- **Compose:** `ANSWER_SYSTEM` is unchanged. The user message (a new function, e.g. `answer_messages_followup`) contains the Điều context as now, then "CÂU HỎI CẦN TRẢ LỜI: <rewritten question>", then "(Nguyên văn người dùng hỏi: <original question>. Câu hỏi cần trả lời chỉ để hiểu ý người hỏi; mọi chi tiết trong đó không phải căn cứ pháp lý, chỉ dựa vào NGỮ CẢNH.)". The compose step does **not** receive old answers. *(The way to reduce the risk of carrying over old facts is the prompt rule at both steps, plus the rewritten question shown in the technical column for the project owner to check; no code-based checker is added. Claude's decision after the review round, the project owner may change it.)*

**A failed rewrite** (out of quota, overloaded, empty) in a turn with context: the Điều search query = the rewritten question of the most recent finished turn (or that turn's original question if it has no rewritten question) + " " + the current question, and the error is written to `viet_lai_loi` as now. The compose step then uses the old `answer_messages` with the original question.

### 5.3 API

- `POST /ask` body: `{ "cau_hoi": str, "hoi_thoai_id": uuid | null }`.
  - `null` (or missing): create a new conversation, `tieu_de` = the question.
  - An id that does not exist: JSON `404` before streaming (like the existing input errors).
  - The placeholder record (`create_placeholder`) is created together with the new conversation (if needed) and updates `cap_nhat_luc`, in the same transaction; `thu_tu` = max + 1.
  - The SSE event `lan_hoi` gains `hoi_thoai_id` and `thu_tu`.
- `GET /history`: list of conversations, most recently updated first, grouped by day as now. Each item: `id`, `tieu_de`, `so_luot`, `cap_nhat_luc`, the last turn's `trang_thai`, `dang_chay` (there is a turn with `xong_luc IS NULL` within the last 10 minutes).
- `GET /history/{hoi_thoai_id}`: `{ id, tieu_de, luot: [public lan_hoi…] }` by ascending `thu_tu` (each turn keeps the existing `_lan_hoi_public` shape, plus `thu_tu`). 404 if it does not exist.
- `DELETE /history/{hoi_thoai_id}`: delete the whole conversation.
- The old routes that take a `lan_hoi` id are replaced, with no compatibility kept (only the project's own UI uses them).

### 5.4 UI

```
┌ Lịch sử ───────────┬ Chat ─────────────────────────────┬ Chi tiết kỹ thuật ┐
│ HÔM NAY            │        Nam bao nhiêu tuổi kết hôn? │ Lượt 2 (đang chọn)│
│ ▸ Nam bao nhiêu…   │ [trả lời 1 … khoản 1 Điều 8]      │ Câu sau viết lại: │
│   Ly hôn thì con…  │                 Còn nữ thì sao?   │ "Nữ bao nhiêu tuổi│
│                    │ [trả lời 2 … điểm a khoản 1 Đ8] ◀ │  được kết hôn?"   │
│                    │ [ Hỏi tiếp…                 Gửi ] │ Điều tìm được …   │
└────────────────────┴───────────────────────────────────┴───────────────────┘
```

- **History column:** each item is a conversation, the title is the first question; Today / Yesterday… day groups as now; a delete button with confirmation ("Xóa cuộc hội thoại này và N lượt hỏi?"); the open item is highlighted.
- **URL:** `/hoi-thoai/[id]` for the open conversation; `/` is the empty page (new conversation). First question of a new conversation: on receiving `lan_hoi`, change the URL to `/hoi-thoai/<id>` (replace, do not add browser history) and reload the history column. Drop the `/muc/[id]` route.
- **Chat pane:** shows all turns in order, each turn consisting of the question bubble, the notices (rewrite due to interruption, citation warning, error with "Hỏi lại"), the answer and the lawyer disclaimer. The step progress card shows only on the running turn and the selected turn. Auto-scrolls down on new text. The input box is at the bottom: placeholder "Hỏi tiếp…" when inside a conversation.
- **Selecting a turn:** clicking a turn selects it (border or light background) and the technical column switches to that turn. The last turn is selected by default; when a new question is sent, the new turn is selected automatically. Clicking a citation in a turn both selects that turn and opens the verbatim Điều.
- **Technical column:** title "Chi tiết kỹ thuật · Lượt N". The section "Câu hỏi sau viết lại" is renamed "Câu hỏi đầy đủ (sau viết lại)". The rest as now.
- **Remove** the "Lần hỏi" tab row.
- **"Hỏi lại"** (on error): resend exactly that question as a new turn at the end of the conversation.
- **"Câu hỏi mới":** go to `/`, a new conversation.
- While running, another question cannot be sent (as now); switching to another conversation while running lets the running turn keep running and be saved normally (like the current behavior with items).

### 5.5 Testing

**Unit (api)**
- Build the conversation context: at most the 3 most recent finished turns, an unfinished turn does not take a slot, truncation at 600 characters, lawyer disclaimer dropped, no `N…`, correct text for `khong_can_cu`/error turns; no qualifying turn gives empty.
- Turn without context: the system prompt and messages of both steps are **exactly equal** to the current version.
- Turn with context: uses `REWRITE_FOLLOWUP_SYSTEM` (with the rule against carrying over old facts), the "CÁC LƯỢT TRƯỚC" block, the current question as the last user message.
- Pipeline: the rewritten question is used for Điều search and is the "CÂU HỎI CẦN TRẢ LỜI" in the compose message; on a failed rewrite the query is the previous question + the current question and the compose message is as before; the compose message does not contain old answers.
- `/ask` with a nonexistent `hoi_thoai_id`: 404 before streaming.

**DB**
- Migration 0003 on old-style sample data: groups become conversations, `thu_tu` correct, `tieu_de` is the earliest question; downgrade runs.
- `thu_tu` increases correctly when adding turns; deleting a conversation deletes its turns, the LLM log remains and `lan_hoi_id` becomes NULL.

**E2E (fake provider)**
- Ask 2 questions in one conversation → the history column has exactly 1 item; the chat pane has 2 turns; after F5 still both turns; clicking turn 1 switches the technical column to turn 1.
- "Câu hỏi mới" → the second conversation is its own item.
- Delete a conversation with confirmation.
- The existing tests (fabricated citation, interruption, out of quota, no basis) run under the new model; the test "asking the same question again groups into one item" is replaced by the conversation test above.

**Real test with Gemini** (the project owner agreed to spend 2 compose calls): "Nam bao nhiêu tuổi thì được kết hôn?" then "Còn nữ thì sao?" → turn 2's full question is about the marriage age for women, citing điểm a khoản 1 Điều 8.

## 6. Done when

1. Migration 0003 runs on the real DB, the old history shows up as conversations, no turn lost.
2. The history column is a list of conversations; reopening shows all turns; F5 does not lose anything.
3. Follow-up questions are rewritten into full questions, shown in the technical column; the real example in §5.5 returns the right Điều.
4. The compose step does not receive old answers; the number of LLM calls per turn does not increase.
5. Selecting a turn switches the technical column; "Hỏi lại" and "Câu hỏi mới" work as in §5.4.
6. All unit, DB, e2e tests pass; `docs/decisions.md` has a new entry (amending D-17 on how history is grouped), `architecture.md` and `roadmap.md` are updated.

## 7. Left to the implementer

- Function names, how to split files in `app/ask` and `app/web`.
- How to compactly show the state of old turns (time, status) in the chat pane.
- The exact wording of `REWRITE_FOLLOWUP_SYSTEM` and the instruction line in the compose message, as long as it conforms to §5.2.
- Whether to scroll to the selected turn when a citation is clicked.
