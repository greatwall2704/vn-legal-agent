# Definition of Scope

*Version 1.0, finalised on 26/11/2026. Any scope change must update this file and record the reason in [decisions.md](decisions.md).*

## 1. Problem

Citizens and students find it hard to learn about the law, for these reasons:
- Documents are scattered: Luật (Law), then guiding Nghị định (Decree), then Thông tư (Circular).
- Documents are frequently amended (sửa đổi, bổ sung) or replaced (thay thế), so it is hard to know which provisions are still in effect (còn hiệu lực).
- Legal language is hard to apply to one's own specific situation.

The project builds an **AI assistant for Vietnamese legal documents**. The assistant answers based on the source documents, **always cites its basis**, and helps analyse real-life situations.

## 2. Goals

| # | Goal | Measured by |
|---|---|---|
| G1 | Correctly answer lookup questions in the 3 chosen domains | Share of correct answers on the evaluation set |
| G2 | Every legal assertion has a verifiable citation to an Điều (Article)/Khoản (Clause)/document | Share of correct citations |
| G3 | No fabrication: when there is no basis, say clearly that nothing was found | Share of correct refusals |
| G4 | Structured case analysis: facts, issue, rule, application, conclusion | Manual evaluation by rubric ([evaluation.md](evaluation.md)) |
| G5 | Runs entirely free, in Docker, on a machine without a GPU | Response time in section 6 |
| G6 | An architecture where each component can be swapped to scale up when there is budget | Changing the LLM/embedding only needs a config change and one adapter |

## 3. Users and usage scenarios

| Stage | User | Need |
|---|---|---|
| Now | The developer (project owner) | Build, test, evaluate |
| Later | **Citizens** | Ask about everyday matters: divorce, inheritance, contracts, workers' rights |
| Later | **Pupils and students** | Look up legal provisions, understand rules, practise case-based exercises |

### One flow: lookup, then analysis (D-26)

There is one input box and no mode switch. Every question first goes through **① Tra cứu (Lookup)**, which finds the relevant Điều. It then goes through **② Phân tích (Analysis)**, which applies those Điều to the user's situation. Lookup was built first (P3); analysis builds on its result (P4).

**Simple question, no personal facts.** The answer is concise, quoting verbatim or summarising the relevant Điều/Khoản, with a link to the source document.

> *"Độ tuổi kết hôn theo luật hiện hành là bao nhiêu?"* ("What is the marriage age under current law?")
> → Nam từ đủ 20 tuổi, nữ từ đủ 18 tuổi (điểm a khoản 1 Điều 8 Luật HN&GĐ 2014). (Men from full 20 years old, women from full 18; point a, clause 1, Article 8 of the Law on Marriage and Family 2014.)

**The user describes a situation.** The answer is built in these steps:
1. Extract the legally relevant facts.
2. Identify the legal issues (at most 3), possibly across several domains, and check whether the Điều found cover them.
3. Find the applicable rules: those from ①, plus at most one supplementary search. Guiding documents (văn bản hướng dẫn) come later.
4. Apply the rules to the facts. If important information is missing, answer by case ("Nếu …", at most 3) and ask the user for the missing fact.
5. Conclude and give a course of action: the options, procedures, competent authority.
6. Attach a disclaimer of liability.

> *"Vợ chồng tôi mua nhà năm 2018 nhưng chỉ đứng tên chồng, giờ ly hôn thì nhà chia thế nào?"* ("My spouse and I bought a house in 2018 but only the husband's name is on it; now that we are divorcing, how is the house divided?")

## 4. In scope (MVP)

### Domains, in order of rollout

| # | Domain | Reason chosen |
|---|---|---|
| 1 | **Hôn nhân & gia đình** (marriage & family) | Few documents, many everyday situations. Suitable for building and testing the pipeline. |
| 2 | **Dân sự** (civil) | The base law (property, contracts, inheritance, compensation). HN&GĐ refers to Dân sự often. |
| 3 | **Lao động** (labour) | Large demand, but many guiding documents and figures that change by year. |
| + | **Thủ tục** (procedure, supporting) | The jurisdiction and filing parts of the BLTTDS (Civil Procedure Code), plus the rules on court fees. Users almost always ask "where do I file, and how much does it cost". |

The specific list of documents and their verification status: [data-sources.md](data-sources.md).

### Features

- F1. Collect and normalise legal documents from official sources, split by Phần (Part), Chương (Chapter), Mục (Section), Điều, Khoản, Điểm (Point).
- F2. Store metadata: số hiệu (document number), document type, issuing body, promulgation date, effective date, effect status (tình trạng hiệu lực), relations between documents.
- F3. Hybrid search (semantic + keyword), with rerank and filtering by domain and effect status.
- F4. Tra cứu (Lookup) with citations: step ① of every question.
- F5. Phân tích (Analysis): step ② of every question (facts, issues, supplementary search, apply and conclude; D-26).
- F6. Use only documents that are **in effect** (còn hiệu lực) when answering. If a provision has been amended, say so clearly.
- F7. A chat UI showing the answer, the citations and the steps the agent took.
- F8. An automated evaluation set for retrieval and citations.

## 5. Out of scope (current stage)

| Item | Reason excluded | When to reconsider |
|---|---|---|
| Legal advice in place of a lawyer, guaranteeing outcomes | Legal and ethical risk | Never |
| Contract review, document drafting | A different problem, needs different data | After P6 |
| Case law (án lệ), court judgments | Large and complex data | After the 3 domains are stable |
| Scanned documents needing OCR | Vietnamese OCR quality is not yet stable | When a source exists only as scans |
| Other domains (Criminal, Land, Traffic...) | Keep the scope narrow so it can be evaluated | After P5 |
| User login, history, payments | No external users yet | P6 |
| English, multilingual | Target users are Vietnamese | No plan yet |

## 6. Non-functional requirements

| Code | Requirement |
|---|---|
| NF1 | **Zero cost**: open models, free-tier APIs, run locally |
| NF2 | **Every service runs in Docker** (docker compose). No runtime installed directly on the machine to run the system. |
| NF3 | Runs on CPU, Docker has 20GB RAM and 6 CPU threads ([environment.md](environment.md)) |
| NF4 | Target response time: ≤ 120 seconds per question, typically 30–50 seconds (D-26; the search step alone takes 17–30 s on CPU) |
| NF5 | Source traceability: every citation leads back to the source document and the right Điều/Khoản |
| NF6 | Do not commit secrets (`.env`). Ports are exposed only on `127.0.0.1`. |
| NF7 | Each component (LLM, embedding, reranker, vector DB) sits behind an interface |
| NF8 | Answer style is easy to understand for people who have not studied law, but terms and citations must be accurate |

## 7. Assumptions

- Official sources (vbpl.vn, phapdien.moj.gov.vn) allow access at a reasonable rate. To be verified in P1.
- The free tier of the Gemini API is enough for development and testing, at the level of a few hundred requests per day.
- The current stage does not process sensitive personal data, so sending questions to a third-party API is allowed.

## 8. Main risks

| Risk | Impact | Mitigation |
|---|---|---|
| Answering from an expired document | **High**: the user acts wrongly | Effect metadata, filtering at search time, warning in the answer |
| LLM fabricates legal provisions or citations | **High** | Answer only from the retrieved context, check that citations really exist in the DB, allow refusal |
| Free tier is limited or changes policy | Medium | LLM behind an interface, with a fallback provider |
| Data source changes HTML structure or blocks crawling | Medium | Store raw copies locally, separate parser, crawl slowly and respect robots.txt |
| Slow CPU when embedding or reranking | Low | Embed once, cache, limit the number of candidates sent to rerank |
| Major legal changes (for example the 2025 reform) | Medium | Store effective dates, have a periodic update process |

## 9. MVP completion criteria

The MVP counts as **"usable"** when it reaches these levels on the evaluation set of the **HN&GĐ domain**:

- Retrieval Recall@5 **≥ 85%**
- Correct-citation rate **≥ 90%**
- Correct-answer rate (graded against the answer key) **≥ 80%**
- Correct-refusal rate on out-of-scope questions **≥ 90%**
- Runs end-to-end with `docker compose up`, with a chat UI

The levels above are initial targets, to be adjusted after real measurements exist in P2 and P3.
