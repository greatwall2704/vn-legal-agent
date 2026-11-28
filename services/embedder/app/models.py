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

_LOCK = threading.Lock()   # CPU-bound: only one inference call at a time (avoids torch thread contention)

def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)

@dataclass
class EmbedOutput:
    dense: list[float] | None
    sparse: dict[int, float] | None
    n_tokens: int          # real token count (including special tokens), before truncation
    truncated: bool

def lexical_weights(input_ids: list[int], weights: list[float], skip_ids: set[int]) -> dict[int, float]:
    """Merge weights per token id (taking the max), drop special/padding tokens and weights <= 0."""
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
