# Glossary

## Legal

| Term | Explanation |
|---|---|
| **VBQPPL** (legal normative document) | Văn bản quy phạm pháp luật: a document containing general, binding rules of conduct. Examples: Hiến pháp (Constitution), Luật (Law), Nghị định (Decree), Thông tư (Circular). |
| **Thứ bậc văn bản** (hierarchy of documents) | Hiến pháp → Bộ luật/Luật/Nghị quyết của Quốc hội (Code/Law/National Assembly Resolution) → Pháp lệnh, Nghị quyết UBTVQH (Ordinance, Standing Committee Resolution) → Nghị định (Decree) → Quyết định của Thủ tướng (Prime Minister's Decision) → Thông tư (Circular) → local documents. When they conflict, the higher-level document applies. |
| **Số hiệu** (document number) | The identifier of a document. Example: `52/2014/QH13` = number 52, year 2014, National Assembly term 13. `126/2014/NĐ-CP` = a Decree of the Government. |
| **Cấu trúc văn bản** (document structure) | Phần (Part) → Chương (Chapter) → Mục (Section) → **Điều** (Article) → **Khoản** (Clause, numbered 1, 2, 3) → **Điểm** (Point, lettered a, b, c). Not every document has all the levels. |
| **Trích dẫn** (citation) | Written from the smallest level to the largest: "điểm a khoản 1 Điều 8 Luật Hôn nhân và gia đình 2014" (point a, clause 1, Article 8 of the Law on Marriage and Family 2014). |
| **Hiệu lực** (legal effect) | The moment a document starts to be applied; usually different from the promulgation date. |
| **Tình trạng hiệu lực** (effect status) | Còn hiệu lực (in effect) / Hết hiệu lực một phần (partly expired) / Hết hiệu lực toàn bộ (fully expired) / Chưa có hiệu lực (not yet in effect). |
| **Sửa đổi, bổ sung** (amendment and supplement) | A later document changes the content of some Điều of an earlier document. |
| **Thay thế** (replacement) | A new document replaces the whole old document, for example Luật Đất đai 2024 (Land Law 2024) replaces Luật Đất đai 2013 (Land Law 2013). |
| **Bãi bỏ** (repeal) | Ends the effect of part or all of a document without a replacing document. |
| **Văn bản hướng dẫn** (guiding document) | A Nghị định or Thông tư that details or guides the implementation of a Luật. |
| **Pháp điển** (codification) | Systematising the norms still in effect by topic and sub-topic (Bộ Pháp điển, the Codification Collection). |
| **Án lệ** (case law / precedent) | Reasoning and rulings in judgments published by the TANDTC (Supreme People's Court) for courts to study and apply. Outside the current scope. |
| **BLTTDS** (Civil Procedure Code) | Bộ luật Tố tụng dân sự: the procedure for resolving civil and marriage-and-family cases at court. |
| **IRAC** | Issue, Rule, Application, Conclusion: a framework for analysing legal cases. |

## Technical

| Term | Explanation |
|---|---|
| **RAG** | Retrieval-Augmented Generation: find relevant documents, then give them to an LLM to answer based on those documents. |
| **Chunk** | The unit of text that is indexed. In this project it is one Điều, or one Khoản. |
| **Dense vector** | A vector representing meaning, which enables search by meaning. |
| **Sparse vector** | A vector of per-word weights, which enables search by keyword and document number. |
| **Hybrid search** | Combines dense and sparse search. |
| **RRF** | Reciprocal Rank Fusion: merges several result lists by rank. |
| **Rerank** | Uses a dedicated model to re-score the relevance of the top-k candidates, to select more precisely. |
| **Recall@k** | The share of questions whose correct basis is within the first k results. |
| **Agent** | An LLM that decides on its own which tools to call, over multiple steps, to complete a task. |
| **LangGraph** | A library for building agents as a state graph (nodes, edges). |
