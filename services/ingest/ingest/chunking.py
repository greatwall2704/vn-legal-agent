"""Split a Điều (Article) into chunks by Khoản (Clause) for vector loading; compute citations and deterministic uuids."""
from __future__ import annotations
import hashlib
import math
import re
import uuid
from dataclasses import dataclass

from ingest.provisions import Article

TOKEN_RE = re.compile(r"\w+|[^\w\s]")
TOKEN_FACTOR = 1.3                 # estimate for bge-m3 (XLM-R); calibrate in P2 with the real tokenizer
INTRO_PREFIX_MAX_TOKENS = 128
ID_NAMESPACE = uuid.UUID("6f1c2a52-6c1e-5b8e-9d4a-7a0e1b2c3d4e")   # fixed, DO NOT change

def estimate_tokens(t: str) -> int: return math.ceil(len(TOKEN_RE.findall(t)) * TOKEN_FACTOR)
def make_citation(ten_ngan, dieu_so, khoan_so=None) -> str:
    base = f"Điều {dieu_so} {ten_ngan}"; return f"khoản {khoan_so} {base}" if khoan_so else base
def article_uuid(vbpl_id, dieu_so, lan) -> uuid.UUID: return uuid.uuid5(ID_NAMESPACE, f"dieu|{vbpl_id}|{dieu_so}|{lan}")
def chunk_uuid(article_id, vi_tri) -> uuid.UUID: return uuid.uuid5(ID_NAMESPACE, f"chunk|{article_id}|{vi_tri}")
def sha256_text(s) -> str: return hashlib.sha256(s.encode("utf-8")).hexdigest()

@dataclass(frozen=True)
class ChunkDraft:
    vi_tri: int; khoan_so: str | None; noi_dung: str; trich_dan: str; so_token: int

def chunk_article(a: Article, ten_ngan: str, max_tokens: int = 512) -> list[ChunkDraft]:
    full = a.text; n = estimate_tokens(full); cite = make_citation(ten_ngan, a.dieu_so)
    if n <= max_tokens or len(a.clauses) < 2:
        return [ChunkDraft(0, None, full, cite, n)]          # may exceed the threshold if there is no Khoản -> stats reports it
    drafts: list[ChunkDraft] = []
    prefix = [a.heading]
    if a.intro:
        if estimate_tokens("\n".join(a.intro)) <= INTRO_PREFIX_MAX_TOKENS:
            prefix += a.intro
        else:
            t = "\n".join([a.heading, *a.intro]); drafts.append(ChunkDraft(0, None, t, cite, estimate_tokens(t)))
    for idx, c in enumerate(a.clauses, start=1):
        t = "\n".join([*prefix, *c.lines])
        drafts.append(ChunkDraft(idx, c.so, t, make_citation(ten_ngan, a.dieu_so, c.so), estimate_tokens(t)))
    return drafts

def article_structure(a: Article) -> dict:
    return {"mo_dau": a.intro, "khoan": [{"so": c.so, "prov_id": c.prov_id, "noi_dung": c.text,
            "diem": [{"so": it.so, "noi_dung": it.text} for it in c.items]} for c in a.clauses]}
