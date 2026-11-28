"""Retrieval admin commands: python -m app.cli <command>. Run inside the api container (docker compose exec api ...)."""
from __future__ import annotations

import asyncio
import random
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

import typer
from qdrant_client import QdrantClient

from app.config import get_settings
from app.evaluation.report import write_report
from app.evaluation.runner import CONFIG_NAMES, STATUS_MODES, run_eval
from app.llm.chain import Attempt, ChainExhausted
from app.llm.factory import make_chains, make_counter, make_ledger
from app.llm.types import LLMError, Message
from app.retrieval import db
from app.retrieval.db import TITLES_SQL
from app.retrieval.embedder_client import EmbedderError, HttpEmbedder
from app.retrieval.factory import make_retriever
from app.retrieval.indexer import build_embed_text, check_index, run_index
from app.retrieval.types import TINH_TRANG_MAC_DINH, Filters
from app.ask.conversation import clean_title
from app.ask.prompts import TITLE_SYSTEM, title_messages
from app.web.store import PgHistoryStore, tail_lan_hoi, untitled_conversations

app = typer.Typer(no_args_is_help=True, add_completion=False)

TEXT_MODES = ("ngu_canh", "noi_dung")


def _resolve_mode(value: Optional[str]) -> str:
    mode = value or get_settings().index_text_mode
    if mode not in TEXT_MODES:
        raise typer.BadParameter(f"text-mode must be one of {TEXT_MODES}")
    return mode


def _embedder() -> HttpEmbedder:
    s = get_settings()
    return HttpEmbedder(s.embedder_url, s.embedder_timeout_s, s.embedder_request_size)


def _qdrant() -> QdrantClient:
    return QdrantClient(url=get_settings().qdrant_url, timeout=60)


@app.command()
def index(
    collection: Optional[str] = typer.Option(None, help="Defaults to QDRANT_COLLECTION"),
    text_mode: Optional[str] = typer.Option(None, "--text-mode", help="ngu_canh | noi_dung"),
    force: bool = typer.Option(False, "--force", help="Re-embed every chunk"),
    recreate: bool = typer.Option(False, "--recreate", help="Delete the collection and recreate it"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Only print the plan, do not embed or write"),
) -> None:
    """Sync Postgres chunks into Qdrant (idempotent)."""
    s = get_settings()
    coll = collection or s.qdrant_collection
    mode = _resolve_mode(text_mode)
    try:
        with db.connect(s) as conn:
            stats = run_index(conn, _qdrant(), _embedder(), coll, mode, doc_max_length=s.doc_max_length,
                              force=force, recreate=recreate, dry_run=dry_run, log=typer.echo)
    except EmbedderError as exc:
        typer.echo(f"ERROR embedder: {exc}", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"Done: {stats}")


@app.command("index-check")
def index_check(
    collection: Optional[str] = typer.Option(None),
    text_mode: Optional[str] = typer.Option(None, "--text-mode"),
) -> None:
    """Check whether the index matches Postgres. Exit 1 if there are problems."""
    s = get_settings()
    coll = collection or s.qdrant_collection
    mode = _resolve_mode(text_mode)
    with db.connect(s) as conn:
        problems = check_index(conn, _qdrant(), _embedder(), coll, mode)
    if problems:
        for p in problems[:50]:
            typer.echo(f"- {p}")
        typer.echo(f"{len(problems)} PROBLEM(S) FOUND")
        raise typer.Exit(code=1)
    typer.echo("OK")


def _percentile(sorted_vals: list[int], q: float) -> int:
    """Element at the nearest rank (nearest-rank method) of the sorted array."""
    idx = min(len(sorted_vals) - 1, int(round(q * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


@app.command("tokens-report")
def tokens_report() -> None:
    """Measure the real token count of every chunk to calibrate TOKEN_FACTOR. Does NOT change the chunking by itself."""
    s = get_settings()
    emb = _embedder()
    sql = """
        SELECT c.id::text AS chunk_id, c.noi_dung, c.trich_dan, c.so_token_uoc_tinh,
               d.dieu_so, d.chuong, d.muc, v.ten_ngan, v.so_hieu
        FROM chunk c JOIN dieu_khoan d ON d.id = c.dieu_khoan_id JOIN van_ban v ON v.id = c.van_ban_id
        WHERE v.trong_pham_vi ORDER BY c.id
    """
    with db.connect(s) as conn:
        rows = conn.execute(sql).fetchall()
    if not rows:
        typer.echo("No chunks in scope")
        raise typer.Exit(code=1)

    # Two measurements: noi_dung to compare with so_token_uoc_tinh (same definition); embed text to see truncation during embedding
    noi_dung = [r["noi_dung"] for r in rows]
    embed_text = [build_embed_text(r, "ngu_canh") for r in rows]
    real = emb.count_tokens(noi_dung)
    real_embed = emb.count_tokens(embed_text)
    est = [int(r["so_token_uoc_tinh"]) for r in rows]

    sorted_real = sorted(real)
    typer.echo(f"Chunk count: {len(rows)}")
    typer.echo(f"Real tokens (noi_dung): p50={_percentile(sorted_real, 0.5)} "
               f"p95={_percentile(sorted_real, 0.95)} max={sorted_real[-1]}")
    tong_real, tong_est = sum(real), sum(est)
    typer.echo(f"Real/estimated ratio: total={tong_real / tong_est:.3f} "
               f"mean per chunk={sum(a / b for a, b in zip(real, est) if b) / len(est):.3f}")
    typer.echo(f"Chunks > 512 tokens (noi_dung): {sum(1 for x in real if x > 512)}")
    typer.echo(f"embed_text chunks > 512: {sum(1 for x in real_embed if x > 512)} | "
               f"> DOC_MAX_LENGTH ({s.doc_max_length}): {sum(1 for x in real_embed if x > s.doc_max_length)}")
    typer.echo("10 longest chunks (by real tokens of noi_dung):")
    top = sorted(range(len(rows)), key=lambda i: real[i], reverse=True)[:10]
    for i in top:
        r = rows[i]
        typer.echo(f"  {r['trich_dan'][:70]} | real={real[i]} | estimated={est[i]}")


@app.command()
def search(
    query: Optional[str] = typer.Argument(None, help="Query (PowerShell may corrupt Vietnamese diacritics)"),
    query_file: Optional[Path] = typer.Option(None, "--query-file", help="Read the query from a UTF-8 file"),
    mode: str = typer.Option("hybrid_rerank", "--mode"),
    k: int = typer.Option(5, "--k"),
    all_status: bool = typer.Option(False, "--all-status", help="Do not filter by status"),
) -> None:
    """Quick search from the command line, printing a results table."""
    if query_file is not None:
        query = query_file.read_text(encoding="utf-8")
    if not query or not query.strip():
        raise typer.BadParameter("Missing query: pass QUERY or --query-file")
    s = get_settings()
    filters = Filters(tinh_trang=() if all_status else TINH_TRANG_MAC_DINH)
    retriever = make_retriever(s, mode)  # type: ignore[arg-type]
    t0 = time.perf_counter()
    try:
        chunks = retriever.search(query.strip(), filters, k)
    except EmbedderError as exc:
        typer.echo(f"ERROR embedder: {exc}", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"mode={mode} k={k} time={(time.perf_counter() - t0) * 1000:.0f} ms")
    for i, c in enumerate(chunks, 1):
        diem = f"{c.score:.4f}" + (f" (rerank {c.score_rerank:.4f})" if c.score_rerank is not None else "")
        typer.echo(f"{i}. {c.trich_dan} | {c.tinh_trang} | score {diem}")
        typer.echo(f"   {c.noi_dung[:120].replace(chr(10), ' ')}")


@app.command("smoke-titles")
def smoke_titles(
    n: int = typer.Option(20, "--n"),
    seed: int = typer.Option(1, "--seed"),
    mode: str = typer.Option("hybrid", "--mode"),
) -> None:
    """Technical check: whether an Article title (Điều) that is unique in the DB can be found again in the top 5.
    This is NOT a legal evaluation."""
    s = get_settings()
    with db.connect(s) as conn:
        rows = conn.execute(TITLES_SQL).fetchall()
    dem = Counter(r["dieu_tieu_de"] for r in rows)
    duy_nhat = sorted((r for r in rows if dem[r["dieu_tieu_de"]] == 1), key=lambda r: r["dieu_khoan_id"])
    if len(duy_nhat) < n:
        typer.echo(f"Only {len(duy_nhat)} unique titles, fewer than n={n}", err=True)
        raise typer.Exit(code=1)
    mau = random.Random(seed).sample(duy_nhat, n)

    retriever = make_retriever(s, mode)  # type: ignore[arg-type]
    # Empty filter because NĐ 126/2014 (Decree 126/2014) is still in status chua_xac_dinh (not yet determined) (Q13)
    filters = Filters(tinh_trang=(), linh_vuc=())
    trung = 0
    for r in mau:
        try:
            chunks = retriever.search(r["dieu_tieu_de"], filters, 5)
        except EmbedderError as exc:
            typer.echo(f"ERROR embedder: {exc}", err=True)
            raise typer.Exit(code=1)
        if any(c.dieu_khoan_id == r["dieu_khoan_id"] for c in chunks):
            trung += 1
        else:
            typer.echo(f"MISS: {r['so_hieu']} | {r['dieu_tieu_de']}")
    typer.echo(f"smoke-titles mode={mode} n={n} seed={seed}: {trung}/{n} in top-5")


@app.command("eval-retrieval")
def eval_retrieval(
    file: Optional[list[Path]] = typer.Option(None, "--file", help="JSONL evaluation set file (can be repeated). Default /eval/hon_nhan_gia_dinh.jsonl"),
    draft: bool = typer.Option(False, "--draft", help="Use the draft /data/eval/hngd-draft.jsonl (the report is marked DRAFT)"),
    configs: str = typer.Option(",".join(CONFIG_NAMES), "--configs", help="dense,sparse,hybrid,hybrid_rerank"),
    tap: str = typer.Option("all", "--tap", help="dev | test | all"),
    status_mode: str = typer.Option("mac_dinh", "--status-mode", help="mac_dinh | tat_ca"),
    collection: Optional[str] = typer.Option(None, "--collection", help="Defaults to QDRANT_COLLECTION"),
    text_mode: Optional[str] = typer.Option(None, "--text-mode", help="ngu_canh | noi_dung"),
    rerank_candidates: Optional[int] = typer.Option(None, "--rerank-candidates"),
    limit: Optional[int] = typer.Option(None, "--limit", help="Run only the first N questions (for timing)"),
    commit: str = typer.Option("chua_commit", "--commit", help="Commit hash written to the report"),
    min_recall5: float = typer.Option(0.0, "--min-recall5",
                                      help="(Optional) R@5 threshold over the WHOLE set; below it, exit 1. Disabled by default"),
    gate_tra_cuu_r5: float = typer.Option(0.85, "--gate-tra-cuu-r5",
                                          help="P2 GATE (D-13): R@5 of tra_cuu questions, main config. Below the threshold, exit 1"),
    target_tinh_huong_r10: float = typer.Option(0.80, "--target-tinh-huong-r10",
                                                help="Separate target (D-13): R@10 of tinh_huong questions. Report only, does not exit 1"),
    dedup_dieu: Optional[bool] = typer.Option(None, "--dedup-dieu/--no-dedup-dieu",
                                              help="Merge chunks of the same Article. Defaults to RETRIEVAL_DEDUP_DIEU"),
) -> None:
    """Evaluate retrieval on the labelled set. Writes data/eval/runs/<time>-<collection>-<tap>.json and .md."""
    s = get_settings()
    dedup = s.retrieval_dedup_dieu if dedup_dieu is None else dedup_dieu
    if file:
        paths = list(file)
    elif draft:
        paths = [s.data_dir / "eval" / "hngd-draft.jsonl"]
    else:
        paths = [s.eval_dir / "hon_nhan_gia_dinh.jsonl"]
        local = s.data_dir / "eval" / "hon_nhan_gia_dinh.local.jsonl"
        if local.exists():
            paths.append(local)
    for p in paths:
        if not p.exists():
            typer.echo(f"ERROR: evaluation set file not found {p}", err=True)
            raise typer.Exit(code=1)
    if status_mode not in STATUS_MODES:
        raise typer.BadParameter(f"status-mode must be one of {STATUS_MODES}")
    cfgs = [c.strip() for c in configs.split(",") if c.strip()]
    coll = collection or s.qdrant_collection
    mode = _resolve_mode(text_mode)
    cand = rerank_candidates or s.retrieval_rerank_candidates
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        result = run_eval(s, paths, cfgs, tap, status_mode, coll, mode, cand, draft=draft, commit=commit,
                          limit=limit, log=typer.echo, dedup_dieu=dedup)
    except (ValueError, EmbedderError) as exc:
        typer.echo(f"ERROR: {exc}", err=True)
        raise typer.Exit(code=1)
    json_path, md_path = write_report(result, s.data_dir / "eval" / "runs", stamp)
    primary = result["meta"]["primary"]
    typer.echo(f"N={result['meta']['n']} | excluded by legal effect={len(result['loai_bo'])} | status_mode={status_mode}")
    for c, r in result["configs"].items():
        t = r["tong"]
        typer.echo(f"{c}: R@5={t['recall@5']:.3f} CI95={t['recall@5_ci95']} R@10={t['recall@10']:.3f} "
                   f"MRR@10={t['mrr@10']:.3f} p50={t['p50_ms']} ms p95={t['p95_ms']} ms wall={r['wall_s']} s")
    typer.echo(f"Report: {md_path}")
    typer.echo(f"JSON: {json_path}")
    theo_loai = result["configs"][primary]["nhom"].get("loai", {})
    tc, th = theo_loai.get("tra_cuu"), theo_loai.get("tinh_huong")
    fail = False
    if tc:
        ok = tc["recall@5"] >= gate_tra_cuu_r5
        fail |= not ok
        typer.echo(f"[{'PASS' if ok else 'FAIL'}] P2 gate — tra_cuu R@5 ({primary}) = {tc['recall@5']:.3f} "
                   f"(n={tc.get('n')}, threshold {gate_tra_cuu_r5})")
    else:
        typer.echo("[FAIL] P2 gate — no tra_cuu questions in the set", err=True)
        fail = True
    if th:
        ok = th["recall@10"] >= target_tinh_huong_r10
        typer.echo(f"[{'PASS' if ok else 'NOT MET'}] Separate target — tinh_huong R@10 ({primary}) = {th['recall@10']:.3f} "
                   f"(n={th.get('n')}, target {target_tinh_huong_r10}; not blocking)")
    if min_recall5 and result["configs"][primary]["tong"]["recall@5"] < min_recall5:
        typer.echo(f"FAIL: overall R@5 of {primary} below threshold {min_recall5}", err=True)
        fail = True
    if fail:
        raise typer.Exit(code=1)


def _format_attempt(a: Attempt) -> str:
    """One line describing an attempt, for example: 'soan gemini-4-hydrogen: loi_503 (120 ms)'."""
    line = f"  {a.buoc} {a.model}: {a.ket_qua}"
    if a.ms is not None:
        line += f" ({a.ms} ms)"
    if a.chi_tiet:
        line += f" | {a.chi_tiet}"
    return line


@app.command("llm-quota")
def llm_quota() -> None:
    """Print the free-tier quota used so far in the current LA day. Reads the ledger only, does NOT call Gemini."""
    s = get_settings()
    counter = make_counter(s, make_ledger(s))
    tom_tat = counter.summary(
        s.answer_models(), s.llm_model_light, datetime.now(timezone.utc), ZoneInfo(s.app_timezone)
    )
    typer.echo(f"{'model':<28} {'used/RPD':>12} {'60s/RPM':>10} {'exhausted':>9}")
    for m in tom_tat["models"]:
        het = "yes" if m["het_ngay"] else "no"
        typer.echo(
            f"{m['model']:<28} {m['da_dung']:>6}/{m['rpd']:<5} {m['dung_60s']:>4}/{m['rpm']:<5} {het:>9}"
        )
    soan, viet = tom_tat["soan"], tom_tat["viet_lai"]
    typer.echo(f"answer {soan['con_lai']}/{soan['tong']} · rewrite {viet['con_lai']}/{viet['tong']} (remaining/total)")
    typer.echo(f"Resets at: {tom_tat['dat_lai_luc_hien_thi']} (Vietnam time)")


@app.command("llm-ping")
def llm_ping(
    buoc: str = typer.Option(..., "--buoc", help="viet_lai | soan"),
    text_file: Path = typer.Option(..., "--text-file", help="UTF-8 file containing the question"),
) -> None:
    """Make one trial call to the LLM chain (uses 1 real quota unit). Run only when the project owner asks."""
    if buoc not in ("viet_lai", "soan"):
        raise typer.BadParameter("buoc must be viet_lai or soan")
    text = unicodedata.normalize("NFC", text_file.read_text(encoding="utf-8")).strip()
    if not text:
        raise typer.BadParameter("Question file is empty")
    s = get_settings()
    viet_lai, soan = make_chains(s)
    chain = viet_lai if buoc == "viet_lai" else soan
    try:
        result, attempts = asyncio.run(
            chain.generate([Message("user", text)], system=None, nguon="cli")
        )
    except ChainExhausted as exc:
        for a in exc.attempts:
            typer.echo(_format_attempt(a))
        typer.echo("ERROR: no models left to try", err=True)
        raise typer.Exit(code=1)
    except LLMError as exc:
        typer.echo(f"ERROR: {exc}", err=True)
        raise typer.Exit(code=1)
    for a in attempts:
        typer.echo(_format_attempt(a))
    typer.echo(f"model: {result.model}")
    typer.echo(result.text[:200])


@app.command("dat-ten-cuoc")
def dat_ten_cuoc(
    thu: bool = typer.Option(False, "--thu", help="Only print the suggested names, do not write to the DB"),
    gian_cach_s: float = typer.Option(5.0, "--gian-cach", help="Seconds to wait between two model calls"),
) -> None:
    """Name old conversations that still use their first question verbatim as the name (D-22). Each conversation costs 1 light-model call."""
    s = get_settings()
    viet_lai, _ = make_chains(s)
    store = PgHistoryStore(lambda: db.connect(s))
    with db.connect(s) as conn:
        rows = untitled_conversations(conn)
    typer.echo(f"{len(rows)} conversations without a name")

    async def _chay() -> None:
        # One event loop for the whole loop: the provider's httpx client cannot be reused across several loops
        for i, r in enumerate(rows):
            if i:
                await asyncio.sleep(gian_cach_s)
            try:
                result, _ = await viet_lai.generate(
                    title_messages(r["cau_hoi"]), system=TITLE_SYSTEM, nguon="cli"
                )
            except (ChainExhausted, LLMError) as exc:
                typer.echo(f"SKIPPED {r['id'][:8]}: {type(exc).__name__}", err=True)
                continue
            ten = clean_title(result.text)
            if ten is None:
                typer.echo(f"SKIPPED {r['id'][:8]}: model returned an empty result", err=True)
                continue
            typer.echo(f"{r['id'][:8]} | {r['cau_hoi'][:60]} → {ten}")
            if not thu:
                store.set_title(r["id"], ten)

    asyncio.run(_chay())


@app.command("history-tail")
def history_tail(n: int = typer.Option(5, "--n", help="Number of most recent questions to print")) -> None:
    """Print the most recent questions (Vietnam time) for manual checking, so you do not have to write SQL."""
    s = get_settings()
    tz = ZoneInfo(s.app_timezone)
    with db.connect(s) as conn:
        rows = tail_lan_hoi(conn, n)
    for r in rows:
        tao_luc = r["tao_luc"].astimezone(tz).strftime("%d/%m/%Y %H:%M:%S")
        canh_bao = "yes" if r["canh_bao_trich_dan"] else "no"
        hoi_thoai = r["hoi_thoai_id"][:8]
        typer.echo(
            f"{tao_luc} | hoi_thoai: {hoi_thoai} | turn: {r['thu_tu']} | {r['trang_thai']} | "
            f"{r['loai_loi'] or '-'} | citation_warning: {canh_bao} | {r['cau_hoi'][:60]}"
        )


if __name__ == "__main__":
    app()
