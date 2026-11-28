"""Download and read the human-labelled datasets for the HN&GĐ (marriage and family) evaluation set (P2.4, B4.1).

Only questions and Điều labels are taken. The source's answers (`dap_an`, written by the project owner in P3.5) are not taken.
The original datasets live in `data/eval_src/<nguon>/` and are not committed.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from ingest.config import Settings
from ingest.eval_map import MOJIBAKE_RE, LAW_ALIASES, so_hieu_key
from ingest.textnorm import nfc, slugify

SOURCES: dict[str, dict[str, Any]] = {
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
}   # do NOT download ALQAC_2024/unverified_train.json (labels not yet checked)

DOWNLOAD_TIMEOUT_S = 300


class MissingTokenError(RuntimeError):
    """Nguồn gated mà chưa có HF_TOKEN."""


class EvalFetchError(RuntimeError):
    """Dataset download error (includes guidance when access is refused)."""


@dataclass(frozen=True)
class SourceLabel:
    law_id: str            # document number or law name, exactly as the source writes it
    dieu: str
    khoan: str | None = None


@dataclass
class RawQuestion:
    """A raw question from the source, not yet mapped to dieu_khoan."""
    source: str
    qid: str
    cid: str               # zalo:<qid> | pbgdpl:<item_id> | alqac:<folder>:<qid>
    split: str | None
    text: str
    labels: list[SourceLabel] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- dataset download

def _source_dir(settings: Settings, name: str) -> Path:
    return settings.eval_src_dir / name


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download_source(settings: Settings, name: str, force: bool = False) -> dict:
    """Download the source's files to data/eval_src/<name>/, then write manifest.json (repo, revision, sha256).

    Write `.part` then rename. Files that already exist are not downloaded again (unless force). Never log the token.
    """
    spec = SOURCES[name]
    headers = {"User-Agent": settings.ingest_user_agent}
    if spec["gated"]:
        token = settings.hf_token.get_secret_value()
        if not token:
            raise MissingTokenError(name)
        headers["Authorization"] = f"Bearer {token}"

    root = _source_dir(settings, name)
    files: dict[str, dict] = {}
    with httpx.Client(headers=headers, timeout=DOWNLOAD_TIMEOUT_S, follow_redirects=True) as client:
        for rel in spec["files"]:
            dest = root / rel
            url = f"https://huggingface.co/datasets/{spec['repo']}/resolve/{spec['revision']}/{rel}"
            if dest.exists() and not force:
                files[rel] = {"url": url, "bytes": dest.stat().st_size, "sha256": _sha256(dest),
                              "x_repo_commit": None, "downloaded_at": None, "tai_lai": False}
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            part = dest.with_name(dest.name + ".part")
            try:
                with client.stream("GET", url) as resp:
                    if resp.status_code in (401, 403):
                        raise EvalFetchError(
                            f"{name}: access not granted ({resp.status_code}). Required: log in to HF, accept the dataset "
                            "terms, create a read token, and set HF_TOKEN in .env")
                    resp.raise_for_status()
                    commit = next((r.headers.get("x-repo-commit")
                                   for r in [*resp.history, resp] if r.headers.get("x-repo-commit")), None)
                    with part.open("wb") as fh:
                        for block in resp.iter_bytes(1 << 20):
                            fh.write(block)
            except httpx.HTTPError as exc:
                part.unlink(missing_ok=True)
                raise EvalFetchError(f"{name}/{rel}: {exc}") from exc
            part.replace(dest)
            files[rel] = {"url": url, "bytes": dest.stat().st_size, "sha256": _sha256(dest),
                          "x_repo_commit": commit, "downloaded_at": datetime.now(timezone.utc).isoformat(),
                          "tai_lai": True}

    manifest = {"nguon": name, "dataset": spec["repo"], "revision": spec["revision"],
                "license": spec["license"], "files": files}
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


# ---------------------------------------------------------------- read files

def iter_jsonl(path: Path) -> Iterator[dict]:
    """Read UTF-8 JSONL (BOM accepted), skipping blank lines. Stop immediately when mojibake is detected."""
    with path.open(encoding="utf-8-sig") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            if MOJIBAKE_RE.search(line):
                raise ValueError(f"{path.name} line {n}: mojibake detected (misread parquet or wrong encoding)")
            yield json.loads(line)


def _scope_has(law: str, scope_keys: frozenset[str]) -> bool:
    return so_hieu_key(law) in scope_keys


def load_zalo(directory: Path, scope_keys: frozenset[str]) -> list[RawQuestion]:
    """Zalo: questions from queries.jsonl, labels from qrels (corpus-id = law_id+Điều), Điều passages from the in-scope corpus."""
    queries: dict[str, str] = {}
    for r in iter_jsonl(directory / "queries.jsonl"):
        queries[str(r["_id"])] = r["text"]

    labels: dict[str, list[SourceLabel]] = defaultdict(list)
    splits: dict[str, set[str]] = defaultdict(set)
    for split in ("train", "test"):
        for r in iter_jsonl(directory / "qrels" / f"{split}.jsonl"):
            qid = str(r["query-id"])
            law, sep, dieu = str(r["corpus-id"]).rpartition("+")
            if not sep:
                raise ValueError(f"qrels {split}: unexpected corpus-id {r['corpus-id']!r}")
            labels[qid].append(SourceLabel(law_id=law, dieu=dieu))
            splits[qid].add(split)

    corpus_text: dict[str, str] = {}
    for r in iter_jsonl(directory / "corpus.jsonl"):
        cid = str(r.get("_id") or r.get("id") or "")
        law, sep, _ = cid.rpartition("+")
        if sep and _scope_has(law, scope_keys):
            corpus_text[cid] = nfc(r.get("title") or "") + "\n" + nfc(r.get("text") or "")

    out: list[RawQuestion] = []
    for qid, text in queries.items():
        labs = list(dict.fromkeys(labels.get(qid, [])))   # drop labels duplicated between train and test
        sp = splits.get(qid, set())
        split = "+".join(s for s in ("train", "test") if s in sp) or None
        art = {f"{lb.law_id}+{lb.dieu}": corpus_text[f"{lb.law_id}+{lb.dieu}"]
               for lb in labs if f"{lb.law_id}+{lb.dieu}" in corpus_text}
        out.append(RawQuestion(source="zalo", qid=qid, cid=f"zalo:{qid}", split=split, text=text,
                               labels=labs, extra={"article_text": art}))
    return out


def load_pbgdpl(directory: Path) -> list[RawQuestion]:
    """PBGDPL: only rows with fetch_status == ok. Labels are left empty; they are extracted from the answer in map_question."""
    out: list[RawQuestion] = []
    for r in iter_jsonl(directory / "data" / "qa.jsonl"):
        if r.get("fetch_status") != "ok":
            continue
        qid = str(r["item_id"])
        out.append(RawQuestion(
            source="pbgdpl", qid=qid, cid=f"pbgdpl:{qid}", split=None,
            text=r.get("question_text") or "", labels=[],
            extra={"answer_text": r.get("answer_text") or "", "date_sent": r.get("date_sent"),
                   "source_url": r.get("source_url"), "lv_name": r.get("lv_name")},   # sender_name is not kept
        ))
    return out


# ALQAC: the real format has not been seen yet (no HF_TOKEN). Read loosely; if nothing matches, report a clear error.
_ALQAC_QID_KEYS = ("question_id", "id", "qid")
_ALQAC_TEXT_KEYS = ("text", "question", "content", "question_content", "statement")
_ALQAC_LABEL_KEYS = ("relevant_articles", "relevant_laws", "articles")


def _list_items(data: Any, label: str) -> list[dict]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        return data["data"]
    keys = list(data.keys())[:10] if isinstance(data, dict) else type(data).__name__
    raise ValueError(f"unexpected ALQAC format ({label}): {keys}")


def _first_key(item: dict, keys: tuple[str, ...], label: str) -> Any:
    for k in keys:
        if k in item:
            return item[k]
    raise ValueError(f"unexpected ALQAC format ({label}): none of the keys {keys} present; found {list(item.keys())[:10]}")


def _alqac_law_texts(path: Path) -> dict[str, str]:
    """law.json -> {'<law_id>+<article_id>': text}."""
    texts: dict[str, str] = {}
    for entry in _list_items(json.loads(path.read_text(encoding="utf-8-sig")), path.name):
        law_id = str(entry.get("id", entry.get("law_id", "")))
        for art in entry.get("articles", []) or []:
            aid = str(art.get("id", art.get("article_id", "")))
            texts[f"{law_id}+{aid}"] = nfc(art.get("text") or "")
    return texts


def load_alqac(directory: Path, scope_keys: frozenset[str]) -> list[RawQuestion]:
    """ALQAC: scan every subfolder that has a law.json; every other file except law.json is a question file (including GOLD)."""
    out: list[RawQuestion] = []
    for law_path in sorted(directory.rglob("law.json")):
        sub = law_path.parent
        rel = sub.relative_to(directory).as_posix().replace("/", "_")
        art_text = _alqac_law_texts(law_path)
        for qpath in sorted(sub.glob("*.json")):
            if qpath.name == "law.json":
                continue
            items = _list_items(json.loads(qpath.read_text(encoding="utf-8-sig")), qpath.name)
            for it in items:
                qid = str(_first_key(it, _ALQAC_QID_KEYS, qpath.name))
                text = nfc(str(_first_key(it, _ALQAC_TEXT_KEYS, qpath.name)))
                label_key = next((k for k in _ALQAC_LABEL_KEYS if k in it), None)
                labs: list[SourceLabel] = []
                for el in (it[label_key] or []) if label_key else []:
                    if not isinstance(el, dict) or "law_id" not in el:
                        raise ValueError(f"unexpected ALQAC format ({qpath.name}): label {el!r} has no law_id")
                    dieu = el.get("article_id", el.get("id"))
                    if dieu is None:
                        raise ValueError(f"unexpected ALQAC format ({qpath.name}): label {el!r} has no article_id")
                    labs.append(SourceLabel(law_id=str(el["law_id"]), dieu=str(dieu)))
                labs = list(dict.fromkeys(labs))
                art = {f"{lb.law_id}+{lb.dieu}": art_text[f"{lb.law_id}+{lb.dieu}"]
                       for lb in labs if f"{lb.law_id}+{lb.dieu}" in art_text}
                out.append(RawQuestion(source="alqac", qid=qid, cid=f"alqac:{rel}:{qid}", split=qpath.stem,
                                       text=text, labels=labs, extra={"article_text": art}))
    return out


def load_source(name: str, settings: Settings, scope_keys: frozenset[str]) -> list[RawQuestion]:
    root = _source_dir(settings, name)
    if name == "zalo":
        return load_zalo(root, scope_keys)
    if name == "pbgdpl":
        return load_pbgdpl(root)
    if name == "alqac":
        return load_alqac(root, scope_keys)
    raise KeyError(name)


def probe_alqac(settings: Settings, scope_keys: frozenset[str]) -> list[str]:
    """Report the structure of each downloaded ALQAC file (type, length, keys of the first element, top law_id, number of labels in scope)."""
    root = _source_dir(settings, "alqac")
    lines: list[str] = []
    for rel in SOURCES["alqac"]["files"]:
        path = root / rel
        if not path.exists():
            lines.append(f"[MISSING] {rel}")
            continue
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        lines.append(f"== {rel}: top-level type {type(data).__name__}")
        if isinstance(data, dict):
            lines.append(f"   top-level keys: {list(data.keys())[:15]}")
        items = data if isinstance(data, list) else (data.get("data") if isinstance(data, dict) else None)
        if not isinstance(items, list):
            continue
        lines.append(f"   number of elements: {len(items)}")
        if items and isinstance(items[0], dict):
            lines.append(f"   keys of first element: {list(items[0].keys())}")
            if rel.endswith("law.json"):
                lines.append(f"   keys of first Điều: {list((items[0].get('articles') or [{}])[0].keys())}")
        counts: dict[str, int] = defaultdict(int)
        in_scope = 0
        for it in items:
            if not isinstance(it, dict):
                continue
            for k in _ALQAC_LABEL_KEYS:
                for el in it.get(k) or []:
                    if isinstance(el, dict):
                        law = str(el.get("law_id", ""))
                        counts[law] += 1
                        if so_hieu_key(law) in scope_keys or slugify(law) in LAW_ALIASES:
                            in_scope += 1
        if counts:
            top = sorted(counts.items(), key=lambda kv: -kv[1])[:15]
            lines.append("   top law_id: " + "; ".join(f"{k} ({v})" for k, v in top))
            lines.append(f"   labels pointing into scope (including law names that can be mapped): {in_scope}")
    return lines
