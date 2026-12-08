# Data sources and document list

> ⚠️ The document list below is a **draft**, not yet verified. Before use, each document must have its số hiệu (document number), its legal effect (hiệu lực) status and its amending documents checked against an official source (P1.2).
> A blank "Verified" column means not yet checked.

## 1. Sources

| Source | URL | Content | Notes |
|---|---|---|---|
| National database of legal documents (Ministry of Justice) | https://vbpl.vn | Full text, effect attributes, relation diagram | **Main source**: full text and effect (D-11) |
| Dataset `th1nhng0/vietnamese-legal-documents` | https://huggingface.co/datasets/th1nhng0/vietnamese-legal-documents | Metadata, full-text HTML, **relation graph** taken from vbpl.vn | **Source of document relations** (D-11). CC BY 4.0, snapshot of 23/07/2026 |
| National Legal Portal | https://phapluat.gov.vn | Same as vbpl.vn (same IDs and same data) | Fallback when vbpl.vn is down |
| Legal Codification (Bộ Pháp điển) | https://phapdien.moj.gov.vn | Norms in effect, organized by topic and sub-topic | **Do not crawl**: robots.txt blocks everything (D-11). Manual lookup only when needed |
| Official Gazette (Công báo) | https://congbao.chinhphu.vn | Official publication | Used for manual cross-checking |
| Zalo AI 2021 dataset, ALQAC | See §1.2 | Pairs of question and legal article | Only for a quick embedding test. Documents are outdated |
| ~~thuvienphapluat.vn~~ | — | — | **Do not crawl** (D-07). Datasets derived from this site are not used either |

### 1.1. Survey results (P1.1, 27/11/2026)

| Question | vbpl.vn | phapdien.moj.gov.vn |
|---|---|---|
| Does robots.txt allow it? | **Yes.** `Allow: /`, only `/api/` and `/Pages/` are blocked. Has a sitemap. | **No.** `Disallow: /` |
| Do the terms of use allow collection? | There is no terms-of-use page. The about page says "easy to extract information and download for use". | Not considered, since robots.txt already blocks it |
| URL structure of one document | `https://vbpl.vn/van-ban/chi-tiet/<slug>--<id>`, e.g. `.../luat-hon-nhan-va-gia-dinh-so-52-2014-qh13--36870` | — |
| Is the full text HTML or only attached files? | **Structured HTML**, server-rendered, no JS needed. Original PDF/DOC are also available | — |
| Are there effect attributes? | **Yes**, right in the HTML: `effFrom`, `effTo`, `effStatus` | — |
| Are there amending/guiding relations? | Yes in the interface, but **not in the HTML**. The browser loads them with JS from a separate API. Taken from the HF dataset instead | — |

**vbpl.vn details**

- The site is written in Next.js. Each detail page embeds an `initialDoc` object in the `self.__next_f` payload, containing:
  - `id`, `docNum` (document number), `title`, `docType.name`/`code` (Luật (Law) `Lu`, Nghị định (Decree) `NĐ`, TTLT (Joint Circular) `TTLT_TW`…), `agencyName`
  - `issueDate`, `effFrom`, `effTo`, `effStatus.name`/`code`, `updatedDate`
  - `documentContent.content` points to an RSC chunk containing the full-text HTML
  - `documentContentFileName` (original PDF) and `documentContentFileDocName` (DOC)
  - `documentRelatedList` is a **list of attached files, not document relations**
- `effStatus` codes: `CHL` in effect (còn hiệu lực), `HHL` fully expired (hết hiệu lực), `HHL1P` partially expired. The sub-codes `HHL1P1`, `HHL1P2`, `HHL1P3` mean repealed, corrected, and partially amended/supplemented respectively. There are also the statuses not yet in effect, suspended (fully or partially) and no longer appropriate.
- Each page has a JSON-LD `schema.org/Legislation` tag, containing `legislationIdentifier` and `legislationLegalForce` (`InForce`…). It can be used for cross-checking.
- **The full text is already split by legal structure.** Each paragraph is a tag `<p id="<uuid>" class="prov-…">`:

  | class | Meaning | Example |
  |---|---|---|
  | `prov-chapter` | Chương (Chapter) (2 lines: "Chương II", "KẾT HÔN") | |
  | `prov-section` | Mục (Section) | |
  | `prov-article` | Điều (Article) heading | `Điều 8. Điều kiện kết hôn` |
  | `prov-clause` | Khoản (Clause) | `1. Nam, nữ kết hôn với nhau…` |
  | `prov-item` | Điểm (Point) | `a) …` |
  | `prov-content` | Other paragraph (wording, unnumbered paragraphs) | |

  Counts on Luật 52/2014: 133 `prov-article`, 294 `prov-clause`, 80 `prov-item`. The UUID of each paragraph can serve as a stable key for chunks. The parser (P1.5) follows these classes instead of regex on raw text, but still needs to cross-check Điều headings with regex to catch misassigned classes.
- The content **does not mark** which Điều have been amended or repealed. Effect at the Điều level must be inferred from the affecting documents.
- Sitemap: `https://vbpl.vn/sitemap.xml` points to `sitemap/0..36.xml`. Sitemaps 1–12 are central-level documents (58,030 URLs), 13–36 are local documents. Use the sitemap to **look up a URL from a document number**, without calling the search API.
- The page has an anti-bot script (`/_fec_sbu/…`), but curl with a normal User-Agent still gets HTTP 200 with the full text.
- Document relations (the "Lược đồ" (Diagram) tab, "Lịch sử hiệu lực" (Effect history), and the `hasClauseRelation` flag) are loaded by the browser from `https://vbpl-bientap-gateway.moj.gov.vn/api`. This host has no robots.txt (returns 404) and the API has no public documentation. **Do not call this API** (D-11).
- phapluat.gov.vn shares IDs and metadata with vbpl.vn (`https://phapluat.gov.vn/legal-documents/<id>`). Its robots.txt allows `/api/legal-documents`, but the HTML does not contain relations either (`docRelateEffects: []` even for NĐ 126/2014, a partially expired document).

### 1.2. HuggingFace datasets

| Dataset | License | Content | Assessment |
|---|---|---|---|
| `th1nhng0/vietnamese-legal-documents` | CC BY 4.0 | `metadata` (171,556 documents), `content` (HTML, 5.6GB), `relationships` (1,033,255 edges, 9.4MB file). Taken from vbpl.vn, updated 23/07/2026 | **Use the `relationships` and `metadata` parts.** Do not use `content`, because crawling a few dozen documents directly will be more up to date. Attribution is required (CC BY) |
| `GreenNode/zalo-ai-legal-text-retrieval-vn` | MIT (MTEB version) | Zalo AI 2021: questions and legal articles | 2021 documents, many articles are outdated. Only for a quick embedding test, not as ground truth |
| `nguyenlab/ALQAC` | Gated (must accept terms) | ALQAC 2023–2025 | Same as above. The terms must be read before use |
| `tmquan/thuvienphapluat-vn-vbpl` and similar | — | Taken from thuvienphapluat | **Do not use** (D-07) |
| `CMC-OPENAI/VLegal-Bench` (GitHub) | **CC BY-NC-ND 4.0** + own terms: no modifying or derivative works, no commercial use, credit "Dataset created by CMC-OpenAI" | 10,450 expert-annotated items, 22 tasks, mostly multiple choice. Sources: official sites and law-firm Q&A | Checked 07/12/2026. Family-law items: task 4.2 (IRAC case analysis, 41 items, the answer's Rule cites e.g. "Khoản 2 Điều 9 Luật HNGĐ 2014") and 4.3 (legal opinion, 22). **Candidate for P4** and as gold Điều for Tra cứu, local use only (not committed), with the effect re-check of D-14. Almost no items for the in-scope decrees/circulars |
| `DatNguyenAIML/ViLegalExperts` (paper arXiv 2609.39189) | Not declared on the dataset card (paper CC BY-NC-SA 4.0) | 177K citizen–lawyer consultations, 34 domains incl. marriage & family, expert-verified provision-level evidence, 1.64GB | Checked 07/12/2026. Best fit for retrieval evaluation, but the consultation platforms are **not named** (may include thuvienphapluat, D-07) and the license is unclear. Do not use until both are settled |
| VLQA (arXiv 2507.19995) | Not checked | ~3,000 citizen questions from consultation platforms, annotated with articles by legal professionals | Availability and source platforms not checked |
| `longstnguyen/vlsp2025-qa-*`, `VietGPT-AI/vlsp-legal-dataset-public-test-split`, `ntphuc149/ViBidLQA_v1` | NC-SA gated / gated / Apache-2.0 | VLSP 2025 synthetic Q&A generated with Gemini; multiple-choice tax/land; bidding law only | Not suitable: synthetic, or no marriage & family |

**Notes on `relationships`:**
- Relation labels are written **from the point of view of `doc_id`**, and the same pair of documents can appear in both directions with different labels. For example, Luật 52/2014 has an edge "Văn bản HD, QĐ chi tiết" ("Guiding / detailing document") pointing to NĐ 126/2014. Conversely, NĐ 126/2014 has an edge "Quy định chi tiết, hướng dẫn thi hành" ("Detailing / guiding implementation") pointing to Luật 52/2014.
- There are about 30 labels. The most common are: Căn cứ (Legal basis), Dẫn chiếu (Cross-reference), Văn bản quy định hết hiệu lực (Document that causes expiry), Quy định chi tiết/hướng dẫn thi hành (Detailing/guiding implementation), Thay thế (Replacement), Bãi bỏ (Repeal), Sửa đổi bổ sung (Amendment/supplement), Hợp nhất (Consolidation), Đính chính (Correction), Tạm ngưng hiệu lực (Suspension). P1.3 needs a mapping table from labels to `quan_he_van_ban.loai` and a normalization of relation direction.
- The dataset is a snapshot and may lag behind reality. For in-scope documents, **the status must be cross-checked against the vbpl.vn page at crawl time** (`effStatus` in the HTML). If they differ, follow the page and flag it for manual checking.
- The dataset README holds that legal documents are in the public domain, citing the Law on Access to Information 104/2016/QH13 and the Law on Promulgation of Legal Normative Documents (VBQPPL) 64/2025/QH15. This is the dataset authors' opinion, **not verified**.

### 1.3. Crawl rules
- Respect robots.txt. Space requests at least 2 seconds apart. Set a descriptive User-Agent (containing no personal information).
- Store the raw copy locally so there is no need to re-crawl when the parser is changed.
- Only fetch in-scope documents, do not crawl the whole site.
- vbpl.vn: only fetch the `/van-ban/chi-tiet/...` pages and `sitemap`. Do not call `/api/` and do not call `vbpl-bientap-gateway.moj.gov.vn`.
- phapdien.moj.gov.vn: no automated access.

## 2. Document list by domain

### 2.1. Marriage & family (P1)

| Document | Số hiệu | Role | Verified |
|---|---|---|---|
| Luật Hôn nhân và gia đình 2014 (Law on Marriage and Family 2014) | 52/2014/QH13 | Base law | |
| Nghị định (Decree) detailing a number of articles and implementation measures of the Luật HN&GĐ | 126/2014/NĐ-CP | Guidance | |
| Thông tư liên tịch (Joint Circular) guiding the implementation of a number of provisions of the Luật HN&GĐ | 01/2016/TTLT-TANDTC-VKSNDTC-BTP | Guidance (applied at Court) | |
| Amending and supplementing documents (if any) | — | To be found in P1.2 | |

**Scope fixed (D-12, 27/11/2026).** Status is taken from the vbpl.vn page at crawl time. The "Verified" column = manual verification of the Lược đồ tab.

| vbpl ID | Số hiệu | Status (vbpl.vn) | Number of Điều | Known affecting documents (proposals A–D in `hngd.toml`) | Verified |
|---|---|---|---|---|---|
| 36870 | 52/2014/QH13 | In effect | 133 | (A) Luật 81/2025/QH15: clause 3 of Article 123 | A correct (27/11) |
| 47412 | 126/2014/NĐ-CP | Partially expired | 67 | (B) NĐ 123/2015: repeals Articles 19–50, amends Article 63 | B correct; the Lược đồ has nothing more (27/11) |
| 97615 | 01/2016/TTLT-TANDTC-VKSNDTC-BTP | In effect | 9 | — | |
| 179714 | 207/2025/NĐ-CP | In effect | 17 | — | |
| 181195 | 38/2025/TT-BYT | In effect | 8 | — | |
| 178265 | 120/2025/NĐ-CP | Partially expired | 24 | (D) NĐ 280/2025: repeals Articles 13–17, clause 2 of Article 24 | D correct; the Lược đồ has nothing more (27/11) |
| 132220 | 34/2017/TT-BYT | In effect | 9 | (C) TT 30/2019/TT-BYT: Article 2 (adds Article 10) | C correct (27/11) |

Full report: `data/discover/hngd-*.md` (command `ingest discover --scope hngd`).

**Leads from P1.1 (old table, kept for reference):**

| vbpl ID | Số hiệu | Status on the vbpl.vn page (27/11/2026) | Notes |
|---|---|---|---|
| 36870 | 52/2014/QH13 | In effect (CHL), effective from 01/01/2015 | Dataset: "Thay thế" (Replaces) Luật 22/2000/QH10. The dataset has no edge that amends this Law. Needs verification |
| 47412 | 126/2014/NĐ-CP | **Partially expired (HHL1P)**, effective from 15/02/2015 | Dataset: partially expired because of NĐ 123/2015/NĐ-CP (Law on Civil Status). Need to determine which Điều |
| 97615 | 01/2016/TTLT-TANDTC-VKSNDTC-BTP | In effect (CHL), effective from 01/03/2016 | Guides Luật 52/2014 |
| 179714 | 207/2025/NĐ-CP | (dataset: in effect) | **New candidate:** childbirth by assisted reproductive techniques and surrogacy. The dataset records it as a guiding document of Luật 52/2014. In the dataset, NĐ 10/2015 and NĐ 98/2016 (same topic) have expired |
| 92897 | 123/2015/NĐ-CP | (dataset: partially expired) | Law on Civil Status. Related to marriage registration. Consider whether to include it in the scope |
| 59908 | 02a/2015/TT-BTP | (dataset: fully expired) | Guides NĐ 126 on foreign elements. Rejected |

### 2.2. Civil (P5.1)

| Document | Số hiệu | Role | Verified |
|---|---|---|---|
| Bộ luật Dân sự 2015 (Civil Code 2015) | 91/2015/QH13 | Base law | |
| Nghị quyết (Resolutions) of the Council of Judges of the Supreme People's Court (TANDTC) giving guidance | — | A list needs to be compiled | |

### 2.3. Labor (P5.2)

| Document | Số hiệu | Role | Verified |
|---|---|---|---|
| Bộ luật Lao động 2019 (Labor Code 2019) | 45/2019/QH14 | Base law | |
| Decree detailing labor conditions and labor relations | 145/2020/NĐ-CP | Guidance | |
| Luật Bảo hiểm xã hội 2024 (Law on Social Insurance 2024) | 41/2024/QH15 | Related law (effective from 01/07/2025) | |
| Luật Việc làm 2025 (Law on Employment 2025) | — | Unemployment insurance. Số hiệu and effective date need verification. | |
| Decree on regional minimum wage (latest) | — | The figures change every year | |
| Decree on administrative penalties for violations in labor and social insurance | — | The current document needs verification | |

### 2.4. Procedure, auxiliary (P5.3)

| Document | Số hiệu | Role | Verified |
|---|---|---|---|
| Bộ luật Tố tụng dân sự 2015 (Civil Procedure Code 2015) | 92/2015/QH13 | Only the parts on jurisdiction and filing suit | |
| Resolution on court fees and charges | 326/2016/UBTVQH14 | Court fees | |
| Luật Tổ chức TAND (Law on Organization of the People's Courts) (amended 2025) and related documents | — | Regional People's Courts replace the district level from 01/07/2025 | |

## 3. Notes on changes in the law

- **01/07/2025:** local government reorganized into 2 levels (the district level is dropped) and changes in the court system. Anything about jurisdiction, where to file documents or the resolving authority must follow the new documents.
- Many old guiding documents may have been amended because of this reform, so the "amending/replacing" relation must be checked for each document.
