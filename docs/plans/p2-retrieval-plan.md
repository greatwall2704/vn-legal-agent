# P2 execution plan: Retrieval and evaluation (vn-legal-agent)

Should be saved at `D:\projects\vn-legal-agent\docs\plans\p2-retrieval-plan.md`. I did not edit any file in the repo. The files downloaded for the survey are all in the scratchpad.

---

## 0. What has been verified (27/11/2026, with curl, the PyPI/HF API and by reading wheel source code)

**The running system**
- `docker compose ps`: api, postgres (healthy), qdrant v1.15.1. Qdrant has no collection yet.
- Postgres:
  - 390 chunks, average 206 estimated tokens, p50 167, p95 452, max 1122. Total 80,401 estimated tokens. **8 chunks exceed 512**, not 6 as in the brief.
  - `dieu_khoan`: NĐ (Decree) 126/2014 has 67 Điều (Articles) and NĐ 120/2025 has 24 Điều, all `chua_xac_dinh`. The other 5 documents are all `con_hieu_luc`.
- **The api log is warning:** `Qdrant client version 1.20.0 is incompatible with server version 1.15.1`. The cause is that `services/api/requirements.txt` only lists a version range, with no pin. ⇒ Need to pin `qdrant-client==1.15.1`.

**Libraries for bge-m3 (PyPI, 27/11/2026)**

| Option | Finding | Conclusion |
|---|---|---|
| `fastembed` 0.9.1 | Wheel code read. **No bge-m3**, neither dense nor sparse. It has `BAAI/bge-reranker-v2-m3`, taken from the ONNX of `onnx-community/bge-reranker-v2-m3-ONNX` (fp32 2.27GB, int8 0.57GB) | Cannot be used for embedding. Kept as a **fallback for the reranker** if the CPU is too slow |
| `FlagEmbedding` 1.4.2 (24/08/2026) | Pulls in `datasets`, `accelerate`, `sentence_transformers`, `peft`, `ir-datasets`, `sentencepiece`, `protobuf` | Heavy with many unneeded dependencies. Use as an **algorithm reference** |
| `sentence-transformers` 6.3.0 | Dense and CrossEncoder are usable. bge-m3 sparse is not available out of the box | The sparse part still has to be written by hand |
| **transformers 5.24.1 + torch CPU, about 150 lines written by hand** | The sparse algorithm is taken exactly from the FlagEmbedding code (`m3.py` and `_sparse_embedding`): `relu(sparse_linear(last_hidden_state))`, drop cls/eos/pad/unk tokens, take the max per token id, keep only w > 0. Dense takes CLS then L2-normalizes. transformers 5 can still read `pytorch_model.bin` (needs torch ≥ 2.6) | **Proposed** |

- torch CPU is available at `https://download.pytorch.org/whl/cpu`: `torch-2.14.1+cpu` and `2.15.0+cpu`, with cp312 manylinux_2_28 wheels. The torch on PyPI pulls in `cuda-toolkit` and `nvidia-*`, so it **must be installed from the CPU index**.
- **Trap seen in the transformers 5 code:** when a model only has a `.bin` file, `from_pretrained` opens an `auto_conversion` thread that calls the Hub. How to block it: set `DISABLE_SAFETENSORS_CONVERSION=1`, set `HF_HUB_OFFLINE=1`, and load the model from a local directory.
- The dtype parameter in transformers 5 is `dtype=`; `torch_dtype` remains only for backward compatibility.
- Models on HF:

| Model | Commit | Weights | Notes |
|---|---|---|---|
| `BAAI/bge-m3` | `5617a9f61b028005a4858fdac845db406aefb181` | `pytorch_model.bin` 2,271,145,830 bytes, `sparse_linear.pt` 3,516 bytes | Has `tokenizer.json`, no safetensors. MIT |
| `BAAI/bge-reranker-v2-m3` | `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` | `model.safetensors` 2,271,071,852 bytes | Config says `float32`. Apache-2.0 |

- Values in the README used for the parity test (measured in fp16, so allow a tolerance):
  - Dense `[[0.6265, 0.3477], [0.3499, 0.678]]`
  - Lexical score `0.19554`
  - Reranker with the "panda" pair: `[-8.1875, 5.2617]`

**Evaluation datasets**

| Dataset | Actual structure | Number of HN&GĐ (marriage & family) questions |
|---|---|---|
| `GreenNode/zalo-ai-legal-text-retrieval-vn` (MIT, sha `12d76d4d04b94ceada970fcfbe7fec20bfa97389`) | `queries.jsonl` (3,196 questions, `{"_id","text"}`). `qrels/train.jsonl` (2,505 lines) and `qrels/test.jsonl` (793 lines), in the form `{"query-id","corpus-id":"52/2014/qh13+8","score"}`. `corpus.jsonl` 115MB. law_id is lowercase, with the letter đ (`126/2014/nđ-cp`). **The parquet files and datasets-server are mojibake** (`Ä‘`), the `.jsonl` files are correct UTF-8 | **9 qrels point to `52/2014/qh13`** (6 train, 3 test), corresponding to about 7 unique questions. 2 questions appear in both train and test but with different Điều labels. Plus 1 qrel `34/2017/tt-byt`. No NĐ 126/2014 or TTLT (Joint Circular) 01/2016 |
| `nguyenlab/ALQAC` (gated `auto`, sha `699e0d080b010672c2231546a2f4b57bb97b308d`) | Cannot be read without logging in. File list: `ALQAC_2023`/`2024`/`2025` have `law.json`, `train.json`, `*_GOLD.json`; 2024 also has `unverified_train.json` (**exclude this file**). `additional_data/ALQAC_2022_training_data` | Original not yet readable. The copy `another-symato/VMTEB-ALQAC-retrieval` (ALQAC 2023, 620 questions) has **16 questions labeled `52/2014/qh13#N`**, but the text is mojibake and has lost bytes, not recoverable ⇒ the original must be used. Questions are statement-style "…, đúng hay sai?" ("…, true or false?") |
| **New:** `tmquan/pbgdpl-vn-legal-qna` (sha `f17d13e375134c7962d72bba7f5f72f054518eb5`, license `other` "vietnamese-government-public-q-and-a") | A crawl of the legal Q&A section of pbgdpl.gov.vn (Ministry of Justice). 4,593 Q&A pairs, 2007–2021. Fields: `item_id`, `source_url`, `lv_name`, `question_text`, `answer_text`, `date_sent`, `fetch_status`. Questions were sent by citizens, answers were written by a state agency | 134 answers cite "Luật HN&GĐ (năm) 2014" (Law on Marriage and Family 2014) or "52/2014/QH13" (114 answers from 2015 onward). 121 answers have separable Điều numbers. NĐ 126/2014: 18 answers. TTLT 01/2016: 4 answers. 147 answers cite the 2000 law. 151 answers say "Luật HN&GĐ" with no year. Questions are long (median 88 words), suitable for the `tinh_huong` type |

⇒ **Estimate obtained after filtering and checking:** Zalo about 7, ALQAC from 16 to about 40 (unknown for 2024/2025), PBGDPL about 70–110. Total is **enough, above 50**. **Gap:** no dataset has questions for NĐ 207/2025, TT (Circular) 38/2025, NĐ 120/2025 and very few for TT 34/2017. The project owner needs to write about 10–15 `tra_cuu` questions for these documents by hand (§5).

---

## 1. Proposed decisions (the project owner approves, then records D-13 to D-15)

| # | Proposal | Reason |
|---|---|---|
| Q11 | Self-written embedder using **transformers + torch CPU**, not FlagEmbedding | Fewer dependencies, follows the FlagEmbedding algorithm exactly, has a parity test. Reranker fallback: fastembed int8 ONNX |
| Q12 | **Index, Retriever, `/search` and eval runs all live in `services/api`** (`app/retrieval`, `app/evaluation`, CLI `python -m app.cli`). Ingest does not change the DB loading part. The **evaluation-set builder** (download dataset, mapping, checking) goes in `services/ingest` | The Qdrant schema (vector names, payload) lives in only one place, so the index writer and the search reader do not drift apart. No need to change the build context to make a shared package. Ingest already has the HF download function and `textnorm`. Consequence: architecture §4.1 step 5 moves to the api |
| Q13 | **Default filter:** `tinh_trang ∈ {con_hieu_luc, da_sua_doi}`, `trong_pham_vi = true`, filter by `linh_vuc` if known. **Exclude `chua_xac_dinh`** until P1.2 verification is done. `da_sua_doi` is still returned but flagged so P3 states clearly it is "amended" | Never wrongly use a repealed Điều. Consequence: NĐ 126/2014 and NĐ 120/2025 cannot be found until verification is done |
| Q14 | The text to embed in `ngu_canh` mode = `ten_ngan` + Chương (Chapter) + Mục (Section) + `noi_dung`. Can be compared with `noi_dung` mode using an extra collection | Helps distinguish a Luật (Law) from a NĐ and adds semantics from the Chương name. Measured in Batch 6 |
| Q15 | The Qdrant payload **does not contain the full text**. Text for rerank and display is fetched from Postgres by `chunk.id` | Postgres is the source of truth (D-06, D-12) |
| Q16 | Idempotent index: compare `embed_text_sha256` and `embed_model` in the payload. Only embed new or changed chunks; only update the payload when the status changes; delete orphan points | Re-running after each `ingest load` costs almost nothing |
| Q17 | Pin `qdrant-client==1.15.1` to match the server, **keep Qdrant v1.15.1** | The incompatibility warning goes away, P0 is untouched |
| Q18 | The evaluation set **reuses datasets with human-assigned labels**: Zalo, ALQAC, PBGDPL. Take only the question and the Điều label, **not their answers** (`dap_an` left empty, the project owner writes it in P3.5). Labels are mapped to our `dieu_khoan`, content compared (Zalo/ALQAC), expired Điều excluded. The project owner checks **every flagged item** and a **20% random sample (minimum 15 questions per source)** of the clean items | Replaces the view in data-sources §1.2 ("only a quick embedding test") because there is a new reason: labels are human-assigned, there is mapping, content comparison and manual checking. A new decision must be recorded |
| Q19 | Recall@k is computed at the **Điều level**: a chunk is a hit if it belongs to an Điều in `can_cu`, the Khoản need not match. The ranked list is the top-k chunks | A Khoản chunk of the same Điều is still a correct basis (D-05) |
| Q20 | Split `tap` by hash of the id: 30% `dev` for tuning parameters, 70% `test` for reporting "Done when" | Avoids overfitting when tuning parameters |

---

## 2. Structure of changes

```
docker-compose.yml                 # + embedder service, hf_models volume; edit api (mount, env, depends_on); ingest (+ ./eval)
.env.example                       # + Embedder, Retrieval, Evaluation-set blocks
eval/README.md                     # describes the files, template for hand-written questions
eval/hon_nhan_gia_dinh.tu_soan.jsonl   # empty; the project owner writes it
eval/hon_nhan_gia_dinh.jsonl       # generated by `ingest eval-build` (a source allowed to be committed)
services/embedder/
  Dockerfile requirements.txt .dockerignore pytest.ini
  app/__init__.py config.py models.py main.py download.py bench.py
  tests/test_lexical.py tests/test_api_validation.py tests/test_parity_http.py   # parity: marker "model"
services/api/
  Dockerfile (edit) requirements.txt (pin) pytest.ini
  app/config.py (add) main.py (add /search, embedder in /health) cli.py
  app/retrieval/__init__.py types.py embedder_client.py qdrant_store.py db.py indexer.py retriever.py factory.py
  app/evaluation/__init__.py metrics.py dataset.py runner.py report.py rerank_cache.py
  tests/test_qdrant_store.py test_indexer.py test_metrics.py test_dataset.py test_retriever_unit.py
services/ingest/
  ingest/config.py (add hf_token, eval_dir) cli.py (add eval-* commands)
  ingest/eval_sources.py eval_map.py eval_build.py
  tests/test_eval_map.py tests/test_eval_build.py
```

---

## 3. Conventions for the executor (paste into every batch)

- Run every docker command in **PowerShell** at `D:\projects\vn-legal-agent`. Run `[Console]::OutputEncoding=[Text.Encoding]::UTF8` first. Do not use `&&`, use `;`. Call HTTP with `curl.exe`, not the `curl` alias.
- Create and edit files with Write/Edit (UTF-8 **without BOM**).
- Do not edit `.env`, `docs/`, `services/ingest/scope/`. Do not commit.
- The CLI commands in the plan are allowed to write to `data/` and `eval/`. The executor may only hand-create `eval/README.md` and `eval/hon_nhan_gia_dinh.tu_soan.jsonl` (empty).
- Test commands:
  - Ingest: `docker compose run --rm --no-deps --entrypoint pytest ingest -q`
  - Embedder (unit): `docker compose run --rm --no-deps embedder pytest -q -m "not model"`
  - Embedder (parity, the server must be running): `docker compose exec embedder pytest -q -m model`
  - Api: `docker compose exec api pytest -q`
- **Long commands** (model download, indexing about 10 minutes, eval with rerank up to about 1 hour): run in the background (`run_in_background`) or split with `--limit`. Index and rerank both have a cache or progress, so re-running resumes from where it stopped.
- **Do not change on your own:** model revisions, default filter thresholds, the content-match threshold, citation regexes, labels in the evaluation set. Do not edit labels to make metrics look better.
- If pip cannot resolve dependencies, report the error verbatim. The executor **may only** use the fallback version set given in B1.2.
- Load the model **only once**, in the embedder server. Parity tests and bench call over HTTP. Do not load the model in `docker compose exec`, because it would double the RAM within the container's memory limit.

---

## BATCH 1. The `embedder` service (P2.1)

**B1.1 `services/embedder/Dockerfile`**
```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models/hf-home HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    DISABLE_SAFETENSORS_CONVERSION=1 TOKENIZERS_PARALLELISM=false
WORKDIR /app
# CPU torch: MUST come from the CPU index (the PyPI build pulls in CUDA, several GB)
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.1+cpu
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
# A newly created volume takes ownership of /models from the image, so chown before USER
RUN useradd --create-home appuser && mkdir -p /models && chown appuser:appuser /models
USER appuser
EXPOSE 8001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
```
- `.dockerignore`: `__pycache__/`, `*.pyc`, `.pytest_cache/`.
- `pytest.ini`: `[pytest]`, `testpaths = tests`, `pythonpath = .`, `addopts = -p no:cacheprovider`, `markers = model: needs the embedder server running (calls HTTP)`.

**B1.2 `requirements.txt`** (does not contain torch; transformers does not depend on torch so pip does not reinstall it):
```
transformers==5.24.1
tokenizers==0.23.3
huggingface-hub==2.5.0
safetensors==0.8.0
numpy==2.5.5
fastapi==0.165.0
uvicorn==0.54.0
pydantic-settings==2.16.3
pytest==8.3.4
```
**Fallback set** (only used when the set above fails to build or fails parity): `transformers==4.57.6`, `tokenizers==0.22.2`, `huggingface-hub==0.36.2`. The code stays the same because `dtype=` exists since version 4.56.

**B1.3 `app/config.py`**
```python
from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """Embedder configuration (environment variables). Models are pinned by commit for reproducibility."""
    model_config = SettingsConfigDict(extra="ignore")
    embedder_model_root: Path = Path("/models")
    embed_model_id: str = "BAAI/bge-m3"
    embed_model_revision: str = "5617a9f61b028005a4858fdac845db406aefb181"
    rerank_model_id: str = "BAAI/bge-reranker-v2-m3"
    rerank_model_revision: str = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
    embedder_torch_threads: int = Field(4, ge=1, le=16)   # = number of physical cores
    embedder_batch_size: int = Field(8, ge=1, le=64)
    embedder_load_reranker: bool = True

    def model_dir(self, repo_id: str, revision: str) -> Path:
        return self.embedder_model_root / repo_id.replace("/", "__") / revision[:12]

@lru_cache
def get_settings() -> Settings:
    return Settings()
```

**B1.4 `app/models.py` (full code)**
```python
"""bge-m3 (dense + sparse) and bge-reranker-v2-m3 running on CPU with transformers + torch.
Sparse matches FlagEmbedding BGEM3FlagModel: w = relu(sparse_linear(last_hidden_state)); drop cls/eos/pad/unk;
for each token id take the largest w; keep only w > 0. Dense = CLS vector, L2-normalized."""
from __future__ import annotations

import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import torch
from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer

_LOCK = threading.Lock()   # CPU-bound: only one inference at a time (avoids torch thread contention)

def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)

@dataclass
class EmbedOutput:
    dense: list[float] | None
    sparse: dict[int, float] | None
    n_tokens: int          # actual number of tokens (including special tokens), before truncation
    truncated: bool

def lexical_weights(input_ids: list[int], weights: list[float], skip_ids: set[int]) -> dict[int, float]:
    """Merge weights by token id (take max), drop special/padding tokens and weights <= 0."""
    out: dict[int, float] = {}
    for tid, w in zip(input_ids, weights):
        if tid in skip_ids or w <= 0:
            continue
        if w > out.get(tid, 0.0):
            out[tid] = float(w)
    return out

class BgeM3:
    def __init__(self, model_dir: Path, batch_size: int = 8) -> None:
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir)
        self.model = AutoModel.from_pretrained(model_dir, dtype=torch.float32).eval()
        self.sparse_linear = torch.nn.Linear(self.model.config.hidden_size, 1)
        state = torch.load(model_dir / "sparse_linear.pt", map_location="cpu", weights_only=True)
        self.sparse_linear.load_state_dict(state)
        self.sparse_linear.eval()
        t = self.tokenizer
        self.skip_ids = {i for i in (t.cls_token_id, t.eos_token_id, t.pad_token_id, t.unk_token_id) if i is not None}
        self.batch_size = batch_size

    def count_tokens(self, texts: list[str]) -> list[int]:
        enc = self.tokenizer([nfc(x) for x in texts], add_special_tokens=True, truncation=False)
        return [len(ids) for ids in enc["input_ids"]]

    @torch.inference_mode()
    def encode(self, texts: list[str], max_length: int, return_dense: bool = True,
               return_sparse: bool = True) -> list[EmbedOutput]:
        texts = [nfc(x) for x in texts]
        lengths = self.count_tokens(texts)
        order = sorted(range(len(texts)), key=lambda i: -lengths[i])   # group long texts together -> less padding
        results: list[EmbedOutput | None] = [None] * len(texts)
        with _LOCK:
            for start in range(0, len(order), self.batch_size):
                idx = order[start:start + self.batch_size]
                enc = self.tokenizer([texts[i] for i in idx], padding=True, truncation=True,
                                     max_length=max_length, return_tensors="pt")
                hidden = self.model(input_ids=enc["input_ids"], attention_mask=enc["attention_mask"]).last_hidden_state
                dense = torch.nn.functional.normalize(hidden[:, 0], p=2, dim=-1) if return_dense else None
                weights = torch.relu(self.sparse_linear(hidden)).squeeze(-1) if return_sparse else None
                ids = enc["input_ids"].tolist()
                for row, i in enumerate(idx):
                    results[i] = EmbedOutput(
                        dense=dense[row].tolist() if dense is not None else None,
                        sparse=(lexical_weights(ids[row], weights[row].tolist(), self.skip_ids)
                                if weights is not None else None),
                        n_tokens=lengths[i], truncated=lengths[i] > max_length)
        return results  # type: ignore[return-value]

class BgeReranker:
    def __init__(self, model_dir: Path, batch_size: int = 8) -> None:
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir)
        self.model = AutoModelForSequenceClassification.from_pretrained(model_dir, dtype=torch.float32).eval()
        self.batch_size = batch_size

    @torch.inference_mode()
    def score(self, query: str, documents: list[str], max_length: int = 512, normalize: bool = False) -> list[float]:
        q, docs = nfc(query), [nfc(d) for d in documents]
        scores = [0.0] * len(docs)
        order = sorted(range(len(docs)), key=lambda i: -len(docs[i]))
        with _LOCK:
            for start in range(0, len(order), self.batch_size):
                idx = order[start:start + self.batch_size]
                enc = self.tokenizer([q] * len(idx), [docs[i] for i in idx], padding=True,
                                     truncation="longest_first", max_length=max_length, return_tensors="pt")
                logits = self.model(**enc).logits.view(-1).float()
                if normalize:
                    logits = torch.sigmoid(logits)
                for row, i in enumerate(idx):
                    scores[i] = float(logits[row])
        return scores
```

**B1.5 `app/main.py`**
- `lifespan`:
  - Call `torch.set_num_threads(s.embedder_torch_threads)`, and `torch.set_num_interop_threads(1)` wrapped in `try/except RuntimeError`.
  - Check that the file `pytorch_model.bin` (bge-m3) and `model.safetensors` (reranker) exist in `s.model_dir(...)`. If missing, raise `RuntimeError("Chưa có model tại <dir>. Chạy: docker compose run --rm embedder python -m app.download")`.
  - Load `BgeM3`, then `BgeReranker` if `embedder_load_reranker`. Record the load time in `STATE.load_s`.
- Endpoints are written synchronously (`def`). Pydantic models:
  - `EmbedRequest(texts: list[str] (1..64, each element has 1..100000 characters after strip), max_length: int = 2048 (8..8192), return_dense=True, return_sparse=True)`
  - `EmbedResponse(model, revision, data: list[{dense: list[float]|None, sparse: {indices: list[int], values: list[float]}|None, n_tokens, truncated}], elapsed_ms)`
  - `RerankRequest(query: str (1..4000 characters), documents: list[str] (1..100), max_length: int = 512 (16..8192), normalize: bool = False)` returns `{model, revision, scores, elapsed_ms}`
  - `TokensRequest(texts: list[str] (1..2000))` returns `{counts: list[int]}`
  - `GET /health` returns 200 `{"status":"ok", "embed":{model,revision,loaded}, "rerank":{model,revision,loaded}, "load_s":{...}, "torch_threads":N, "torch_version":"…+cpu"}`.
- If the model is not ready, return 503. If the reranker was not loaded but `/rerank` is still called, also return 503.

**B1.6 `app/download.py` (full code)**
```python
"""Download models into the /models volume (run ONCE, needs network):
    docker compose run --rm embedder python -m app.download [--only embed|rerank]"""
from __future__ import annotations
import os
os.environ["HF_HUB_OFFLINE"] = "0"   # The Dockerfile enables offline for the server; the download command needs network. Set BEFORE importing huggingface_hub
import argparse
import sys
from pathlib import Path
from huggingface_hub import snapshot_download
from app.config import get_settings

COMMON = ["config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model"]
EMBED_FILES = COMMON + ["pytorch_model.bin", "sparse_linear.pt"]
RERANK_FILES = COMMON + ["model.safetensors"]
EXPECTED_SIZES = {
    ("BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181"): {"pytorch_model.bin": 2271145830, "sparse_linear.pt": 3516},
    ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"): {"model.safetensors": 2271071852},
}

def fetch(repo_id: str, revision: str, files: list[str], dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    print(f"Tải {repo_id}@{revision[:12]} -> {dest}", flush=True)
    snapshot_download(repo_id=repo_id, revision=revision, local_dir=dest, allow_patterns=files)
    for name in files:
        if not (dest / name).exists():
            raise SystemExit(f"Thiếu {name} sau khi tải {repo_id}")
    for name, size in EXPECTED_SIZES.get((repo_id, revision), {}).items():
        actual = (dest / name).stat().st_size
        if actual != size:
            raise SystemExit(f"{repo_id}/{name}: {actual} byte, mong đợi {size}. Xóa thư mục và tải lại")
    print("  OK", flush=True)

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--only", choices=["embed", "rerank"])
    a = p.parse_args(argv)
    s = get_settings()
    if a.only in (None, "embed"):
        fetch(s.embed_model_id, s.embed_model_revision, EMBED_FILES, s.model_dir(s.embed_model_id, s.embed_model_revision))
    if a.only in (None, "rerank"):
        fetch(s.rerank_model_id, s.rerank_model_revision, RERANK_FILES, s.model_dir(s.rerank_model_id, s.rerank_model_revision))
    return 0

if __name__ == "__main__":
    sys.exit(main())
```
`app/__init__.py` must be **empty**, so that nothing imports huggingface_hub before the `os.environ` line above.

**B1.7 `app/bench.py`** (stdlib only, calls HTTP, default `--url http://127.0.0.1:8001`):
- Sample sentence: `"Đây là câu văn bản dùng để đo tốc độ của mô hình trên CPU, không mang nội dung pháp lý. "`.
- Document = sample sentence × `--doc-sentences 12`. Call `/tokens` to print the real token count of the document.
- Measure:
  1. `/embed` 32 documents (`max_length` 2048), giving seconds/document.
  2. `/embed` 16 short query sentences (1 sample sentence), giving seconds/sentence.
  3. `/rerank` 1 query with 20 documents (`max_length` 512), giving seconds/pair.
- Print JSON with the numbers above, plus estimates:
  - `index_phut ≈ giây_mỗi_token × 80401 / 60`
  - `rerank_giay_moi_truy_van` with N = 10, 20, 30

**B1.8 Tests**
- `test_lexical.py`:
  - `lexical_weights([0, 5, 7, 5, 2, 1], [0.9, 0.1, 0.0, 0.3, 0.8, 0.5], {0, 1, 2, 3}) == {5: 0.3}`.
  - Negative weights are dropped.
- `test_api_validation.py`: use `fastapi.testclient.TestClient(app)` but **replace the lifespan**. Assign `STATE.embedder` a fake object with `encode` and `count_tokens`, then check:
  - `texts=[]` returns 422.
  - 65 texts returns 422.
  - No model returns 503.
- `test_parity_http.py` (`@pytest.mark.model`, calls `http://127.0.0.1:8001` with `urllib`):
  - Dense: `sentences_1 = ["What is BGE M3?", "Defination of BM25"]`, `sentences_2 = ["BGE M3 is an embedding model supporting dense retrieval, lexical matching and multi-vector interaction.", "BM25 is a bag-of-words retrieval function that ranks a set of documents based on the query terms appearing in each document"]`. The inner-product matrix ≈ `[[0.6265, 0.3477], [0.3499, 0.678]]`, tolerance `abs=0.01`.
  - Lexical score `sum(q[t] * d[t])` between `sentences_1[0]` and `sentences_2[0]` ≈ `0.1955 ± 0.01`. Between `sentences_1[0]` and `sentences_1[1]` it equals `0.0`.
  - `/rerank`, `query = "what is panda?"`, documents `["hi", "The giant panda (Ailuropoda melanoleuca), sometimes called a panda bear or simply panda, is a bear species endemic to China."]` gives ≈ `[-8.1875, 5.2617] ± 0.15`.
  - NFC: embedding `unicodedata.normalize("NFD", "Điều kiện kết hôn")` and its NFC version must give the same dense (`abs=1e-5`).

**B1.9 `docker-compose.yml`:** add the service under `services:` and the volume under `volumes:`. **Do not** use `env_file`, so secrets do not get into the container:
```yaml
  embedder:
    build: ./services/embedder
    environment:
      EMBEDDER_TORCH_THREADS: ${EMBEDDER_TORCH_THREADS:-4}
      EMBEDDER_BATCH_SIZE: ${EMBEDDER_BATCH_SIZE:-8}
      EMBEDDER_LOAD_RERANKER: ${EMBEDDER_LOAD_RERANKER:-true}
      OMP_NUM_THREADS: ${EMBEDDER_TORCH_THREADS:-4}
      MKL_NUM_THREADS: ${EMBEDDER_TORCH_THREADS:-4}
    ports:
      - "127.0.0.1:8001:8001"
    volumes:
      - hf_models:/models
      - ./services/embedder:/app      # after editing code run `docker compose restart embedder` (no --reload: model load is slow)
    mem_limit: 10g
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=5).status == 200 else 1)"]
      interval: 15s
      timeout: 10s
      retries: 5
      start_period: 300s
```
Under `volumes:` add `hf_models:`.

Add to `.env.example`:
```
# --- Embedder (services/embedder) ---
# Number of torch threads, should equal the number of physical cores (current machine: 4)
EMBEDDER_TORCH_THREADS=4
EMBEDDER_BATCH_SIZE=8
# Load the reranker at startup (costs about 2.5GB more RAM)
EMBEDDER_LOAD_RERANKER=true
```

**Done when:**
```powershell
docker compose build embedder                                   # succeeds
docker compose run --rm --no-deps embedder python -c "import torch; print(torch.__version__)"   # 2.14.1+cpu
docker compose run --rm --no-deps embedder sh -c "pip list 2>/dev/null | grep -i nvidia; echo done"  # prints only 'done'
docker compose run --rm --no-deps embedder pytest -q -m "not model"                             # 0 failed
docker compose run --rm embedder python -m app.download         # RUN IN BACKGROUND; 2 "OK" lines; about 4.6GB
docker compose up -d embedder; docker compose ps                # embedder (healthy) within at most 5 minutes
curl.exe -s http://localhost:8001/health                        # "status":"ok", "torch_version":"2.14.1+cpu"
docker compose exec embedder pytest -q -m model                 # 4 passed
docker compose exec embedder python -m app.bench
docker stats --no-stream vn-legal-agent-embedder-1
```

**CHECKPOINT 1 (stop, report back):**
- Build time, image size (`docker images vn-legal-agent-embedder`), model download time.
- `load_s` in `/health`, RAM from `docker stats`, the full `bench` output, the parity result.

The architect and the project owner use this to settle Q21 (number of candidates to rerank and `RERANK_MAX_LENGTH`). If parity fails, **do not** go on to Batch 2.

---

## BATCH 2. api: pin dependencies, embedder client, collection, index (P2.2)

**B2.1 `services/api/requirements.txt`** (pin everything):
```
fastapi==0.165.0
uvicorn[standard]==0.54.0
pydantic-settings==2.16.3
psycopg[binary]==3.3.9
qdrant-client==1.15.1
httpx==0.28.1
numpy==2.5.5
typer==0.15.1
click==8.1.8
pytest==8.3.4
```
- `pytest.ini` same as the embedder, without the marker.
- `Dockerfile`: keep as before, only change `COPY app ./app` to `COPY . .`.
- Add `.dockerignore` as above.

**B2.2 `docker-compose.yml` for the `api` service:**
- `volumes` becomes:
  - `./services/api:/app`
  - `./eval:/eval:ro`
  - `./data:/data`
- `environment` adds `EMBEDDER_URL: http://embedder:8001`, `DATA_DIR: /data`, `EVAL_DIR: /eval`.
- `command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir app`.
- `depends_on` adds `embedder: {condition: service_started}`.

Add to `.env.example`:
```
# --- Retrieval (services/api) ---
QDRANT_COLLECTION=legal_chunks
# ngu_canh = document name + Chương/Mục + content; noi_dung = chunk content only
INDEX_TEXT_MODE=ngu_canh
RETRIEVAL_PREFETCH_LIMIT=50
RETRIEVAL_RERANK_CANDIDATES=30
RERANK_MAX_LENGTH=512
QUERY_MAX_LENGTH=512
DOC_MAX_LENGTH=2048
```

**B2.3 `app/config.py`** add the fields:
- `embedder_url: str = "http://embedder:8001"`, `embedder_timeout_s: float = 900.0`, `embedder_request_size: int = Field(16, ge=1, le=64)`
- `qdrant_collection: str = "legal_chunks"`, `index_text_mode: Literal["ngu_canh", "noi_dung"] = "ngu_canh"`
- `doc_max_length: int = 2048`, `query_max_length: int = 512`, `rerank_max_length: int = 512`
- `retrieval_prefetch_limit: int = Field(50, ge=5, le=500)`, `retrieval_rerank_candidates: int = Field(30, ge=1, le=100)`
- `data_dir: Path = Path("/data")`, `eval_dir: Path = Path("/eval")`

**B2.4 `app/retrieval/types.py` (complete, following architecture §5)**
```python
from __future__ import annotations
from dataclasses import dataclass
from typing import Literal, Protocol

@dataclass(frozen=True)
class SparseVec:
    indices: list[int]
    values: list[float]

@dataclass(frozen=True)
class HybridVector:
    dense: list[float]
    sparse: SparseVec
    n_tokens: int = 0
    truncated: bool = False

TINH_TRANG_MAC_DINH: tuple[str, ...] = ("con_hieu_luc", "da_sua_doi")   # Q13, decided by the project owner

@dataclass(frozen=True)
class Filters:
    tinh_trang: tuple[str, ...] = TINH_TRANG_MAC_DINH   # empty = no filter
    linh_vuc: tuple[str, ...] = ()                      # empty = no filter
    chi_trong_pham_vi: bool = True
    so_hieu: tuple[str, ...] = ()

@dataclass
class Chunk:
    chunk_id: str
    dieu_khoan_id: str
    van_ban_id: int
    so_hieu: str
    dieu_so: str
    khoan_so: str | None
    trich_dan: str
    tinh_trang: str
    noi_dung: str
    rerank_text: str              # exactly the text that was embedded (per text_mode)
    score: float                  # score of the last step (fusion/dense/sparse or rerank)
    score_retrieval: float
    score_rerank: float | None = None

SearchMode = Literal["dense", "sparse", "hybrid", "hybrid_rerank"]

class Embedder(Protocol):
    def embed(self, texts: list[str], *, max_length: int = 2048) -> list[HybridVector]: ...

class Reranker(Protocol):
    def rerank(self, query: str, docs: list[str]) -> list[float]: ...

class Retriever(Protocol):
    def search(self, query: str, filters: Filters, k: int) -> list[Chunk]: ...
```

**B2.5 `app/retrieval/embedder_client.py`**
- `class EmbedderError(RuntimeError)`.
- `HttpEmbedder(base_url, timeout_s, request_size, client: httpx.Client | None = None)` has the methods:
  - `health() -> dict`
  - `wait_ready(timeout_s=300) -> dict`: calls `/health` every 5 seconds; on timeout, raise `EmbedderError("embedder chưa sẵn sàng; xem docker compose logs embedder")`.
  - `model_tag() -> str` = `f"{h['embed']['model']}@{h['embed']['revision'][:12]}"`
  - `rerank_tag() -> str`
  - `embed(texts, *, max_length=2048) -> list[HybridVector]`: NFC-normalize before sending, split requests by `request_size`, convert `sparse` to `SparseVec`. Any status other than 200 raises `EmbedderError(status + body[:300])`.
  - `count_tokens(texts) -> list[int]`: split by 500.
- `HttpReranker(base_url, timeout_s, max_length, client=None)` has `rerank(query, docs) -> list[float]`, sending in batches of 50 documents.

**B2.6 `app/retrieval/qdrant_store.py` (complete)**
```python
from __future__ import annotations
from typing import Sequence
from qdrant_client import QdrantClient, models
from app.retrieval.types import Filters, HybridVector, SparseVec

DENSE, SPARSE, DENSE_DIM = "dense", "sparse", 1024
PAYLOAD_INDEXES: dict[str, models.PayloadSchemaType] = {
    "tinh_trang": models.PayloadSchemaType.KEYWORD,
    "linh_vuc": models.PayloadSchemaType.KEYWORD,
    "so_hieu": models.PayloadSchemaType.KEYWORD,
    "trong_pham_vi": models.PayloadSchemaType.BOOL,
    "van_ban_id": models.PayloadSchemaType.INTEGER,
}

class CollectionMismatchError(RuntimeError):
    """The collection exists but its vector configuration differs from what is expected."""

def ensure_collection(client: QdrantClient, name: str, recreate: bool = False) -> bool:
    """Create the collection if it does not exist (returns True). If it exists, check its configuration."""
    if recreate and client.collection_exists(name):
        client.delete_collection(name)
    if not client.collection_exists(name):
        client.create_collection(
            collection_name=name,
            vectors_config={DENSE: models.VectorParams(size=DENSE_DIM, distance=models.Distance.COSINE)},
            sparse_vectors_config={SPARSE: models.SparseVectorParams()},   # do NOT use Modifier.IDF: bge-m3 weights are already learned
        )
        for field, schema in PAYLOAD_INDEXES.items():
            client.create_payload_index(collection_name=name, field_name=field, field_schema=schema, wait=True)
        return True
    params = client.get_collection(name).config.params
    vectors = params.vectors if isinstance(params.vectors, dict) else {}
    dense = vectors.get(DENSE)
    if (dense is None or dense.size != DENSE_DIM or dense.distance != models.Distance.COSINE
            or SPARSE not in (params.sparse_vectors or {})):
        raise CollectionMismatchError(f"Collection {name} khác cấu hình mong đợi; chạy lại với --recreate")
    return False

def build_filter(f: Filters) -> models.Filter | None:
    must: list[models.Condition] = []
    if f.chi_trong_pham_vi:
        must.append(models.FieldCondition(key="trong_pham_vi", match=models.MatchValue(value=True)))
    if f.tinh_trang:
        must.append(models.FieldCondition(key="tinh_trang", match=models.MatchAny(any=list(f.tinh_trang))))
    if f.linh_vuc:
        must.append(models.FieldCondition(key="linh_vuc", match=models.MatchAny(any=list(f.linh_vuc))))
    if f.so_hieu:
        must.append(models.FieldCondition(key="so_hieu", match=models.MatchAny(any=list(f.so_hieu))))
    return models.Filter(must=must) if must else None

def to_qdrant_sparse(v: SparseVec) -> models.SparseVector:
    return models.SparseVector(indices=list(v.indices), values=list(v.values))

def scroll_payloads(client: QdrantClient, name: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    offset = None
    while True:
        points, offset = client.scroll(collection_name=name, limit=256, offset=offset,
                                       with_payload=True, with_vectors=False)
        for p in points:
            out[str(p.id)] = dict(p.payload or {})
        if offset is None:
            return out

def upsert_batch(client: QdrantClient, name: str, ids: Sequence[str], payloads: Sequence[dict],
                 vectors: Sequence[HybridVector]) -> None:
    client.upsert(collection_name=name, wait=True, points=[
        models.PointStruct(id=i, payload=p, vector={DENSE: v.dense, SPARSE: to_qdrant_sparse(v.sparse)})
        for i, p, v in zip(ids, payloads, vectors)])
```

**B2.7 `app/retrieval/db.py`:** `connect(settings)` calls `psycopg.connect(**settings.postgres_conninfo(), row_factory=dict_row)`. The SQL statements:
```sql
-- INDEX_ROWS_SQL
SELECT c.id::text AS chunk_id, c.noi_dung, c.trich_dan, c.khoan_so, c.vi_tri,
       d.id::text AS dieu_khoan_id, d.dieu_so, d.tinh_trang, d.chuong, d.muc,
       v.id AS van_ban_id, v.vbpl_id, v.so_hieu, v.ten_ngan, v.loai, v.linh_vuc,
       v.tinh_trang AS tinh_trang_van_ban, v.trong_pham_vi, v.ngay_hieu_luc
FROM chunk c JOIN dieu_khoan d ON d.id = c.dieu_khoan_id JOIN van_ban v ON v.id = c.van_ban_id
WHERE v.trong_pham_vi ORDER BY v.id, c.thu_tu;
-- HYDRATE_SQL: same SELECT, but WHERE c.id = ANY(%s::uuid[])
-- TITLES_SQL (for smoke-titles):
SELECT d.id::text AS dieu_khoan_id, d.dieu_tieu_de, v.so_hieu FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id
WHERE v.trong_pham_vi AND length(d.dieu_tieu_de) >= 8;
```

**B2.8 `app/retrieval/indexer.py` (the hard part, complete code)**
```python
from __future__ import annotations
import hashlib, time, unicodedata
from dataclasses import dataclass, field
from typing import Callable, Mapping

@dataclass(frozen=True)
class IndexRow:
    chunk_id: str
    embed_text: str
    payload: dict

@dataclass
class SyncPlan:
    to_embed: list[IndexRow] = field(default_factory=list)
    to_update_payload: list[IndexRow] = field(default_factory=list)
    to_delete: list[str] = field(default_factory=list)
    unchanged: int = 0

def nfc(s: str) -> str: return unicodedata.normalize("NFC", s)

def build_embed_text(row: Mapping, mode: str) -> str:
    if mode == "noi_dung":
        return nfc(row["noi_dung"])
    parts = [row.get("ten_ngan") or row.get("so_hieu") or "", row.get("chuong") or "", row.get("muc") or "", row["noi_dung"]]
    return nfc("\n".join(p for p in parts if p))

def build_payload(row: Mapping, text_sha: str, model_tag: str, mode: str) -> dict:
    nhl = row.get("ngay_hieu_luc")
    return {
        "chunk_id": row["chunk_id"], "dieu_khoan_id": row["dieu_khoan_id"], "van_ban_id": int(row["van_ban_id"]),
        "vbpl_id": row["vbpl_id"], "so_hieu": row["so_hieu"], "loai": row["loai"],
        "linh_vuc": list(row["linh_vuc"] or []), "trong_pham_vi": bool(row["trong_pham_vi"]),
        "tinh_trang": row["tinh_trang"], "tinh_trang_van_ban": row["tinh_trang_van_ban"],
        "dieu_so": row["dieu_so"], "khoan_so": row["khoan_so"], "vi_tri": int(row["vi_tri"]),
        "trich_dan": row["trich_dan"], "ngay_hieu_luc": nhl.isoformat() if nhl else None,
        "embed_text_mode": mode, "embed_text_sha256": text_sha, "embed_model": model_tag,
    }

def rows_to_index(db_rows: list[Mapping], mode: str, model_tag: str) -> list[IndexRow]:
    out = []
    for r in db_rows:
        text = build_embed_text(r, mode)
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        out.append(IndexRow(r["chunk_id"], text, build_payload(r, sha, model_tag, mode)))
    return out

def plan_sync(rows: list[IndexRow], existing: dict[str, dict], force: bool = False) -> SyncPlan:
    """Pure function: compare the DB with the payloads currently in Qdrant."""
    plan = SyncPlan()
    for r in rows:
        old = existing.get(r.chunk_id)
        if (force or old is None or old.get("embed_text_sha256") != r.payload["embed_text_sha256"]
                or old.get("embed_model") != r.payload["embed_model"]):
            plan.to_embed.append(r)
        elif old != r.payload:
            plan.to_update_payload.append(r)
        else:
            plan.unchanged += 1
    wanted = {r.chunk_id for r in rows}
    plan.to_delete = sorted(pid for pid in existing if pid not in wanted)
    return plan
```
`run_index(conn, qclient, embedder, collection, mode, *, doc_max_length, batch_size=16, force=False, recreate=False, dry_run=False, log: Callable[[str], None] = print) -> dict`:
1. `embedder.wait_ready()`, then get `tag = embedder.model_tag()`.
2. Read the chunk rows from the DB.
3. If not `dry_run`, call `ensure_collection`.
4. Get `existing = scroll_payloads(...)`. If the collection does not exist yet, use `{}`.
5. Compute the plan and print the line `Tổng chunk DB: N | embed: a | cập nhật payload: b | xóa: c | giữ nguyên: d`.
6. Embed in batches of 16, upserting each batch immediately (so a re-run can resume). Print `embed i/a (x.x s)`. Count the chunks that were truncated (`truncated`).
7. Call `overwrite_payload(collection_name, payload=r.payload, points=[r.chunk_id], wait=True)` for each row that needs a payload update.
8. Call `delete(points_selector=models.PointIdsList(points=...))` for the orphan points.
9. Check `qclient.count(collection, exact=True).count == N`. Raise on mismatch.

Return a stats dict.

`check_index(conn, qclient, embedder, collection, mode) -> list[str]`:
- List missing chunks, chunks with a stale embedding (different sha or model), payload mismatches (print the names of the differing keys), orphan points, and `embed_text_mode` different from `mode`.
- Empty means OK.

**B2.9 `app/cli.py`** (typer, `app = typer.Typer(no_args_is_help=True, add_completion=False)`, with `if __name__ == "__main__": app()` at the end of the file):
- `index [--collection C] [--text-mode M] [--force] [--recreate] [--dry-run]`
- `index-check [--collection C] [--text-mode M]`: exit 1 if there are problems.
- `tokens-report`:
  - Call `/tokens` for every chunk. Print p50/p95/max of the real tokens, the average ratio `real/estimated`, the number of chunks > 512 and > `DOC_MAX_LENGTH`.
  - List the 10 longest chunks (citation, real tokens, estimated tokens).
  - This is the data for calibrating `TOKEN_FACTOR` (risk 8 of P1). **Do not** change chunking on your own.

**B2.10 Tests**
- `test_qdrant_store.py`:
  - `build_filter(Filters())` has exactly 2 conditions: `trong_pham_vi` and `tinh_trang` with `any == ["con_hieu_luc", "da_sua_doi"]`.
  - `Filters(tinh_trang=(), chi_trong_pham_vi=False)` returns `None`.
  - With `linh_vuc` set, an extra `linh_vuc` condition is produced.
- `test_indexer.py`:
  - Data: 3 fake rows, model tag `"m@1"`.
  - (a) `existing = {}` gives `to_embed == 3`.
  - (b) `existing` = the payloads of those very rows gives `unchanged == 3`.
  - (c) Changing the `tinh_trang` of one row puts that row in `to_update_payload`, `to_embed` is empty.
  - (d) Changing the `noi_dung` of one row puts it in `to_embed`.
  - (e) Changing the model tag puts all 3 in `to_embed`.
  - (f) If `existing` has an unknown id, that id is in `to_delete`.
  - (g) `build_embed_text` in `ngu_canh` mode skips empty parts: with no `muc`, no blank line appears.

**Done when:**
```powershell
docker compose up -d --build api
docker compose logs api --tail 30                 # NO MORE "incompatible with server version"
docker compose exec api pytest -q                 # 0 failed
docker compose exec api python -m app.cli index --dry-run     # "embed: 390 | ... | xóa: 0"
docker compose exec api python -m app.cli index               # RUN IN BACKGROUND; when the command ends: count == 390
docker compose exec api python -m app.cli index               # "embed: 0 | cập nhật payload: 0 | xóa: 0 | giữ nguyên: 390"
docker compose exec api python -m app.cli index-check         # OK, exit 0
docker compose exec api python -m app.cli tokens-report       # attach the output
curl.exe -s http://localhost:6333/collections/legal_chunks    # points_count 390, vectors dense 1024 Cosine, sparse_vectors "sparse"
```
The number 390 is per the current DB. If `ingest stats` gives a different number, go by the DB.

---

## BATCH 3. Hybrid search, rerank, `/search` (P2.3)

**B3.1 `app/retrieval/retriever.py` (the hard part)**
```python
from __future__ import annotations
from typing import Callable, Literal
import psycopg
from qdrant_client import QdrantClient, models
from app.retrieval.db import HYDRATE_SQL
from app.retrieval.indexer import build_embed_text
from app.retrieval.qdrant_store import DENSE, SPARSE, build_filter, to_qdrant_sparse
from app.retrieval.types import Chunk, Embedder, Filters, HybridVector, Reranker

class QdrantRetriever:
    def __init__(self, qclient: QdrantClient, collection: str, embedder: Embedder,
                 connect: Callable[[], psycopg.Connection], mode: Literal["dense", "sparse", "hybrid"] = "hybrid",
                 prefetch_limit: int = 50, query_max_length: int = 512, text_mode: str = "ngu_canh") -> None:
        self.q, self.collection, self.embedder, self.connect = qclient, collection, embedder, connect
        self.mode, self.prefetch_limit, self.query_max_length, self.text_mode = mode, prefetch_limit, query_max_length, text_mode

    def embed_query(self, query: str) -> HybridVector:
        return self.embedder.embed([query], max_length=self.query_max_length)[0]

    def search(self, query: str, filters: Filters, k: int) -> list[Chunk]:
        return self.search_vector(self.embed_query(query), filters, k)

    def search_ids(self, hv: HybridVector, filters: Filters, k: int) -> list[tuple[str, float]]:
        flt = build_filter(filters)
        if self.mode == "dense":
            resp = self.q.query_points(self.collection, query=hv.dense, using=DENSE, query_filter=flt, limit=k, with_payload=False)
        elif self.mode == "sparse":
            if not hv.sparse.indices:
                return []
            resp = self.q.query_points(self.collection, query=to_qdrant_sparse(hv.sparse), using=SPARSE,
                                       query_filter=flt, limit=k, with_payload=False)
        else:
            prefetch = [models.Prefetch(query=hv.dense, using=DENSE, filter=flt, limit=self.prefetch_limit)]
            if hv.sparse.indices:
                prefetch.append(models.Prefetch(query=to_qdrant_sparse(hv.sparse), using=SPARSE, filter=flt,
                                                limit=self.prefetch_limit))
            resp = self.q.query_points(self.collection, prefetch=prefetch, query=models.FusionQuery(fusion=models.Fusion.RRF),
                                       query_filter=flt, limit=k, with_payload=False)
        return [(str(p.id), float(p.score)) for p in resp.points]

    def hydrate(self, scored: list[tuple[str, float]]) -> list[Chunk]:
        if not scored:
            return []
        with self.connect() as conn:
            rows = {r["chunk_id"]: r for r in conn.execute(HYDRATE_SQL, ([i for i, _ in scored],)).fetchall()}
        out = []
        for cid, s in scored:                       # keep the ranking order; drop ids no longer in the DB (index drift)
            r = rows.get(cid)
            if r is None:
                continue
            out.append(Chunk(chunk_id=cid, dieu_khoan_id=r["dieu_khoan_id"], van_ban_id=r["van_ban_id"],
                             so_hieu=r["so_hieu"], dieu_so=r["dieu_so"], khoan_so=r["khoan_so"], trich_dan=r["trich_dan"],
                             tinh_trang=r["tinh_trang"], noi_dung=r["noi_dung"],
                             rerank_text=build_embed_text(r, self.text_mode), score=s, score_retrieval=s))
        return out

    def search_vector(self, hv: HybridVector, filters: Filters, k: int) -> list[Chunk]:
        return self.hydrate(self.search_ids(hv, filters, k))

class RerankingRetriever:
    def __init__(self, base: QdrantRetriever, reranker: Reranker, candidates: int = 30) -> None:
        self.base, self.reranker, self.candidates = base, reranker, candidates

    def search(self, query: str, filters: Filters, k: int) -> list[Chunk]:
        return self.search_vector(query, self.base.embed_query(query), filters, k)

    def search_vector(self, query: str, hv: HybridVector, filters: Filters, k: int) -> list[Chunk]:
        cands = self.base.search_vector(hv, filters, max(k, self.candidates))
        if not cands:
            return []
        scores = self.reranker.rerank(query, [c.rerank_text for c in cands])
        for c, s in zip(cands, scores):
            c.score_rerank = s
            c.score = s
        return sorted(cands, key=lambda c: c.score, reverse=True)[:k]
```
`HYDRATE_SQL` needs to be edited to also include `ten_ngan`, `chuong`, `muc`, because `build_embed_text` uses these three columns.

**B3.2 `app/retrieval/factory.py`:** `make_retriever(settings, mode: SearchMode, *, collection=None, text_mode=None, rerank_candidates=None, reranker: Reranker | None = None) -> Retriever`.
- Create `QdrantClient(url=settings.qdrant_url, timeout=30)`, `HttpEmbedder`, and `connect = lambda: db.connect(settings)`.
- For mode `hybrid_rerank`, wrap with `RerankingRetriever(QdrantRetriever(mode="hybrid"), reranker or HttpReranker(...))`.

**B3.3 `app/main.py`:**
- Add `_check_embedder()` to `/health`: `httpx.get(f"{embedder_url}/health", timeout=3)`. The result does **not** affect the overall `status` (keeping P0's criterion intact).
- Add `POST /search` accepting `SearchRequest(query: str (1..2000), k: int = 5 (1..50), mode: SearchMode = "hybrid_rerank", tinh_trang: list[str] | None = None, linh_vuc: list[str] = [])`. `tinh_trang = None` means use the default, `[]` means no filter.
- Response: `{"mode", "k", "filters", "elapsed_ms", "hits": [{"trich_dan", "so_hieu", "dieu_so", "khoan_so", "tinh_trang", "score", "score_retrieval", "score_rerank", "noi_dung"}]}`.
- If the embedder fails, return 503 with a message.
- Retriever cached with `functools.lru_cache(maxsize=8)` per mode.

**B3.4 CLI**
- `search QUERY [--mode hybrid_rerank] [--k 5] [--all-status] [--query-file PATH]`. `--query-file` reads a UTF-8 file, as a fallback when PowerShell corrupts diacritics. Prints a table: rank, citation, status, score, first 120 characters of the content.
- `smoke-titles [--n 20] [--seed 1] [--mode hybrid]`:
  - Take the `dieu_tieu_de` values that **appear only once** in the DB, and randomly pick n of them as queries.
  - Filter with `Filters(tinh_trang=(), linh_vuc=())` because NĐ 126 is currently `chua_xac_dinh`.
  - Count the queries for which the Điều with that title is in the top 5, then print the rate.
  - This is a technical check, not a legal evaluation.

**B3.5 Test `test_retriever_unit.py`:**
- Use a fake Qdrant (an object with `query_points` that records the parameters) and a fake embedder.
- Mode `hybrid` produces 2 prefetches whose `using` are `"dense"` and `"sparse"` respectively, with a `FusionQuery`.
- Empty sparse leaves only 1 prefetch.
- Mode `sparse` with empty sparse returns `[]`.
- `RerankingRetriever` sorts correctly by the fake reranker's scores and cuts to k.
- `hydrate` drops ids that are not in the fake DB.

**Done when:**
```powershell
docker compose exec api pytest -q
docker compose exec api python -m app.cli smoke-titles --n 20 --seed 1 --mode hybrid   # >= 16/20; if lower, STOP and report
docker compose exec api python -m app.cli smoke-titles --n 20 --seed 1 --mode dense
docker compose exec api python -m app.cli smoke-titles --n 20 --seed 1 --mode sparse
```
Call `/search` from PowerShell:
```powershell
$body = @{ query = "Điều kiện kết hôn"; k = 5; mode = "hybrid_rerank" } | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8000/search -Method Post -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($body)) | ConvertTo-Json -Depth 5
```
Expected: 5 hits, every `tinh_trang` in `{con_hieu_luc, da_sua_doi}`, a `score_rerank` present, and an `elapsed_ms` present. **Record the `elapsed_ms` of `hybrid_rerank`.**

---

## BATCH 4. Evaluation-set builder (P2.4, in `services/ingest`, can be done in parallel with Batches 1–3)

**B4.0 Preparation**
- `docker-compose.yml`, service `ingest`: add the volume `./eval:/eval` and env `EVAL_DIR: /eval`.
- `ingest/config.py` adds:
  - `hf_token: SecretStr = SecretStr("")`, `eval_dir: Path = Path("/eval")`
  - `eval_commit_sources: str = "zalo,tu_soan"`
  - Property `eval_src_dir = data_dir / "eval_src"` and `eval_work_dir = data_dir / "eval"`
- `.env.example` adds:
```
# --- Evaluation set (services/ingest) ---
# HF token with read permission. ONLY needed for ALQAC (gated dataset); leave empty if unused
HF_TOKEN=
# Sources written to eval/ (committed to git); other sources are written to data/eval/*.local.jsonl
EVAL_COMMIT_SOURCES=zalo,tu_soan
```
- Create `eval/README.md` (describes the files and the template in §5) and `eval/hon_nhan_gia_dinh.tu_soan.jsonl` (empty).

**B4.1 `ingest/eval_sources.py`**
```python
SOURCES: dict[str, dict] = {
    "zalo": {"repo": "GreenNode/zalo-ai-legal-text-retrieval-vn", "revision": "12d76d4d04b94ceada970fcfbe7fec20bfa97389",
             "files": ["queries.jsonl", "qrels/train.jsonl", "qrels/test.jsonl", "corpus.jsonl"], "gated": False, "license": "MIT"},
    "pbgdpl": {"repo": "tmquan/pbgdpl-vn-legal-qna", "revision": "f17d13e375134c7962d72bba7f5f72f054518eb5",
               "files": ["data/qa.jsonl", "README.md"], "gated": False,
               "license": "other: vietnamese-government-public-q-and-a (pbgdpl.gov.vn)"},
    "alqac": {"repo": "nguyenlab/ALQAC", "revision": "699e0d080b010672c2231546a2f4b57bb97b308d", "gated": True,
              "license": "gated: đọc điều khoản trên HF", "files": [
                  "ALQAC_2023/law.json", "ALQAC_2023/train.json", "ALQAC_2023/public_test_GOLD.json", "ALQAC_2023/private_test_GOLD.json",
                  "ALQAC_2024/law.json", "ALQAC_2024/train.json", "ALQAC_2024/public_test_GOLD.json", "ALQAC_2024/private_test_GOLD.json",
                  "ALQAC_2025/law.json", "ALQAC_2025/train.json", "ALQAC_2025/private_test_GOLD.json",
                  "additional_data/ALQAC_2022_training_data/law.json", "additional_data/ALQAC_2022_training_data/question.json"]},
}   # do NOT download ALQAC_2024/unverified_train.json (unchecked labels)
```
- `download_source(settings, name, force=False) -> dict`:
  - URL `https://huggingface.co/datasets/{repo}/resolve/{revision}/{path}`, stream the download to `data/eval_src/<name>/<path>`.
  - Write a `.part` file then rename it. Compute sha256. Write `manifest.json`.
  - For a gated source, add the header `Authorization: Bearer <token>`. If the token is missing, report `[BỎ QUA] alqac: chưa có HF_TOKEN`. On 401/403, report: "Chưa được cấp quyền: đăng nhập HF, đồng ý điều khoản dataset, tạo token read, điền HF_TOKEN trong .env".
  - Never log the token.
- `iter_jsonl(path)`: read `utf-8-sig`, skip empty lines.
- `MOJIBAKE_RE = re.compile(r"Ã.|Ä[‘\x90]|á»|áº")`. Text matching this regex raises `ValueError` with the file name (a sign that a parquet was read by mistake).
- A reader function for each source, each returning `list[RawQuestion]`. `RawQuestion` consists of: `source, qid, split, text, labels: list[SourceLabel(law_id, dieu, khoan=None)], extra: dict`.
  - `load_zalo(dir)`:
    - Questions come from `queries.jsonl` (`_id`, `text`).
    - Labels come from the qrels: `corpus-id.rpartition("+")` gives `(law_id, dieu)`.
    - The corpus is read line by line, keeping only ids whose `so_hieu_key(law_id)` is in scope. The key is `_id`, or `id` if absent. `extra["article_text"][corpus_id] = title + "\n" + text`.
  - `load_pbgdpl(dir)`:
    - Take only lines with `fetch_status == "ok"`.
    - `text = question_text`. `extra` contains `answer_text`, `date_sent`, `source_url`, `lv_name`.
    - **Do not** keep `sender_name`.
    - `labels` is left empty; Batch 4.2 will extract them from the answer.
  - `load_alqac(dir)`: lenient reading because the real format has not been seen.
    - Question list: take the top-level `list`, or `data["data"]`.
    - `qid` takes the first key present in `("question_id", "id", "qid")`.
    - `text` takes the first key present in `("text", "question", "content", "question_content", "statement")`.
    - Labels come from `("relevant_articles", "relevant_laws", "articles")`, each element containing `law_id` and `article_id`.
    - `law.json`: a list of entries with `id` or `law_id`, and `articles` as a list of `{id|article_id, text}`.
    - If no format matches, raise `ValueError("định dạng ALQAC lạ: <keys>")`.

CLI:
- `eval-fetch [--source zalo|pbgdpl|alqac|all] [--force]`
- `eval-probe --source alqac`: for each file, print: the top-level type, length, the keys of the first element, the 15 most common `law_id` values with counts, and the number of questions pointing to in-scope documents.

**B4.2 `ingest/eval_map.py` (the hard part)**
```python
import difflib, re
from dataclasses import dataclass
from ingest.textnorm import compact, nfc, slugify

def so_hieu_key(s: str) -> str:
    """'52/2014/qh13', '126/2014/nđ-cp', '126/2014/NĐ-CP' -> the same key."""
    return re.sub(r"\s+", "", nfc(s).lower().replace("đ", "d"))

# Law name -> số hiệu, ONLY used when the source gives a name instead of a số hiệu (add after eval-probe; always flag for checking)
LAW_ALIASES: dict[str, str] = {slugify("Luật Hôn nhân và gia đình 2014"): "52/2014/QH13"}

DOC_PATTERNS: dict[str, re.Pattern[str]] = {
    "52/2014/QH13": re.compile(r"52/2014/QH13|Luật\s+Hôn\s+nhân\s+và\s+gia\s+đình\s+(?:năm\s+)?2014", re.I),
    "126/2014/NĐ-CP": re.compile(r"126/2014/NĐ-CP", re.I),
    "01/2016/TTLT-TANDTC-VKSNDTC-BTP": re.compile(r"01/2016/TTLT-TANDTC-VKSNDTC-BTP", re.I),
}
HNGD_NO_YEAR_RE = re.compile(r"Luật\s+Hôn\s+nhân\s+và\s+gia\s+đình(?!\s+(?:năm\s+)?(?:2014|2000)|\s+số)", re.I)
OLD_LAW_RE = re.compile(r"22/2000/QH10|Luật\s+Hôn\s+nhân\s+và\s+gia\s+đình\s+(?:năm\s+)?2000", re.I)
OTHER_DOC_RE = re.compile(r"Bộ luật|Luật|Nghị định|Thông tư|Nghị quyết|Quyết định|Pháp lệnh")  # CASE-SENSITIVE ("pháp luật" does not match)
ART_RE = re.compile(r"(?:khoản\s+(\d+[a-zđ]?)\s+)?(?:các\s+)?Điều\s+(\d+[a-zđ]?(?:\s*(?:,|và)\s*\d+[a-zđ]?)*)", re.I)
CLAUSE_SPLIT_RE = re.compile(r"(?<=[.;:!?])\s+|\n+")

@dataclass(frozen=True)
class Citation:
    so_hieu: str
    dieu: str
    khoan: str | None
    vi_tri: str        # "truoc" (the Điều comes before the document name) | "sau" (comes after, less certain) | "khong_nam" (the law has no year)

def extract_citations(answer: str, allow_no_year: bool = False) -> list[Citation]:
    """SUGGESTS legal bases from the state agency's answer. Not a conclusion: the project owner checks."""
    out: list[Citation] = []
    for clause in CLAUSE_SPLIT_RE.split(nfc(answer)):
        docs: list[tuple[int, int, str, str]] = []           # (start, end, so_hieu, vi_tri_flag)
        for so, rx in DOC_PATTERNS.items():
            docs += [(m.start(), m.end(), so, "") for m in rx.finditer(clause)]
        if allow_no_year:
            docs += [(m.start(), m.end(), "52/2014/QH13", "khong_nam") for m in HNGD_NO_YEAR_RE.finditer(clause)
                     if not any(s <= m.start() < e for s, e, _, _ in docs)]
        events: list[tuple[int, str, object]] = [(s, "doc", (so, fl)) for s, e, so, fl in docs]
        for m in OTHER_DOC_RE.finditer(clause):              # other document: cuts the pending Điều chain
            if not any(m.start() < e and s < m.end() for s, e, _, _ in docs):
                events.append((m.start(), "other", None))
        for m in ART_RE.finditer(clause):
            events.append((m.start(), "art", (re.findall(r"\d+[a-zđ]?", m.group(2)), m.group(1))))
        events.sort(key=lambda x: x[0])
        pending: list[tuple[list[str], str | None]] = []
        for _, kind, val in events:
            if kind == "art":
                pending.append(val)  # type: ignore[arg-type]
            elif kind == "other":
                pending = []
            else:
                so, fl = val  # type: ignore[misc]
                for nums, kh in pending:
                    out += [Citation(so, n.lower(), kh if i == 0 else None, fl or "truoc") for i, n in enumerate(nums)]
                pending = []
        uniq_docs = {so for _, _, so, _ in docs}
        if pending and len(uniq_docs) == 1:                   # "Luật ... 2014 quy định tại Điều 81"
            so = next(iter(uniq_docs))
            out += [Citation(so, n.lower(), kh if i == 0 else None, "sau") for nums, kh in pending for i, n in enumerate(nums)]
    seen, res = set(), []
    for c in out:
        if (c.so_hieu, c.dieu) not in seen:
            seen.add((c.so_hieu, c.dieu))
            res.append(c)
    return res

def text_similarity(a: str, b: str, cap: int = 3000) -> float:
    a, b = compact(a).lower()[:cap], compact(b).lower()[:cap]
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()

SIM_KHOP, SIM_LECH = 0.90, 0.60   # >= 0.90 match; 0.60–0.90 "lech_noi_dung" (check); < 0.60 "khac_phien_ban" (drop). The executor does NOT change these
```
- `ArticleIndex`: `dict[(so_hieu, dieu_so)] -> ArticleRef(dieu_khoan_id, tinh_trang, noi_dung, trich_dan)`, plus `key_to_so_hieu: dict[so_hieu_key, so_hieu]`. The function `load_article_index(conn, linh_vuc)` runs:
```sql
SELECT v.so_hieu, d.dieu_so, d.id::text, d.tinh_trang, d.noi_dung, d.trich_dan
FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id
WHERE v.trong_pham_vi AND d.lan_xuat_hien = 1 AND %s = ANY(v.linh_vuc)
```
- `map_question(rq, idx, pbgdpl_no_year: bool) -> Candidate` is a pure function.
  - **Source labels:**
    - Zalo and ALQAC take `rq.labels`. If an ALQAC `law_id` is a name, look it up in `LAW_ALIASES` and set the flag `ten_luat_khong_so_hieu`.
    - PBGDPL takes `extract_citations(answer, allow_no_year=pbgdpl_no_year)`. If `OLD_LAW_RE` matches without a 2014 pattern, set the flag `luat_cu_2000`. If `date_sent < "2015-01-01"`, set the flag `truoc_hieu_luc_2014`. If any `vi_tri == "sau"`, set the flag `gan_sau`. If any `"khong_nam"`, set the flag `khong_ro_nam_luat`.
  - **Mapping each label:**
    - If the `so_hieu` is not in scope, drop that label.
    - If `(so_hieu, dieu)` is not found in `ArticleIndex`, drop it, with reason `khong_thay_dieu`.
    - If `tinh_trang == het_hieu_luc`, drop it, with reason `het_hieu_luc`.
    - `chua_xac_dinh`: keep, set a flag.
    - `da_sua_doi`: keep, set a flag.
    - If Zalo/ALQAC has the source's Điều text, compute `sim = text_similarity(source text, noi_dung without the title line)`, then classify by the `SIM_*` thresholds.
  - If some labels are dropped but other labels remain, set the flag `mot_phan_ngoai_pham_vi`.
  - **Status:**
    - `loai` if: no basis remains, **or** one of the flags `luat_cu_2000`, `truoc_hieu_luc_2014`, `khac_phien_ban` (Zalo/ALQAC with a single label) is present, or `mojibake`.
    - `can_kiem` if there is any other flag, or the question is longer than 350 words (flag `cau_hoi_dai`).
    - Otherwise `tu_dong_nhan`.
  - **Question type:** Zalo and ALQAC are `tra_cuu`; PBGDPL is `tra_cuu` if at most 60 words, `tinh_huong` if longer.
  - **Difficulty:** ALQAC `de`; Zalo `trung_binh`; PBGDPL `kho` if it has more than 1 basis, otherwise `trung_binh`.
  - **cid:** `zalo:<qid>`, `pbgdpl:<item_id>`, `alqac:<folder>:<qid>`.

**B4.3 `ingest/eval_build.py`**
- `dedupe(cands)`: the key is `slugify(cau_hoi)[:300]`. On duplicates, merge `can_cu` (union), merge the list of source ids, and set the flag `gop_trung` (Zalo has 2 questions repeated between train and test, with different labels).
- `choose_sample(cands, frac=0.2, min_n=15, seed=20261127)`:
  - For each source, among the `tu_dong_nhan` items take `n = min(len, max(min_n, ceil(frac × len)))`.
  - Use `random.Random(seed).sample(sorted(by cid), n)`.
  - Chosen items get `mau_kiem = true` and `trang_thai = "can_kiem"`.
- **Review file** `data/eval/review/hngd-review.jsonl`, each line containing: `cid, nguon{dataset, revision, ids, split, license, url}, trang_thai, co[], mau_kiem, loai, do_kho, cau_hoi, can_cu[{so_hieu, dieu, khoan, tinh_trang, do_khop}], ly_do_bo[], quyet_dinh: null, ghi_chu: ""`.
- `data/eval/review/hngd-review.md` (for reading), each item containing:
  - Heading `### [<trang_thai>] <cid> (<sample/flags>)`.
  - The question, source labels, mapped bases (citation, status, match score).
  - 600 characters of the Điều per the source (Zalo/ALQAC), or ±300 characters around the first citation in the answer (PBGDPL).
  - 600 characters of the Điều in the DB, and the source URL.
- The top of the `.md` file has summary tables:
  - By source: raw → with an in-scope label → `tu_dong_nhan` / `can_kiem` / `loai`, and the reasons for dropping.
  - **Coverage by document:** number of questions per `so_hieu`, marking documents with 0 questions.
- `merge_review(old, new)`: by `cid`. For an old item whose `quyet_dinh` is not null, keep the project owner's `quyet_dinh`, `ghi_chu` and (if `"sua"`) `can_cu`. Only each basis's `tinh_trang` and the legal-effect flags are refreshed from the DB. New items are added. Items no longer in the new build are moved to the end with `trang_thai = "khong_con"`.
- `build_eval(review, tu_soan, idx, commit_sources, draft) -> (committed, local, problems)`:
  - Drop items that are `loai`, `khong_con`, and items with `quyet_dinh == "loai"`.
  - A `can_kiem` item with `quyet_dinh is None`: if not `draft`, put it in `problems` (**blocking gate**).
  - Take the `tu_dong_nhan` items and the items with decision `dung` or `sua`.
  - Every `can_cu` must be resolvable in `ArticleIndex`. Hand-written questions are checked the same way.
  - `tap = "dev"` if `int(sha1(id).hexdigest(), 16) % 10 < 3`, otherwise `"test"`.
  - id: `hngd-zalo-<qid[:10]>`, `hngd-pbgdpl-<item_id>`, `hngd-alqac-<slugify(folder + qid)>`, hand-written questions keep their original id.
- Output format (per evaluation.md, with extra fields):
```json
{"id":"hngd-pbgdpl-14032","linh_vuc":"hon_nhan_gia_dinh","loai":"tinh_huong","cau_hoi":"…","dap_an":"",
 "can_cu":[{"so_hieu":"52/2014/QH13","dieu":"84"}],"do_kho":"trung_binh","ghi_chu":"",
 "nguon":{"dataset":"tmquan/pbgdpl-vn-legal-qna","revision":"f17d13e3…","ids":["14032"],"license":"…","url":"…"},
 "kiem_tra":{"cach":"mau_ngau_nhien|co_canh_bao|tu_dong|tu_soan","quyet_dinh":"dung|sua|null"},"tap":"test"}
```

CLI:
- `eval-candidates --scope hngd [--seed 20261127] [--sample-frac 0.2] [--sample-min 15] [--pbgdpl-khong-ro-nam bo|kiem]`. Default `bo`. Prints a summary table, writes or merges into the review file, prints the path.
- `eval-build --scope hngd [--draft]`:
  - Without `--draft`: write `eval/hon_nhan_gia_dinh.jsonl` (containing the sources in `EVAL_COMMIT_SOURCES` and the hand-written questions) and `data/eval/hon_nhan_gia_dinh.local.jsonl` (the remaining sources). If unchecked items remain, exit 1 and print the list of cids.
  - With `--draft`: only write `data/eval/hngd-draft.jsonl`, including unchecked items, and print the warning "BẢN NHÁP, chưa qua kiểm".

**B4.4 Tests**

`test_eval_map.py`. The input strings are **synthetic**, checking syntax only, making no claim about legal content:
- `so_hieu_key("126/2014/nđ-cp") == so_hieu_key("126/2014/NĐ-CP")`.
- `"Theo quy định tại khoản 1 Điều 56 Luật Hôn nhân và gia đình năm 2014 thì"` gives `[("52/2014/QH13", "56", "1", "truoc")]`.
- `"Căn cứ Điều 33, 43 và 59 Luật Hôn nhân và gia đình 2014,"` gives the Điều `33, 43, 59`.
- `"Điều 3 Bộ luật Dân sự 2015 và Điều 5 Luật Hôn nhân và gia đình năm 2014"` gives only `("52/2014/QH13", "5")`.
- `"Luật Hôn nhân và gia đình năm 2014 quy định tại Điều 81 như sau"` gives `("52/2014/QH13", "81", vi_tri="sau")`.
- `"Điều 5 Nghị định số 126/2014/NĐ-CP"` gives `("126/2014/NĐ-CP", "5")`.
- `"Điều 9 Luật Hôn nhân và gia đình năm 2000"` gives `[]`, and `OLD_LAW_RE` matches.
- `"…theo quy định của pháp luật"` does not cut the pending Điều chain.
- `text_similarity("a b c", "abc") == 1.0`. Two completely different strings give < 0.6.
- `map_question` with a fake `ArticleIndex` having 3 Điều (`con_hieu_luc`, `het_hieu_luc`, `chua_xac_dinh`):
  - A label pointing to the `het_hieu_luc` Điều and being the only label gives `trang_thai == "loai"`.
  - A label pointing to the `chua_xac_dinh` Điều gives `can_kiem`, with the flag containing `chua_xac_dinh`.
  - An out-of-scope label together with 1 in-scope label gives the flag `mot_phan_ngoai_pham_vi`.

`test_eval_build.py`:
- `choose_sample` gives the same result when run twice with the same seed. With 10 items and `min_n = 15`, all 10 items become samples.
- `merge_review` keeps `quyet_dinh = "sua"` and the corrected `can_cu`.
- `build_eval` with 1 `can_kiem` item that has no decision: if not `draft`, `problems` has 1 element; if `draft`, it does not.
- `tap` is deterministic.
- A hand-written question whose `can_cu` cannot be resolved goes into `problems`.

**Done when:**
```powershell
docker compose run --rm --no-deps --entrypoint pytest ingest -q
docker compose run --rm --no-deps ingest eval-fetch --source zalo      # 4 files + manifest; corpus about 115MB
docker compose run --rm --no-deps ingest eval-fetch --source pbgdpl    # qa.jsonl about 24.7MB
docker compose run --rm ingest eval-candidates --scope hngd            # summary table; files hngd-review.jsonl/.md
docker compose run --rm ingest eval-build --scope hngd --draft         # data/eval/hngd-draft.jsonl
```
Reference numbers (from the survey §0, only for catching errors, not targets):
- Zalo: about 9 labels of 52/2014 and about 7 questions after merging.
- PBGDPL: about 100–130 questions with an in-scope basis before exclusions.

If off by more than 50%, stop and report with the table.

**CHECKPOINT 2 (ALQAC, the project owner goes first):** read the terms, agree on the dataset page, create a read token, put `HF_TOKEN` into `.env`. Then the executor runs:
```powershell
docker compose run --rm --no-deps ingest eval-fetch --source alqac
docker compose run --rm --no-deps ingest eval-probe --source alqac
```
The executor **pastes the probe output verbatim and stops**. The architect confirms or fixes the field keys and `LAW_ALIASES`, and only then re-runs `eval-candidates`.

**CHECKPOINT 3 (the project owner reviews):**
- Read `data/eval/review/hngd-review.md`, fill in `quyet_dinh` (`dung` / `sua` / `loai`) and `ghi_chu` in `hngd-review.jsonl` for every `can_kiem` item.
- Write the hand-written questions (§5).
- Then the executor runs `eval-build --scope hngd`, without `--draft`, and it must exit 0.

---

## BATCH 5. Retrieval evaluation script (P2.5, in the api)

**B5.1 `app/evaluation/metrics.py` (complete)**
```python
import math
from typing import Sequence

def first_hit_rank(ranked_dieu_ids: Sequence[str], gold: set[str]) -> int | None:
    for i, d in enumerate(ranked_dieu_ids, start=1):
        if d in gold:
            return i
    return None

def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))

def summarize(ranks: list[int | None], mrr_cutoff: int = 10) -> dict:
    n = len(ranks)
    hit5 = sum(1 for r in ranks if r is not None and r <= 5)
    hit10 = sum(1 for r in ranks if r is not None and r <= 10)
    mrr = sum(1 / r for r in ranks if r is not None and r <= mrr_cutoff) / n if n else 0.0
    lo, hi = wilson_interval(hit5, n)
    return {"n": n, "recall@5": hit5 / n if n else 0.0, "recall@10": hit10 / n if n else 0.0,
            "mrr@10": mrr, "recall@5_ci95": [round(lo, 3), round(hi, 3)]}
```

**B5.2 `app/evaluation/dataset.py`**
- `EvalItem(id, cau_hoi, loai, do_kho, tap, nguon: str, can_cu: tuple[tuple[str, str], ...])`.
- `load_items(paths)`: read `utf-8-sig`. Take only items with `loai ∈ {tra_cuu, tinh_huong}` that have `can_cu`. A duplicate id raises `ValueError`.
- `resolve_gold(conn, items) -> dict[id, dict[dieu_khoan_id, tinh_trang]]` using the SQL:
```sql
SELECT d.id::text, d.tinh_trang FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id
WHERE v.trong_pham_vi AND v.so_hieu = %s AND d.dieu_so = %s
```
- If one cannot be resolved, raise, with the list of `(id, so_hieu, dieu)`.

**B5.3 `app/evaluation/rerank_cache.py`:** `CachedReranker(inner: Reranker, path: Path)`.
- The key is `sha256(query + "\x00" + doc)`.
- File `data/eval/cache/rerank-<rev12>-<max_length>.jsonl`, each line `{"k": ..., "s": ...}`, appended to after each call.
- Only call `inner` for pairs not yet in the cache. This makes later runs almost instant and lets a re-run resume after an interruption.

**B5.4 `app/evaluation/runner.py`:** `run_eval(settings, files, configs, tap, status_mode, collection, text_mode, rerank_candidates, limit=None) -> dict`
1. Read the evaluation set, filter by `tap` (`dev` / `test` / `all`), cut by `limit` if given.
2. Fetch 1 point of the collection, check `payload.embed_text_mode == text_mode`. If different, report an error.
3. Compute `resolve_gold`.
4. Choose the filter:
   - `status_mode = "mac_dinh"`: `Filters(linh_vuc=("hon_nhan_gia_dinh",))`, default status. Correct bases count only the Điều with `tinh_trang ∈ TINH_TRANG_MAC_DINH`. A question with no valid basis left is **excluded from the denominator** and recorded in the list "excluded due to legal effect".
   - `status_mode = "tat_ca"`: `tinh_trang = ()`, no status filter.
5. Embed all questions once (`max_length = query_max_length`).
6. Run each configuration:
   - `dense`, `sparse`, `hybrid` use `QdrantRetriever.search_vector(hv, filters, 10)`.
   - `hybrid_rerank` uses `RerankingRetriever(..., CachedReranker(...), candidates)` and `search_vector(q, hv, filters, 10)`.
   - Time each question, not counting the question-embedding step.
7. Compute the rank with `first_hit_rank([c.dieu_khoan_id for c in hits], gold)`.
8. The result contains:
   - `summarize` for each configuration.
   - p50/p95 time (ms).
   - Detail tables by `nguon`, `so_hieu` of the correct basis (one question may count for several documents), `loai`, `do_kho`, `tap`.
   - Full recall@10 = average of `|gold ∩ Điều in top10| / |gold|`.
   - List of missed questions for the main configuration (`hybrid_rerank`, or the last configuration if absent): id, first 100 characters of the question, correct bases, top-5 citations with scores.

**B5.5 `app/evaluation/report.py`:**
- Write `data/eval/runs/<YYYYmmdd-HHMMSS>-<collection>-<tap>.json` and `.md`.
- The top of the `.md`: time, `--commit`, collection, text_mode, embed tag, rerank tag, max_length, number of candidates, status_mode, tap, N, number of excluded questions with reasons. Mark "BẢN NHÁP" ("DRAFT") if the file is a draft.
- Then the table of configurations (R@5, CI95, R@10, MRR@10, p50/p95), the detail tables, and the list of missed questions.
- At the end of the file is a ready line to paste into evaluation.md §5.

CLI:
```
eval-retrieval [--file PATH]... [--draft] [--configs dense,sparse,hybrid,hybrid_rerank] [--tap test|dev|all]
               [--status-mode mac_dinh|tat_ca] [--collection C] [--text-mode M] [--rerank-candidates N]
               [--limit N] [--commit HASH] [--min-recall5 0.85]
```
- The default `--file` is `/eval/hon_nhan_gia_dinh.jsonl`, plus `/data/eval/hon_nhan_gia_dinh.local.jsonl` if that file exists. With `--draft`, use `/data/eval/hngd-draft.jsonl`.
- `--commit` defaults to `chua_commit` (the repo has no commit yet).
- `--min-recall5`: if the main configuration's R@5 is below the threshold, exit 1.

**B5.6 Tests**
- `test_metrics.py`:
  - `summarize([1, 3, None, 6])` gives `recall@5 = 0.5`, `recall@10 = 0.75`, `mrr@10 = 0.375`.
  - `wilson_interval(17, 20)` ≈ `(0.640, 0.948)` with `abs = 1e-3`.
- `test_dataset.py`:
  - A file with a BOM and CRLF lines can still be read.
  - A duplicate id raises.
  - `ngoai_pham_vi` questions are skipped.
- `CachedReranker`: a fake inner counts the number of calls; the second time does not call inner.

**Done when:**
```powershell
docker compose exec api pytest -q
docker compose exec api python -m app.cli eval-retrieval --draft --configs dense,sparse,hybrid --tap all
docker compose exec api python -m app.cli eval-retrieval --draft --configs hybrid_rerank --tap all --limit 10   # measure timing
```
Then run the full `hybrid_rerank` in background mode. Attach the `.md` file.

---

## BATCH 6. "Done when" check and the parameter-tuning loop (needs CHECKPOINT 3 done; ideally P1.2 is also verified)

1. After the project owner verifies P1.2 and runs `ingest load`, re-run `docker compose exec api python -m app.cli index`. This time it only updates payloads.
2. Tune parameters **only on `--tap dev`**. The executor runs **exactly** the following matrix, adding nothing:
   - `INDEX_TEXT_MODE`: `ngu_canh` versus `noi_dung`. The `noi_dung` mode uses a separate collection: `index --collection legal_chunks_noidung --text-mode noi_dung`, then `eval-retrieval --collection legal_chunks_noidung --text-mode noi_dung --tap dev`.
   - `--rerank-candidates` 10, 20, 30.
   - Add `--status-mode tat_ca`, for reference only.
3. Report the comparison table then **stop**. The project owner settles the configuration (Q21, Q14) and updates `.env`.
4. Run the official gate:
```powershell
docker compose exec api python -m app.cli eval-retrieval --configs dense,sparse,hybrid,hybrid_rerank --tap test --min-recall5 0.85
```
Exit 0 means it passes. If it fails, stop and send the list of missed questions. Do not edit labels or thresholds on your own. The architect will analyze the options: rewriting the question in P3, re-chunking (D-05), comparing with `bkai-foundation-models/vietnamese-bi-encoder` (D-04).

**Completion criteria for P2 (summary):**
- Embedder `healthy` and parity passes.
- Running `index` a second time gives `embed: 0`. `index-check` exits 0. The number of points equals the number of in-scope chunks.
- `smoke-titles` hybrid reaches at least 16/20.
- `eval-build` (non-draft) exits 0, with at least 50 `tra_cuu` + `tinh_huong` questions.
- `eval-retrieval --tap test --min-recall5 0.85` exits 0.
- All three pytest suites have 0 failed.

---

## 5. What the project owner does personally (the executor does not)

1. **CHECKPOINT 1:** settle the number of candidates to rerank and `RERANK_MAX_LENGTH` from the bench results.
2. **ALQAC:** read and agree to the terms on HF, create a read token, put `HF_TOKEN` into `.env`. Decide whether ALQAC is committed or kept local only.
3. **PBGDPL license** (`other`, link pbgdpl.gov.vn): decide whether to commit the questions to git. By default they stay local in `data/`.
4. **Review `hngd-review.jsonl`:** every `can_kiem` item, i.e. the flagged items and the random sample. When reviewing, open the Điều on vbpl.vn and compare the label against the question content.
5. **Write about 10–15 `tra_cuu` questions by hand** for documents that have no questions yet: NĐ 207/2025, TT 38/2025, NĐ 120/2025, TT 34/2017, TTLT 01/2016. Read the original text first, write into `eval/hon_nhan_gia_dinh.tu_soan.jsonl`:
```json
{"id":"hngd-ts-001","linh_vuc":"hon_nhan_gia_dinh","loai":"tra_cuu","cau_hoi":"<câu hỏi đời thường, không nêu số Điều>","dap_an":"<viết sau khi đọc văn bản gốc>","can_cu":[{"so_hieu":"207/2025/NĐ-CP","dieu":"<số Điều>"}],"do_kho":"de","ghi_chu":"Đã đọc nguyên văn trên vbpl.vn ngày …"}
```
   `so_hieu` must be identical to the `van_ban.so_hieu` column (see with `ingest stats`).
6. **Finish the P1.2 verification** (NĐ 126/2014, NĐ 120/2025) before running the official gate. If not, questions whose basis is in these two documents are excluded from the denominator.
7. **Update the documentation after approval:**
   - `decisions.md`: D-13 (Q11, embedder), D-14 (Q12, Q13, Q15, Q16, Q17), D-15 (Q18–Q20, evaluation-set policy; state clearly that it replaces the view in data-sources §1.2).
   - `architecture.md`: §2 embedder now exists; §3 payload adds `vbpl_id`, `trong_pham_vi`, `tinh_trang_van_ban`, `dieu_khoan_id`, `vi_tri`, `embed_*`; §4.1 step 5 moves to the api; §5 adds `max_length`.
   - `evaluation.md`: add the fields `nguon`, `kiem_tra`, `tap`; state clearly that Recall is computed at the Điều level; the run command is `app.cli eval-retrieval`, no longer `eval/run_retrieval.py`.
   - `data-sources.md` §1.2: add PBGDPL; note that parquet and VMTEB-ALQAC are mojibake; record the number of questions actually obtained.
   - `environment.md`: port 8001 is used; the `hf_models` volume is about 4.6GB; embedder RAM; how to send Vietnamese JSON with `Invoke-RestMethod`.
   - `roadmap.md`.

## 6. Points for the project owner to decide (clearly marked, the executor does not choose)

| # | Question | Default proposal |
|---|---|---|
| **Q11** | Embedder library | Hand-written transformers + torch. Reranker fallback: fastembed int8 ONNX |
| **Q12** | Index, search, eval live in the api; the evaluation-set builder lives in ingest | Agree |
| **Q13** | Legal-effect filter: exclude or keep `chua_xac_dinh` (with a flag); keep or exclude `da_sua_doi` | Exclude `chua_xac_dinh`; keep `da_sua_doi` with a flag |
| **Q14** | Embed text `ngu_canh` or `noi_dung` | `ngu_canh`, settled after measuring in Batch 6 |
| **Q17** | Pin client 1.15.1 or upgrade the Qdrant server | Pin the client |
| **Q18** | Use Zalo, ALQAC, PBGDPL as label sources; review level: 20% (minimum 15 per source) plus every flagged item | Agree |
| **Q18b** | Which sources are committed to git | `zalo,tu_soan`. PBGDPL and ALQAC stay local until the license is read |
| **Q18c** | PBGDPL says "Luật HN&GĐ" with no year: drop or review | Drop (`--pbgdpl-khong-ro-nam bo`) |
| **Q19** | Recall computed at the Điều level | Agree |
| **Q20** | Split dev/test 30/70; the gate is computed on `test` | Agree |
| **Q21** | Number of candidates to rerank (30/20/10), `RERANK_MAX_LENGTH`. Related to the ≤ 15 second target in P3 | Settle after CHECKPOINT 1 |
| **Q22** | Which subset the 85% gate is computed on: all `tra_cuu` + `tinh_huong` with `status_mode = mac_dinh` and the `hybrid_rerank` configuration? Must `tra_cuu` pass separately? | All; report separately by `loai` |
| **Q23** | Cap the number of PBGDPL questions so they do not dominate (evaluation.md wants 30 `tra_cuu` / 10 `tinh_huong`)? | No cap; report by `loai` |

## 7. Risks

1. **CPU speed, the biggest risk.** My estimate: XLM-R large is about 1.1 GFLOP per token; the 4-core i5-11320H has AVX-512, real-world about 100–250 GFLOPS (**not measured**).
   - Embedding a document takes about 0.5–2 seconds per chunk. Indexing 80 thousand tokens takes about 3–13 minutes.
   - Embedding a question takes about 0.1–0.3 seconds.
   - Rerank takes about 0.5–2 seconds per pair: top-30 costs **15–60 seconds per question**, top-10 costs 5–20 seconds. So it very likely misses the ≤ 15 second target in P3 if reranking 30 candidates.
   - The first eval with rerank on about 100 questions may take about 1 hour; there is a cache.
   - Mitigation: settle the number of candidates after the bench, `max_length` 512, fall back to int8 ONNX via fastembed (quality must be re-measured). `torch.ao.quantization.quantize_dynamic` may have been retired in torch 2.14, so **do not use it without checking**.
2. **RAM:** each fp32 model is about 2.4GB. The embedder is stable at about 5–6GB; while loading the `.bin` it may reach about 7–8GB. `mem_limit: 10g` is set, WSL has 20GB. Do not load the model a second time in `exec`. Batch 8 with the longest chunk (about 1100–1400 tokens) needs about 1GB temporarily for attention.
3. **4.6GB download:** slow if the network is slow. Re-running continues the download; file-size checks are in place. The first model load takes about 30–90 seconds (the healthcheck waits 300 seconds).
4. **Very new versions** (transformers 5.24, hub 2.5, torch 2.14) have not been run on this machine yet. The parity test will catch errors; there is a fallback set 4.57.6.
5. **The hand-written sparse may deviate from FlagEmbedding.** Parity with the README values (measured in fp16) uses a 0.01 tolerance. Comparing directly with FlagEmbedding (a temporary container) is optional, not required.
6. **Security:** `pytorch_model.bin` is a pickle. Load with `weights_only=True` (torch ≥ 2.6) and pin the BAAI commit. The `auto_conversion` thread calling the Hub is blocked by `DISABLE_SAFETENSORS_CONVERSION=1`, offline mode and a local path.
7. **Index drifting from the DB:** after each `ingest load` you must run `api index`. `index-check` will detect it. The payload filters by `tinh_trang`, so a payload mismatch means returning the wrong legal effect.
8. **Vietnamese quality:** bge-m3 uses SentencePiece, no word segmentation needed. **Do not** use the `-wseg` dataset versions (word-segmented for PhoBERT). The số hiệu "52/2014/QH13" is split into several pieces; sparse can still match but this needs measuring.
9. **Evaluation set:**
   - Zalo (2021) and ALQAC labels may follow older documents; content has been compared. PBGDPL answers (2015–2021) may cite parts of NĐ 126 that have been repealed; they will be excluded once verification is done. The 01/07/2025 reform amended Khoản 3 of Điều 123 (proposal A).
   - ALQAC questions copy the law's wording almost verbatim, so the metric is pushed up. PBGDPL is long and hard. Reporting by source is needed.
   - Small N: with 60 questions, the CI95 of 85% is about ±9%. The report already has the Wilson interval.
   - Leakage: Zalo is in MTEB. The bkai bi-encoder model (the option in D-04) **was trained on Zalo Legal**, so when comparing that model the Zalo part must be dropped. Tuning parameters on the very set you report is also leakage; dev/test have been split.
   - The PBGDPL citation regex is only a suggestion; the `gan_sau` flag and the review sample are in place.
10. **License and privacy:** PBGDPL uses the "other" license, ALQAC has gated terms, so by default they are not committed. `sender_name` is not kept. Questions may contain private details; in P3 consider this before sending to Gemini free (D-03).
11. **Windows and Docker:**
    - Use PowerShell, not Git Bash (it rewrites the `/app` path).
    - Call HTTP with `curl.exe`. A Vietnamese JSON body must be encoded as UTF-8 bytes (see B3.5). Do not pipe Vietnamese into native commands because PowerShell 5.1's `$OutputEncoding` corrupts diacritics; use arguments or `--query-file`.
    - JSONL files the project owner edits on Windows may have a BOM or CRLF; read with `utf-8-sig`.
    - A new volume is owned by root unless you `chown` before `USER`.
    - `docker compose exec` needs the api to be running. After editing `requirements.txt` you must `up -d --build api`.
    - Commands that run over 10 minutes must run in the background.
12. **Mojibake:** GreenNode's parquet and the VMTEB-ALQAC copy have encoding errors. Use only `.jsonl` and the original ALQAC; `MOJIBAKE_RE` is there to block it.

**Dependency order:**
- 1 → CP1 → 2 → 3 → 5.
- 4 (download Zalo and PBGDPL, build candidates) in parallel with 1–3 because it only needs Postgres.
- CP2 (ALQAC) and CP3 (project owner review) must be done before a non-draft `eval-build`.
- Batch 6 needs 5, CP3 and should have P1.2.

### Important files during execution
- D:\projects\vn-legal-agent\services\embedder\app\models.py
- D:\projects\vn-legal-agent\services\api\app\retrieval\qdrant_store.py
- D:\projects\vn-legal-agent\services\api\app\retrieval\indexer.py
- D:\projects\vn-legal-agent\services\api\app\retrieval\retriever.py
- D:\projects\vn-legal-agent\services\api\app\evaluation\runner.py
- D:\projects\vn-legal-agent\services\ingest\ingest\eval_map.py
- D:\projects\vn-legal-agent\services\ingest\ingest\eval_build.py
- D:\projects\vn-legal-agent\docker-compose.yml, D:\projects\vn-legal-agent\.env.example
- Read for reference: D:\projects\vn-legal-agent\services\ingest\ingest\load.py, D:\projects\vn-legal-agent\services\ingest\ingest\chunking.py, D:\projects\vn-legal-agent\services\api\app\config.py, D:\projects\vn-legal-agent\docs\plans\p1-ingest-plan.md

The survey files (downloaded datasets and counting scripts) are in `C:\Users\ngtuo\AppData\Local\Temp\claude\eb94db63a6ab3617\cfa7b053-4041-498a-82ab-6d2eb00bc6d8\scratchpad`, including `ds_zalo`, `ds_pb`, `zalo_probe.py`, `pb_probe.py` and `pb_probe2.py`. This folder may be deleted when the machine restarts; the plan does not depend on it.
