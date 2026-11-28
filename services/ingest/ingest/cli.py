"""Command-line interface of the ingest service.

Current commands: version, page-info (wave 1); robots-check, sitemap, fetch-hf, crawl (wave 2); parse-file (wave 4);
db-upgrade, db-current, db-downgrade, stats (wave 5); load, full stats (wave 6); verify (wave 7).
New commands are added with the `@app.command()` decorator in this file (or split into a module and registered on `app`).
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Optional

import httpx
import pandas as pd
import psycopg
import typer
from alembic import command
from alembic.config import Config

from ingest import __version__
from ingest.config import get_settings
from ingest.crawl import CrawlError, crawl_document
from ingest.db import connect
from ingest.discover import run_discover
from ingest.eval_build import (
    build_eval, choose_sample, coverage, dedupe, merge_review, read_jsonl, render_md, summarize,
    to_review_row, write_jsonl,
)
from ingest.eval_map import load_article_index, map_question, so_hieu_key
from ingest.eval_sources import (
    SOURCES, EvalFetchError, MissingTokenError, download_source, load_source, probe_alqac,
)
from ingest.hf_dataset import download_hf, load_metadata, load_relationships
from ingest.http import ForbiddenUrlError, VbplClient
from ingest.chunking import chunk_article
from ingest.load import LoadError, load_document, load_relations
from ingest.metadata import doc_meta_from_page
from ingest.provisions import parse_provisions
from ingest.relations import label_report
from ingest.rsc import RscError, parse_vbpl_page
from ingest.scope import load_scope
from ingest.sitemap import SitemapError, build_id_to_url, load_id_to_url
from ingest.verify import run_verify, write_report

app = typer.Typer(no_args_is_help=True, add_completion=False)

# Root of the ingest service (the folder that contains alembic.ini), derived from this file's location
_ROOT = Path(__file__).resolve().parent.parent

# Tables of the wave-5 schema, used by the stats command (fixed names, not taken from user input)
_BANG_SCHEMA: tuple[str, ...] = ("van_ban", "dieu_khoan", "chunk", "quan_he_van_ban")


def _alembic_config() -> Config:
    """Alembic configuration pointing at the service's migrations folder."""
    cfg = Config(str(_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(_ROOT / "migrations"))
    return cfg


@app.callback()
def _main() -> None:
    """Tool for loading legal document text (crawl, parse, load into Postgres)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)


@app.command()
def version() -> None:
    """Print the version of the ingest service."""
    typer.echo(__version__)


@app.command("page-info")
def page_info(path: Path = typer.Argument(..., help="Path to a downloaded vbpl.vn detail-page HTML file")) -> None:
    """Decode one downloaded HTML file and print its metadata (does not write to DB)."""
    html = path.read_text(encoding="utf-8")
    try:
        page = parse_vbpl_page(html)
    except RscError as exc:
        typer.echo(f"RSC decoding error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    meta = doc_meta_from_page(page)
    for field, value in asdict(meta).items():
        typer.echo(f"{field}: {value}")
    content = page.content_html or ""
    prov_article_marker = 'class="prov-article"'
    typer.echo(f"content_html_len: {len(content)}")
    typer.echo(f"prov_article_count: {content.count(prov_article_marker)}")


@app.command("robots-check")
def robots_check(urls: list[str] = typer.Argument(..., help="One or more URLs to check")) -> None:
    """Print ALLOW/DENY for each URL based on the hard block and robots.txt. Does not download detail pages."""
    settings = get_settings()
    with VbplClient(settings) as client:
        for url in urls:
            typer.echo(f"{'ALLOW' if client.is_allowed(url) else 'DENY'}  {url}")


@app.command()
def sitemap(
    refresh: bool = typer.Option(False, "--refresh", help="Discard the cache and download the sitemap again"),
    scope: Optional[str] = typer.Option(None, "--scope", help="Scope code, e.g. hngd"),
) -> None:
    """Build the vbpl_id -> URL table from the central sitemaps; print the number of URLs and the URL of each in-scope document."""
    settings = get_settings()
    with VbplClient(settings) as client:
        id_to_url = build_id_to_url(client, settings, refresh=refresh)
    typer.echo(f"Total number of detail URLs: {len(id_to_url)}")
    if scope:
        for doc in load_scope(scope).van_ban:
            url = id_to_url.get(doc.vbpl_id, "NOT IN SITEMAP")
            typer.echo(f"{doc.vbpl_id} | {doc.so_hieu} | {url}")


@app.command("fetch-hf")
def fetch_hf(force: bool = typer.Option(False, "--force", help="Download again even if the files exist")) -> None:
    """Download the Hugging Face dataset (relationships, metadata) and print the manifest."""
    settings = get_settings()
    manifest = download_hf(settings, force=force)
    typer.echo(f"dataset: {manifest['dataset']}")
    for name, info in manifest["files"].items():
        typer.echo(f"[{name}]")
        for key, value in info.items():
            typer.echo(f"  {key}: {value}")


@app.command()
def crawl(
    scope: Optional[str] = typer.Option(None, "--scope", help="Scope code, e.g. hngd"),
    ids: list[str] = typer.Option([], "--id", help="vbpl_id to download (can be repeated)"),
    force: bool = typer.Option(False, "--force", help="Download again even if the cache exists"),
) -> None:
    """Download detail pages. URLs come from the scope (url field) or from the sitemap. On any error, exit with code 1."""
    if not scope and not ids:
        typer.echo("Need --scope or --id", err=True)
        raise typer.Exit(code=2)
    settings = get_settings()

    targets: list[tuple[str, str | None]] = []
    if scope:
        targets += [(d.vbpl_id, d.url) for d in load_scope(scope).van_ban]
    targets += [(i, None) for i in ids]
    unique: dict[str, str | None] = {}
    for vbpl_id, url in targets:
        unique.setdefault(vbpl_id, url)   # keep order, drop duplicate ids

    try:
        id_to_url = load_id_to_url(settings) if any(u is None for u in unique.values()) else {}
    except SitemapError as exc:
        typer.echo(f"[ERROR] {exc}")
        raise typer.Exit(code=1) from exc

    failed = 0
    with VbplClient(settings) as client:
        for vbpl_id, url in unique.items():
            url = url or id_to_url.get(vbpl_id)
            if not url:
                typer.echo(f"[MISSING URL] {vbpl_id}")
                failed += 1
                continue
            try:
                path = crawl_document(client, settings, vbpl_id, url, force=force)
                typer.echo(f"[OK] {vbpl_id} -> {path}")
            except (CrawlError, ForbiddenUrlError, httpx.HTTPError, RuntimeError) as exc:
                typer.echo(f"[ERROR] {vbpl_id}: {exc}")
                failed += 1
    if failed:
        raise typer.Exit(code=1)


@app.command("rel-labels")
def rel_labels() -> None:
    """Check relation labels (wave 3A checkpoint): compare LABEL_MAP with issue dates; print the top 30 statuses and types."""
    settings = get_settings()
    rels = load_relationships(settings)
    meta = load_metadata(settings)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_rows", None)
    pd.set_option("display.max_colwidth", 60)
    typer.echo("== Relation label check ==")
    typer.echo(label_report(rels, meta).to_string(index=False))
    typer.echo("\n== Top 30 tinh_trang_hieu_luc ==")
    typer.echo(meta["tinh_trang_hieu_luc"].value_counts(dropna=False).head(30).to_string())
    typer.echo("\n== Top 30 loai_van_ban ==")
    typer.echo(meta["loai_van_ban"].value_counts(dropna=False).head(30).to_string())


@app.command()
def discover(
    scope: str = typer.Option(..., "--scope", help="Scope code, e.g. hngd"),
    depth: int = typer.Option(2, "--depth", help="Search depth for effect-making documents"),
    max_fetch: int = typer.Option(60, "--max-fetch", help="Maximum number of candidates whose pages are fetched"),
    no_fetch: bool = typer.Option(False, "--no-fetch", help="Use the cache only, do not download new pages"),
) -> None:
    """Find effect-making and guidance documents around the scope, check their status on vbpl.vn; write .md and .json (P1.2)."""
    settings = get_settings()
    md_path = run_discover(scope, settings, depth=depth, max_fetch=max_fetch, fetch=not no_fetch)
    typer.echo(str(md_path))
    typer.echo(str(md_path.with_suffix(".json")))


@app.command("parse-file")
def parse_file(
    path: Path = typer.Argument(..., help="Path to a downloaded vbpl.vn detail-page HTML file"),
    show: Optional[str] = typer.Option(None, "--show", help="Điều number to print in detail, e.g. 8"),
    max_tokens: int = typer.Option(512, "--max-tokens", help="Estimated token threshold for each chunk"),
) -> None:
    """Split into Chương/Mục/Điều/Khoản/Điểm and cut chunks from one HTML file (does not write to DB)."""
    html = path.read_text(encoding="utf-8")
    try:
        page = parse_vbpl_page(html)
    except RscError as exc:
        typer.echo(f"RSC decoding error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    meta = doc_meta_from_page(page)
    typer.echo(f"Document number: {meta.so_hieu} | Status: {meta.tinh_trang_goc} {meta.tinh_trang_ten or ''}".rstrip())
    ten_ngan = " ".join(x for x in (meta.loai_goc, meta.so_hieu) if x) or meta.ten or str(path)

    doc = parse_provisions(page.content_html or "")
    articles = doc.articles
    n_clause = sum(len(a.clauses) for a in articles)
    n_item = sum(len(c.items) for a in articles for c in a.clauses)
    n_bang = sum(1 for a in articles if a.co_bang)
    n_bai_bo = sum(1 for a in articles if a.bi_bai_bo_trong_van_ban)
    chunks = {a.dieu_so: chunk_article(a, ten_ngan, max_tokens=max_tokens) for a in articles}
    n_chunk = sum(len(v) for v in chunks.values())
    n_over = sum(1 for v in chunks.values() for ch in v if ch.so_token > max_tokens)

    typer.echo(f"Điều: {len(articles)} | Khoản: {n_clause} | Điểm: {n_item} | Warnings: {len(doc.warnings)}")
    typer.echo(f"Điều with a table: {n_bang} | Điều with a repeal: {n_bai_bo}")
    typer.echo(f"Chunks: {n_chunk} | Chunks over {max_tokens} tokens: {n_over}")
    for label, lines in (("Preamble", doc.preamble), ("Trailer", doc.trailer)):
        for line in lines[:3]:
            typer.echo(f"{label}: {line[:120]}")
    for w in doc.warnings:
        typer.echo(f"[WARNING] {w}")

    if show:
        for a in articles:
            if a.dieu_so != show.lower():
                continue
            typer.echo(f"\n== Điều {a.dieu_so} ==")
            typer.echo(a.text)
            for ch in chunks[a.dieu_so]:
                typer.echo(f"\n-- chunk {ch.vi_tri} | khoản {ch.khoan_so} | {ch.so_token} tokens | {ch.trich_dan}")
                typer.echo(ch.noi_dung)


@app.command("db-upgrade")
def db_upgrade(revision: str = typer.Argument("head", help="Target revision, default head")) -> None:
    """Run Alembic migrations up to the target revision (wave 5)."""
    command.upgrade(_alembic_config(), revision)


@app.command("db-current")
def db_current() -> None:
    """Print the current Alembic revision of the DB (wave 5)."""
    command.current(_alembic_config())


@app.command("db-downgrade")
def db_downgrade(revision: str = typer.Argument("base", help="Target revision, default base (drops the schema)")) -> None:
    """Roll Alembic migrations back to the target revision (wave 5). This command deletes the data of the dropped tables."""
    command.downgrade(_alembic_config(), revision)


@app.command()
def load(
    scope: str = typer.Option(..., "--scope", help="Scope code, e.g. hngd"),
    skip_relations: bool = typer.Option(False, "--skip-relations", help="Load documents only, skip relations"),
) -> None:
    """Load in-scope documents from raw (crawl first), then load relations (wave 6). On any error, exit with code 1."""
    settings = get_settings()
    sc = load_scope(scope)
    failed = 0
    with connect(settings) as conn:
        for sd in sc.van_ban:
            try:
                res = load_document(conn, settings, sc, sd)
            except (LoadError, RscError, psycopg.Error, OSError) as exc:
                typer.echo(f"[ERROR] {sd.vbpl_id} {sd.so_hieu}: {exc}")
                failed += 1
                continue
            typer.echo(f"[OK] {sd.vbpl_id} {sd.so_hieu}: {res.so_dieu} Điều, {res.so_chunk} chunks, "
                       f"{res.so_canh_bao} warnings")
        if not skip_relations:
            try:
                rel = load_relations(conn, settings, sc)
            except (LoadError, psycopg.Error, OSError, KeyError, ValueError) as exc:
                typer.echo(f"[ERROR] relations: {exc}")
                failed += 1
            else:
                typer.echo(f"[OK] relations: HF kept by type {rel.hf_theo_loai}; dropped by type {rel.bo_theo_loai}; "
                           f"manual effects {rel.thu_cong}; stubs {rel.stub}")
    if failed:
        raise typer.Exit(code=1)


@app.command()
def stats() -> None:
    """Print the row counts of the schema, a summary table per in-scope document, Điều status and relations (waves 5, 6)."""
    settings = get_settings()
    with connect(settings) as conn:
        typer.echo("== Row counts per table ==")
        for bang in _BANG_SCHEMA:
            # Table names come from the fixed tuple above, so string concatenation is safe
            so_dong = conn.execute(f"SELECT count(*) FROM {bang}").fetchone()[0]
            typer.echo(f"{bang}: {so_dong}")

        typer.echo("\n== In-scope documents ==")
        typer.echo(f"vbpl_id | so_hieu | tinh_trang | so_dieu | so_chunk | chunk_vuot_{settings.chunk_max_tokens}")
        rows = conn.execute(
            "SELECT v.vbpl_id, v.so_hieu, v.tinh_trang, "
            "(SELECT count(*) FROM dieu_khoan d WHERE d.van_ban_id = v.id), "
            "(SELECT count(*) FROM chunk c WHERE c.van_ban_id = v.id), "
            "(SELECT count(*) FROM chunk c WHERE c.van_ban_id = v.id AND c.so_token_uoc_tinh > %s) "
            "FROM van_ban v WHERE v.trong_pham_vi ORDER BY v.vbpl_id",
            (settings.chunk_max_tokens,),
        ).fetchall()
        for vbpl_id, so_hieu, tinh_trang, so_dieu, so_chunk, vuot in rows:
            typer.echo(f"{vbpl_id} | {so_hieu} | {tinh_trang} | {so_dieu} | {so_chunk} | {vuot}")

        typer.echo("\n== Điều by status and source ==")
        for tt, nguon, n in conn.execute(
                "SELECT tinh_trang, tinh_trang_nguon, count(*) FROM dieu_khoan GROUP BY 1, 2 ORDER BY 1, 2").fetchall():
            typer.echo(f"{tt} | {nguon}: {n}")

        typer.echo("\n== Relations by type and source ==")
        for loai, nguon, n in conn.execute(
                "SELECT loai, nguon_du_lieu, count(*) FROM quan_he_van_ban GROUP BY 1, 2 ORDER BY 1, 2").fetchall():
            typer.echo(f"{loai} | {nguon}: {n}")

        so_stub = conn.execute("SELECT count(*) FROM van_ban WHERE NOT trong_pham_vi").fetchone()[0]
        typer.echo(f"\nOut-of-scope documents (stubs): {so_stub}")


@app.command()
def verify(
    n: int = typer.Option(20, "--n", help="Number of Điều in the sample to compare manually"),
    seed: Optional[int] = typer.Option(None, "--seed", help="Sampling seed (same seed gives the same sample)"),
    check_all: bool = typer.Option(False, "--all", help="Check the verbatim text of every Điều, not only the sample"),
) -> None:
    """Check the number of Điều (DB vs raw) and the verbatim text (sample, or --all); write data/verify/verify-<stamp>.md (wave 7).
    If there are any FAIL, exit with code 1. This command does not change data or the parser."""
    settings = get_settings()
    with connect(settings) as conn:
        report = run_verify(conn, settings, n=n, seed=seed, check_all=check_all)

    typer.echo("== Structure: number of Điều in DB and re-parsed from raw ==")
    for s in report.structure:
        ket_qua = "PASS" if s.ok else f"FAIL ({s.chi_tiet})"
        typer.echo(f"[{ket_qua}] {s.vbpl_id} {s.so_hieu}: DB {s.so_dieu_db} | raw {s.so_dieu_raw}")

    typer.echo(f"\n== Verbatim text ({report.che_do}, n={n}, seed={seed}) ==")
    typer.echo("vbpl_id | so_hieu | checked | PASS | FAIL")
    for s in report.structure:
        kiem = [c for c in report.checks if c.vbpl_id == s.vbpl_id]
        pass_n = sum(c.ok for c in kiem)
        typer.echo(f"{s.vbpl_id} | {s.so_hieu} | {len(kiem)} | {pass_n} | {len(kiem) - pass_n}")
    if not check_all:
        typer.echo("\nSample:")
        for c in report.mau:
            typer.echo(f"[{'PASS' if c.ok else 'FAIL'}] {c.vbpl_id} Điều {c.dieu_so}: {c.chi_tiet}")

    fails = [c for c in report.checks if not c.ok]
    if fails:
        typer.echo("\n== List of verbatim FAILs ==")
        for c in fails:
            typer.echo(f"[FAIL] {c.vbpl_id} {c.so_hieu} Điều {c.dieu_so} (occurrence {c.lan_xuat_hien}): {c.chi_tiet}")

    tong_pass = sum(c.ok for c in report.checks)
    typer.echo(f"\nVerbatim total: {len(report.checks)} checked, PASS {tong_pass}, FAIL {len(fails)}")
    typer.echo(f"Structure FAIL: {sum(not s.ok for s in report.structure)}")
    path = write_report(report, settings.data_dir)
    typer.echo(f"Report: {path}")
    if report.so_fail:
        raise typer.Exit(code=1)


def _scope_keys(scope: str) -> frozenset[str]:
    """Keys (so_hieu) of the in-scope documents (read from scope/<ma>.toml, no DB needed)."""
    return frozenset(so_hieu_key(d.so_hieu) for d in load_scope(scope).van_ban)


@app.command("eval-fetch")
def eval_fetch(
    source: str = typer.Option("all", "--source", help="zalo | pbgdpl | alqac | all"),
    force: bool = typer.Option(False, "--force", help="Download again even if the files exist"),
) -> None:
    """Download the evaluation datasets into data/eval_src and write the manifest (sha256). ALQAC needs HF_TOKEN. On any error, exit with code 1."""
    names = list(SOURCES) if source == "all" else [source]
    if any(n not in SOURCES for n in names):
        typer.echo(f"Invalid source: {source}; choose zalo, pbgdpl, alqac or all", err=True)
        raise typer.Exit(code=2)
    settings = get_settings()
    failed = 0
    for name in names:
        try:
            manifest = download_source(settings, name, force=force)
        except MissingTokenError:
            typer.echo(f"[SKIPPED] {name}: HF_TOKEN not set")
            continue
        except (EvalFetchError, httpx.HTTPError) as exc:
            typer.echo(f"[ERROR] {exc}")
            failed += 1
            continue
        typer.echo(f"[OK] {name}: {manifest['dataset']} @ {manifest['revision'][:12]}")
        for rel, info in manifest["files"].items():
            typer.echo(f"  {rel}: {info['bytes']} bytes, sha256 {info['sha256']}")
    if failed:
        raise typer.Exit(code=1)


@app.command("eval-probe")
def eval_probe(
    source: str = typer.Option(..., "--source", help="Currently only alqac is supported"),
    scope: str = typer.Option("hngd", "--scope", help="Scope code"),
) -> None:
    """Print the structure of the downloaded ALQAC files (keys, top law_id, number of labels in scope). Used at CHECKPOINT 2."""
    if source != "alqac":
        typer.echo("eval-probe only supports --source alqac", err=True)
        raise typer.Exit(code=2)
    for line in probe_alqac(get_settings(), _scope_keys(scope)):
        typer.echo(line)


@app.command("eval-candidates")
def eval_candidates(
    scope: str = typer.Option("hngd", "--scope", help="Scope code, e.g. hngd"),
    seed: int = typer.Option(20261127, "--seed", help="Seed for the review sample"),
    sample_frac: float = typer.Option(0.2, "--sample-frac", help="Random sample rate among the auto-accepted items"),
    sample_min: int = typer.Option(15, "--sample-min", help="Minimum sample size per source"),
    pbgdpl_khong_ro_nam: str = typer.Option("bo", "--pbgdpl-khong-ro-nam",
                                            help="bo | kiem: a 'Luật HN&GĐ' basis that does not state the year"),
) -> None:
    """Map the labels of the sources to Điều in the DB, merge duplicates, sample; write data/eval/review/<scope>-review.jsonl and .md.
    Does not write to eval/. If the old review file has decisions, keep them (merged by cid)."""
    if pbgdpl_khong_ro_nam not in ("bo", "kiem"):
        typer.echo("--pbgdpl-khong-ro-nam must be bo or kiem", err=True)
        raise typer.Exit(code=2)
    settings = get_settings()
    sc = load_scope(scope)
    with connect(settings) as conn:
        idx = load_article_index(conn, sc.linh_vuc)
    scope_keys = frozenset(idx.key_to_so_hieu)

    raw_counts: dict[str, int] = {}
    cands = []
    for name in SOURCES:
        if not (settings.eval_src_dir / name / "manifest.json").exists():
            typer.echo(f"[SKIPPED] {name}: not downloaded yet (run eval-fetch --source {name})")
            continue
        try:
            questions = load_source(name, settings, scope_keys)
        except (ValueError, OSError, KeyError) as exc:
            typer.echo(f"[ERROR] {name}: {exc}")
            raise typer.Exit(code=1) from exc
        raw_counts[name] = len(questions)
        cands += [map_question(rq, idx, pbgdpl_no_year=(pbgdpl_khong_ro_nam == "kiem")) for rq in questions]
    if not cands:
        typer.echo("No source has been downloaded yet; run eval-fetch first")
        raise typer.Exit(code=1)

    cands = dedupe(cands)
    choose_sample(cands, frac=sample_frac, min_n=sample_min, seed=seed)
    rows = [to_review_row(c) for c in cands]
    review_dir = settings.eval_work_dir / "review"
    review_path = review_dir / f"{scope}-review.jsonl"
    if review_path.exists():
        rows = merge_review(read_jsonl(review_path), rows)
        typer.echo(f"Merged with the old review file (project owner's decisions kept): {review_path}")
    write_jsonl(review_path, rows)

    summary = summarize(raw_counts, rows)
    cover = coverage(rows, sorted(idx.key_to_so_hieu.values()))
    md_path = review_dir / f"{scope}-review.md"
    md_path.write_text(render_md(rows, summary, cover, idx, {
        "seed": seed, "frac": sample_frac, "min_n": sample_min, "khong_ro_nam": pbgdpl_khong_ro_nam,
    }), encoding="utf-8")

    typer.echo("\n== Summary by source ==")
    typer.echo("source | raw | after dedupe | with in-scope labels | auto-accepted | needs review | dropped")
    for s in summary:
        typer.echo(f"{s['nguon']} | {s['tho']} | {s['sau_gop']} | {s['co_nhan_pvi']} | "
                   f"{s['tu_dong_nhan']} | {s['can_kiem']} | {s['loai']}")
        if s["ly_do_loai"]:
            typer.echo("   reasons for dropping: " + ", ".join(f"{k} {v}" for k, v in s["ly_do_loai"].items()))
    typer.echo("\n== Coverage by document (questions not dropped) ==")
    for so, n in cover.items():
        typer.echo(f"{so}: {n}{'   [0 QUESTIONS, needs manual drafting]' if n == 0 else ''}")
    n_can_kiem = sum(1 for r in rows if r["trang_thai"] == "can_kiem" and r.get("quyet_dinh") is None)
    typer.echo(f"\ncan_kiem items without a decision: {n_can_kiem}")
    typer.echo(f"Review file: {review_path}")
    typer.echo(f"Read: {md_path}")


@app.command("eval-build")
def eval_build_cmd(
    scope: str = typer.Option("hngd", "--scope", help="Scope code, e.g. hngd"),
    draft: bool = typer.Option(False, "--draft", help="Draft including unchecked items (not written to eval/)"),
) -> None:
    """Build the evaluation set. Without --draft: write eval/<linh_vuc>.jsonl (committable sources) and data/eval/<linh_vuc>.local.jsonl.
    If any can_kiem item has no decision yet, exit with code 1 and write nothing."""
    settings = get_settings()
    sc = load_scope(scope)
    review_path = settings.eval_work_dir / "review" / f"{scope}-review.jsonl"
    if not review_path.exists():
        typer.echo(f"No {review_path} yet; run eval-candidates first")
        raise typer.Exit(code=1)
    with connect(settings) as conn:
        idx = load_article_index(conn, sc.linh_vuc)
    review = read_jsonl(review_path)
    tu_soan_path = settings.eval_dir / f"{sc.linh_vuc}.tu_soan.jsonl"
    tu_soan = read_jsonl(tu_soan_path) if tu_soan_path.exists() else []
    commit = {s.strip() for s in settings.eval_commit_sources.split(",") if s.strip()}
    committed, local, problems = build_eval(review, tu_soan, idx, commit, draft)

    if draft:
        out = settings.eval_work_dir / f"{scope}-draft.jsonl"
        write_jsonl(out, committed + local)
        typer.echo("DRAFT, not yet checked")
        for p in problems:
            typer.echo(f"[WARNING] {p}")
        typer.echo(f"Written: {out}")
    else:
        if problems:
            for p in problems:
                typer.echo(f"[BLOCKED] {p}")
            typer.echo(f"{len(problems)} items remain; no file written. The project owner checks them, then rerun.")
            raise typer.Exit(code=1)
        out_commit = settings.eval_dir / f"{sc.linh_vuc}.jsonl"
        out_local = settings.eval_work_dir / f"{sc.linh_vuc}.local.jsonl"
        write_jsonl(out_commit, committed)
        write_jsonl(out_local, local)
        typer.echo(f"Written: {out_commit} ({len(committed)} questions, committable)")
        typer.echo(f"Written: {out_local} ({len(local)} questions, local only)")

    typer.echo("\n== By source ==")
    for dataset, n in sorted(_count_by(committed + local, lambda r: r["nguon"]["dataset"]).items()):
        typer.echo(f"{dataset}: {n}")
    typer.echo("== By type ==")
    for k, n in sorted(_count_by(committed + local, lambda r: r["loai"]).items()):
        typer.echo(f"{k}: {n}")
    typer.echo("== By document (number of questions) ==")
    per_so: Counter[str] = Counter()
    for r in committed + local:
        per_so.update({e["so_hieu"] for e in r["can_cu"]})
    for so in sorted(idx.key_to_so_hieu.values()):
        typer.echo(f"{so}: {per_so.get(so, 0)}")
    if problems:
        typer.echo(f"[WARNING] {len(problems)} problems (draft)")


def _count_by(rows: list[dict], key) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        k = key(r)
        out[k] = out.get(k, 0) + 1
    return out
