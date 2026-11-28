# Execution plan P1.2 → P1.6 (vn-legal-agent)

## 0. What was verified on the sample files (run with stdlib on luat52/nd126/ttlt01)

- **RSC:** concatenate every `self.__next_f.push([1,"..."])` (skip `[0]` and `[2,null]`), encode as UTF-8, then split into records. `2b:T3cb7f,` is exactly 248,703 UTF-8 **bytes** (not characters). A T record has no trailing `\n`; the next record follows immediately. `initialDoc` is in record `d` (plain JSON). The `Legislation` JSON-LD is a real `<script type="application/ld+json">` tag in the HTML.
- **prov-\*:** the `id` of `<p>` is **not unique**. Multi-line Chương (Chapter) / Mục (Section) share one id, and an Điều (Article) without Khoản (Clause) shares its id with the `prov-content` paragraph of the Điều body. `prov-content` usually has no id. So **do not use the paragraph uuid as a key**, store it for reference only.
- `<br>` appears in `prov-chapter/section` (NĐ (Decree) 126: "Chương I<br>PHẠM VI…"). Mục can span several lines (NĐ 126 Mục 2 is 4 lines long). There is no stray `<p>` in tables in the middle of the body. Tables only appear at the start (national motto) and the end (signature).
- The tree-building algorithm below yields **the exact real numbers**: Luật (Law) 52 has 133 Điều, 294 Khoản, 80 Điểm (Point). NĐ 126: 67/167/101. TTLT (Joint Circular) 01: 9/27/22. No warnings, Điều numbers are continuous 1..N, and the synthetic cases (Điều 8a, repeal, wrong class, quotation marks) all give correct results.
- Token estimate (words/punctuation × 1.3): Luật 52 has 3 Điều over 512 (Điều 3, 5, 59). NĐ 126 has 11 Điều over, TTLT has 6.
- **The sitemap has UUID-style ids** (new documents, e.g. `--8f0e8490-d0d9-11f1-…`): 45,414/58,030 URLs are numeric, the rest are UUIDs. The HF dataset also records the id as a string (number, UUID or with a portal prefix). ⇒ `vbpl_id` must be `text`.
- Environment: Python's `RobotFileParser` applies the **first** matching rule. If robots has `Allow: /` before `Disallow: /api/`, it still allows `/api/`. ⇒ A hard-coded allow/deny path list is required.

## 1. Proposed decisions (the project owner approves, then records them as D-12…)

| # | Proposal | Reason |
|---|---|---|
| Q1 | **Split into 2 tables:** `dieu_khoan` = 1 row per Điều (verbatim, source of truth for citations and get_article), `chunk` = retrieval unit (1 Điều or 1 Khoản). Qdrant point id = `chunk.id` | Matches the criterion "each Điều is one row". Changing the chunk rule (D-05) does not touch the source data. architecture.md §3 must be updated accordingly |
| Q2 | **Alembic + migrations written in plain SQL** (`op.execute`). SQLAlchemy is only a dependency of Alembic. Read/write code uses **plain psycopg 3** (D-10). No ORM, no autogenerate | SQL is directly visible, easy for small models, matches the api. The schema is small so autogenerate is unnecessary |
| Q3 | Migrations live in **services/ingest** (ingest is the only writer in P1–P2). Run with `docker compose run --rm ingest db-upgrade`. When the api needs its own tables (P6), split out a `migrate` service | Fewer services |
| Q4 | Stable keys: `dieu_khoan.id = uuid5(NS, "dieu|vbpl_id|dieu_so|lan_xuat_hien")`, `chunk.id = uuid5(NS, "chunk|dieu_id|vi_tri")`. Reload = delete then insert in 1 transaction per document (ids do not change) | Idempotent, Qdrant stays in sync |
| Q5 | Related documents outside the scope are stored as "stub" rows in `van_ban` (`trong_pham_vi=false`, `nguon_metadata='hf_dataset'`) | Gives an FK, and `check_validity` can answer "replaced by X" |
| Q6 | Only load edges with **both ends in scope**, or edges of type {sửa đổi/bổ sung/thay thế/bãi bỏ/hết hiệu lực (1 phần)/đính chính/tạm ngưng/đình chỉ/hướng dẫn/giải thích/hợp nhất} (amend/supplement/replace/repeal/expire (partial)/correct/suspend/halt/guide/interpret/consolidate). Drop "căn cứ/dẫn chiếu/liên quan" (basis/reference/related) edges to out-of-scope documents | Avoids hundreds of noisy edges |
| Q7 | Điều-level effect: documents with **HHL1P** (partially expired) have every Điều = `chua_xac_dinh`, **until** the project owner fills in `[[tac_dong_dieu]]` and sets `da_xac_minh_dieu=true` in the scope TOML | Never mistake a repealed Điều for one in effect. Consequence: NĐ 126 and NĐ 123 are unusable until verified |
| Q8 | `ten_ngan` used for citations ("Luật Hôn nhân và gia đình 2014") is declared in the TOML. Default is `"<docType.name> <so_hieu>"` | |
| Q9 | UA `vn-legal-agent-ingest/0.1 (du an phi thuong mai; tuan thu robots.txt)`, 3s spacing (minimum 2s, validated). If vbpl blocks this UA then **stop and ask**, do not fake a browser UA | |
| Q10 | After the first download, pin `HF_DATASET_REVISION` = commit sha (taken from the manifest) | Reproducible |

## 2. Service structure

```
services/ingest/
  Dockerfile  requirements.txt  .dockerignore  pytest.ini  alembic.ini
  migrations/env.py  migrations/script.py.mako  migrations/versions/0001_khoi_tao_schema.py
  scope/hngd.toml
  ingest/__init__.py __main__.py cli.py config.py textnorm.py
         rsc.py metadata.py http.py sitemap.py crawl.py hf_dataset.py scope.py
         relations.py discover.py provisions.py chunking.py db.py load.py verify.py
  tests/conftest.py tests/fixtures/vbpl_{36870,47412,97615}.html tests/test_*.py
```
CLI commands (typer): `version`, `page-info PATH`, `robots-check URL…`, `sitemap`, `fetch-hf`, `crawl --scope|--id`, `rel-labels`, `discover --scope`, `parse-file PATH`, `db-upgrade`, `db-current`, `db-downgrade`, `load --scope`, `stats`, `verify`.

## 3. Conventions for the executor (paste into every batch)

- Run every docker command in **PowerShell** at `D:\projects\vn-legal-agent`. Do not use Git Bash, because Git Bash rewrites `/app/...` paths. Run `[Console]::OutputEncoding=[Text.Encoding]::UTF8` first so Vietnamese is readable.
- Create/edit files with Write/Edit (UTF-8 **without BOM**). Do not use `Set-Content`/`Out-File`.
- Do not edit `.env` or `docs/`. Do not commit. The ingest commands are allowed to write to `data/`.
- Offline commands: `docker compose run --rm --no-deps ingest …`. Tests: `docker compose run --rm --no-deps --entrypoint pytest ingest -q`.
- If an error cannot be fixed directly, stop and report it verbatim. **Do not change `LABEL_MAP`, the parser regexes or the thresholds on your own.**

---

## BATCH 1. Service skeleton + RSC decoding (offline)

**B1.1** Create `data/`. Copy the fixtures (the scratchpad may be deleted on restart, so do this right away):
```powershell
New-Item -ItemType Directory -Force D:\projects\vn-legal-agent\data, D:\projects\vn-legal-agent\services\ingest\tests\fixtures | Out-Null
$s="C:\Users\ngtuo\AppData\Local\Temp\claude\eb94db63a6ab3617\cfa7b053-4041-498a-82ab-6d2eb00bc6d8\scratchpad\survey"
$d="D:\projects\vn-legal-agent\services\ingest\tests\fixtures"
Copy-Item "$s\luat52.html" "$d\vbpl_36870.html"; Copy-Item "$s\nd126.html" "$d\vbpl_47412.html"; Copy-Item "$s\ttlt01.html" "$d\vbpl_97615.html"
```
If the source files are gone: stop and report. They can be retrieved after Batch 2 from `data/raw/vbpl/<id>.html`.

**B1.2 `requirements.txt`**:
```
typer==0.15.1
click==8.1.8
httpx==0.28.1
beautifulsoup4==4.12.3
lxml==5.3.0
pydantic-settings==2.7.0
psycopg[binary]==3.2.3
SQLAlchemy==2.0.36
alembic==1.14.0
numpy==2.1.3
pandas==2.2.3
pyarrow==18.1.0
pytest==8.3.4
```
(`click` is pinned because typer 0.15.1 breaks with click ≥ 8.2.)

**Dockerfile:**
```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
RUN useradd --create-home appuser
USER appuser
ENTRYPOINT ["python", "-m", "ingest"]
CMD ["--help"]
```
`.dockerignore`: `__pycache__/`, `*.pyc`, `.pytest_cache/`.

`pytest.ini`: `[pytest]`, `testpaths = tests`, `pythonpath = .`, `addopts = -p no:cacheprovider`.

**B1.3 `docker-compose.yml`:** add under `services:`, before `volumes:`:
```yaml
  ingest:
    build: ./services/ingest
    profiles: ["tools"]        # does not run on `docker compose up`; call it with `docker compose run --rm ingest <command>`
    env_file: .env
    environment:
      POSTGRES_HOST: postgres
      POSTGRES_PORT: 5432
      DATA_DIR: /data
    volumes:
      - ./services/ingest:/app
      - ./data:/data
    depends_on:
      postgres:
        condition: service_healthy
```
**`.env.example`:** add this block (every variable has a default in code, so `.env` does not have to change):
```
# --- Ingest (services/ingest) ---
# User-Agent when crawling vbpl.vn: describe the project, do NOT put a personal name/email
INGEST_USER_AGENT=vn-legal-agent-ingest/0.1 (du an phi thuong mai; tuan thu robots.txt)
# Minimum spacing between 2 requests to vbpl.vn (seconds, >= 2)
INGEST_MIN_DELAY_S=3
# HF dataset revision (main, or a commit sha to pin it)
HF_DATASET_REVISION=main
# Estimated token threshold for splitting an Điều by Khoản (D-05)
CHUNK_MAX_TOKENS=512
```

**B1.4 `ingest/config.py`:**
- `Settings(BaseSettings)` with `extra="ignore"`, containing these fields:
  - `postgres_host="postgres"`, `postgres_port=5432`, `postgres_user: str`, `postgres_password: SecretStr`, `postgres_db: str`
  - `data_dir: Path = Path("/data")`
  - `ingest_user_agent` (the Q9 string), `ingest_min_delay_s: float = Field(3.0, ge=2.0)`, `ingest_timeout_s=60.0`, `sitemap_cache_days=7`
  - `hf_dataset_repo="th1nhng0/vietnamese-legal-documents"`, `hf_dataset_revision="main"`
  - `chunk_max_tokens=512`
- Property `raw_vbpl_dir` = `data_dir/"raw"/"vbpl"`, `hf_dir` = `data_dir/"hf"`.
- `postgres_conninfo()` same as the api.
- `sqlalchemy_url()` returns `sqlalchemy.engine.URL.create("postgresql+psycopg", username=…, password=…get_secret_value(), host=…, port=…, database=…)`.
- `get_settings()` has `@lru_cache`.

**`ingest/textnorm.py`:**
```python
import re, unicodedata
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff"), None)
def nfc(s: str) -> str: return unicodedata.normalize("NFC", s)
def clean_text(s: str) -> str:
    """NFC, remove invisible characters, nbsp->space, collapse whitespace within each line, drop empty lines."""
    s = nfc(s).translate(_INVISIBLE).replace("\xa0", " ")
    return "\n".join(l for l in (" ".join(x.split()) for x in s.split("\n")) if l)
def one_line(s: str) -> str: return " ".join(s.split())
def compact(s: str) -> str:
    """Remove all whitespace and '|' — used to compare verbatim text (verify)."""
    return re.sub(r"[\s|]+", "", nfc(s).translate(_INVISIBLE).replace("\xa0", " "))
def slugify(s: str) -> str:
    s = unicodedata.normalize("NFD", nfc(s).replace("đ", "d").replace("Đ", "D"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
def none_if_blank(v) -> str | None:
    if v is None or (isinstance(v, float) and v != v): return None   # None/NaN
    s = nfc(str(v)).strip(); return s or None
```

**B1.5 `ingest/rsc.py` (full code):**
```python
"""Decode the React Server Components payload embedded in a vbpl.vn detail page.
Concatenate every push([1,"..."]) string -> a stream of records:
  <hexid>:<json>\n            (there may be a prefix such as HL, I before the JSON)
  <hexid>:T<hexlen>,<text>    the text is exactly <hexlen> UTF-8 BYTES long, with no trailing \n
"""
from __future__ import annotations
import json, re
from dataclasses import dataclass
from typing import Any

PUSH_RE = re.compile(r"self\.__next_f\.push\((\[.*?\])\)</script>", re.S)
JSONLD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
HEX_RE = re.compile(r"[0-9a-f]+")

class RscError(ValueError):
    """The HTML does not have an RSC payload in the expected format."""

@dataclass(frozen=True)
class FlightRow:
    kind: str   # "json" | "text"
    value: str

@dataclass
class VbplPage:
    doc: dict                 # initialDoc
    content_html: str | None  # full-text HTML (contains <p class="prov-*">)
    jsonld: dict | None       # schema.org/Legislation

def extract_flight_payload(page_html: str) -> bytes:
    parts: list[str] = []
    for m in PUSH_RE.finditer(page_html):
        try:
            arr = json.loads(m.group(1))
        except json.JSONDecodeError as exc:
            raise RscError(f"push không phải JSON hợp lệ tại vị trí {m.start()}") from exc
        if isinstance(arr, list) and len(arr) >= 2 and arr[0] == 1 and isinstance(arr[1], str):
            parts.append(arr[1])
    if not parts:
        raise RscError("Không tìm thấy self.__next_f.push([1, ...])")
    return "".join(parts).encode("utf-8")

def parse_flight_rows(payload: bytes) -> dict[str, FlightRow]:
    rows: dict[str, FlightRow] = {}
    pos, n = 0, len(payload)
    while pos < n:
        if payload[pos:pos + 1] == b"\n":
            pos += 1
            continue
        colon = payload.find(b":", pos)
        if colon < 0:
            raise RscError(f"Bản ghi thiếu ':' tại byte {pos}")
        row_id = payload[pos:colon].decode("ascii", errors="replace")
        if not HEX_RE.fullmatch(row_id):
            raise RscError(f"id bản ghi không hợp lệ {row_id!r} tại byte {pos}")
        if payload[colon + 1:colon + 2] == b"T":
            comma = payload.find(b",", colon)
            length = int(payload[colon + 2:comma], 16)
            start, end = comma + 1, comma + 1 + length
            if end > n:
                raise RscError(f"Bản ghi text {row_id} dài {length} byte vượt quá payload")
            rows[row_id] = FlightRow("text", payload[start:end].decode("utf-8"))
            pos = end
        else:
            nl = payload.find(b"\n", colon)
            end = n if nl < 0 else nl
            rows[row_id] = FlightRow("json", payload[colon + 1:end].decode("utf-8"))
            pos = end + 1
    return rows

def _loads_row(value: str) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return json.loads(re.sub(r"^[A-Z]+", "", value))   # strip a prefix such as "I[", "HL["

def _find_key(obj: Any, key: str) -> Any:
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if key in cur:
                return cur[key]
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None

def resolve_ref(value: Any, rows: dict[str, FlightRow]) -> Any:
    """'$2b' -> content of record 2b; '$$x' -> the string '$x'; anything else is kept as is."""
    if isinstance(value, str) and value.startswith("$"):
        if value.startswith("$$"):
            return value[1:]
        ref = value[1:]
        if HEX_RE.fullmatch(ref):
            row = rows.get(ref)
            if row is None:
                raise RscError(f"Không thấy bản ghi tham chiếu {value}")
            return row.value if row.kind == "text" else _loads_row(row.value)
    return value

def extract_legislation_jsonld(page_html: str) -> dict | None:
    for m in JSONLD_RE.finditer(page_html):
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("@type") == "Legislation":
            return data
    return None

def parse_vbpl_page(page_html: str) -> VbplPage:
    rows = parse_flight_rows(extract_flight_payload(page_html))
    doc = None
    for row in rows.values():
        if row.kind == "json" and '"initialDoc"' in row.value:
            doc = _find_key(_loads_row(row.value), "initialDoc")
            if isinstance(doc, dict):
                break
    if not isinstance(doc, dict):
        raise RscError("Không tìm thấy initialDoc")
    content = None
    raw = (doc.get("documentContent") or {}).get("content")
    if raw:
        content = resolve_ref(raw, rows)
        if not isinstance(content, str):
            raise RscError("documentContent.content không phải chuỗi")
    return VbplPage(doc=doc, content_html=content, jsonld=extract_legislation_jsonld(page_html))
```

**B1.6 `ingest/metadata.py`:**
- Constants:
  - `STATUS_BY_CODE={"CHL":"con_hieu_luc","HHL":"het_hieu_luc"}`
  - `STATUS_BY_NAME` (lowercase keys, NFC): còn hiệu lực, hết hiệu lực, hết hiệu lực toàn bộ, hết hiệu lực một phần, chưa có hiệu lực, ngưng hiệu lực, ngưng hiệu lực toàn bộ, ngưng hiệu lực một phần, không còn phù hợp. Corresponding values: con_hieu_luc, het_hieu_luc, het_hieu_luc, het_hieu_luc_mot_phan, chua_co_hieu_luc, ngung_hieu_luc, ngung_hieu_luc, ngung_hieu_luc_mot_phan, khong_con_phu_hop.
  - `DOC_TYPE_BY_NAME`: hiến pháp→hien_phap, bộ luật→bo_luat, luật→luat, pháp lệnh→phap_lenh, lệnh→lenh, nghị quyết→nghi_quyet, nghị quyết liên tịch→nghi_quyet_lien_tich, nghị định→nghi_dinh, quyết định→quyet_dinh, thông tư→thong_tu, thông tư liên tịch→ttlt, chỉ thị→chi_thi, văn bản hợp nhất→van_ban_hop_nhat.
  - `LEGAL_FORCE_TO_STATUS={"InForce":"con_hieu_luc","PartiallyInForce":"het_hieu_luc_mot_phan","NotInForce":"het_hieu_luc"}`.
- Functions:
  - `normalize_status(code, name) -> str`: if the code (uppercased) starts with `HHL1P` return `het_hieu_luc_mot_phan`. Otherwise look up `STATUS_BY_CODE`, then look up `STATUS_BY_NAME` by name (single spaces, lowercase, NFC). Finally return `"khac"` if there is a code or a name, otherwise `"chua_xac_dinh"`.
  - `normalize_doc_type(name)`: look up `DOC_TYPE_BY_NAME`, fall back to `slugify`.
  - `parse_iso_date(s)` = `date.fromisoformat(s[:10])` or None. `parse_iso_datetime(s)` = `datetime.fromisoformat`. `parse_vn_date("dd/mm/yyyy")` returns None on error.
- `@dataclass(frozen=True) DocMeta`: vbpl_id, so_hieu, ten, loai, loai_goc, loai_ma, co_quan_ban_hanh, ngay_ban_hanh, ngay_hieu_luc, ngay_het_hieu_luc, tinh_trang, tinh_trang_goc, tinh_trang_ten, vbpl_cap_nhat_luc, legal_force, has_clause_relation.
- `doc_meta_from_page(page)` maps: `id`, `docNum`, `title`, `docType.name/code`, `agencyName`, `issueDate`, `effFrom`, `effTo`, `effStatus.code/name`, `updatedDate`, `jsonld.legislationLegalForce`, `hasClauseRelation`. Every string goes through `none_if_blank` (already NFC).

**B1.7 `cli.py`:**
- `app = typer.Typer(no_args_is_help=True, add_completion=False)`.
- `@app.callback()` calls `logging.basicConfig(level=INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")` and lowers the `httpx` logger to WARNING.
- Command `version`.
- Command `page-info PATH`: prints each `DocMeta` field, plus the length of `content_html` and the number of occurrences of `class="prov-article"`.

`__main__.py`: `from ingest.cli import app; app(prog_name="ingest")`.

**B1.8 Tests:**
- `tests/conftest.py` has a fixture `page_html(vbpl_id)` that reads `fixtures/vbpl_<id>.html` as UTF-8.
- `tests/test_rsc.py`:
  - (a) For the 3 fixtures: `doc["id"]` is 36870/47412/97615 respectively. `docNum` = "52/2014/QH13" / "126/2014/NĐ-CP" / "01/2016/TTLT-TANDTC-VKSNDTC-BTP". `effStatus.code` = CHL / HHL1P / CHL. `content_html.count('class="prov-article"')` = 133/67/9. `jsonld["legislationLegalForce"]` = InForce/PartiallyInForce/InForce.
  - (b) A synthetic text with Vietnamese letters and `\n`, `n=len(text.encode())`. Build `flight = f'0:["$","div",null,{{}}]\n2b:T{n:x},{text}d:{{"initialDoc":{{"id":"1","documentContent":{{"content":"$2b"}}}}}}\n'`. Split into 2 push tags at byte 40 (use `json.dumps([1, part], ensure_ascii=False)`), and add one `push([2,null])` tag. Check `content_html == text`.
  - (c) HTML without initialDoc raises `RscError`.
  - (d) `resolve_ref("$$abc", {}) == "$abc"`.
- `tests/test_metadata.py`:
  - Luật 52: `loai=="luat"`, `ngay_hieu_luc==date(2015,1,1)`, `tinh_trang=="con_hieu_luc"`.
  - NĐ 126: `het_hieu_luc_mot_phan`. TTLT: `loai=="ttlt"`.
  - `normalize_status("HHL1P3",None)` and `normalize_status(None,"Hết hiệu lực toàn bộ")`; `(None,None)` gives `chua_xac_dinh`.

**Done when:**
```powershell
docker compose build ingest                                                  # succeeds
docker compose run --rm --no-deps ingest --help                              # lists version, page-info
docker compose run --rm --no-deps ingest page-info tests/fixtures/vbpl_36870.html   # so_hieu: 52/2014/QH13 ... prov-article: 133
docker compose run --rm --no-deps --entrypoint pytest ingest -q              # 0 failed
docker compose up -d; docker compose ps                                      # NO ingest container
```

---

## BATCH 2. Polite HTTP, sitemap, crawl, HF dataset, scope (needs network)

**`ingest/http.py`:**
```python
VBPL_HOST = "vbpl.vn"
ALLOWED_PATH_PREFIXES = ("/van-ban/chi-tiet/", "/sitemap.xml", "/sitemap/", "/robots.txt")
FORBIDDEN_PATH_PREFIXES = ("/api/", "/Pages/")   # D-11; Python's robotparser matches the FIRST rule so this must be hard-blocked
RETRY_STATUS = {429, 500, 502, 503, 504}

class ForbiddenUrlError(RuntimeError): ...

def check_url_allowed(url: str) -> None:
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname != VBPL_HOST:
        raise ForbiddenUrlError(f"Chỉ được truy cập https://{VBPL_HOST}: {url}")
    if p.path.startswith(FORBIDDEN_PATH_PREFIXES):
        raise ForbiddenUrlError(f"Đường dẫn bị cấm (D-11): {url}")
    if not p.path.startswith(ALLOWED_PATH_PREFIXES):
        raise ForbiddenUrlError(f"Đường dẫn ngoài danh sách cho phép: {url}")

class RateLimiter:
    def __init__(self, min_delay: float, clock=time.monotonic, sleep=time.sleep):
        self.min_delay, self._clock, self._sleep, self._last = min_delay, clock, sleep, None
    def wait(self) -> None:
        if self._last is not None:
            remaining = self.min_delay - (self._clock() - self._last)
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._clock()

class VbplClient:   # context manager
    def __init__(self, settings, transport=None):
        self._ua = settings.ingest_user_agent
        self._limiter = RateLimiter(settings.ingest_min_delay_s)
        self._client = httpx.Client(headers={"User-Agent": self._ua, "Accept-Language": "vi"},
                                    timeout=settings.ingest_timeout_s, follow_redirects=True, transport=transport)
        self._robots = None
        self._robots_cache = settings.raw_vbpl_dir / "robots.txt"
    def robots(self) -> RobotFileParser:
        # first time: _request("https://vbpl.vn/robots.txt"), save to _robots_cache,
        # rp.parse(text.splitlines()); if rp.crawl_delay(ua) has a value then min_delay = max(min_delay, that value)
        ...
    def is_allowed(self, url) -> bool:   # check_url_allowed (catching the error) and robots().can_fetch
        ...
    def get(self, url) -> httpx.Response:
        check_url_allowed(url)
        if not self.robots().can_fetch(self._ua, url):
            raise ForbiddenUrlError(f"robots.txt không cho phép: {url}")
        return self._request(url)
    def _request(self, url):
        # at most 3 attempts: limiter.wait(); client.get
        # httpx.TransportError -> wait 10*attempt then retry (raise on the 3rd attempt)
        # log "GET url -> status (bytes, seconds)"; call check_url_allowed(str(resp.url)) after a redirect
        # status in RETRY_STATUS and not yet the 3rd attempt -> wait Retry-After (if numeric) or 15*attempt, then retry
        # otherwise -> return resp
        ...
```

**`ingest/sitemap.py`:**
- Constants: `SITEMAP_INDEX_URL="https://vbpl.vn/sitemap.xml"`, `CENTRAL_SITEMAP_NUMBERS=range(1,13)` (data-sources §1.1), `LOC_RE=re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")`, `DETAIL_PREFIX="https://vbpl.vn/van-ban/chi-tiet/"`.
- `vbpl_id_from_url(u) = u.rstrip("/").rsplit("--",1)[-1]`.
- `_cached_get(client, url, path, max_age_days, refresh)`: use the cache file if it is still fresh by mtime, otherwise download and write the bytes.
- `build_id_to_url(client, settings, refresh=False) -> dict`: read the index, take `/sitemap/(\d+)\.xml` with numbers 1–12, collect the `<loc>` entries with the detail prefix. Write `data/raw/vbpl/sitemap/id_to_url.json`.
- `load_id_to_url(settings)`: read the JSON file. If the file is missing, report the error "run `ingest sitemap` first".

**`ingest/crawl.py`:**
- `class CrawlError(RuntimeError)`. `raw_path_for(settings, id) = raw_vbpl_dir/f"{id}.html"`.
- `crawl_document(client, settings, vbpl_id, url, force=False) -> Path`:
  - Check that the id matches `[0-9A-Za-z-]+`.
  - If the cache exists and not `force`, log "đã có cache" and return the path.
  - Call `client.get`; any status other than 200 raises `CrawlError`.
  - If `"initialDoc" not in body.decode("utf-8", "replace")` then write `<id>.invalid.html` and raise `CrawlError("… có thể bị chặn bot")`.
  - Atomic write: write `.html.part` then `replace`.
  - Write `<id>.meta.json` containing `{vbpl_id,url,final_url,fetched_at(UTC ISO),status,bytes,sha256,user_agent}`.

**`ingest/hf_dataset.py`:**
- `download_hf(settings, force=False) -> dict` for `("relationships","metadata")`:
  - URL `https://huggingface.co/datasets/{repo}/resolve/{rev}/data/{name}.parquet`.
  - Use `httpx.Client(UA, timeout=300, follow_redirects=True).stream`, write `.part` along with sha256, then rename.
  - Get the commit with `next((r.headers.get("x-repo-commit") for r in [*resp.history, resp] if r.headers.get("x-repo-commit")), None)`.
  - Write `data/hf/manifest.json` (url, revision, x_repo_commit, sha256, bytes, downloaded_at).
- `load_relationships(settings)` = `pd.read_parquet(..., columns=["doc_id","other_doc_id","relationship"]).astype(str)`.
- `load_metadata(settings)`: read the columns id, so_ky_hieu, title, loai_van_ban, ngay_ban_hanh, ngay_co_hieu_luc, ngay_het_hieu_luc, co_quan_ban_hanh, tinh_trang_hieu_luc; `id` is cast to str.
- `load_manifest`.

**`scope/hngd.toml`** (write as UTF-8 without BOM; the loader reads with `utf-8-sig` to be safe):
```toml
ma = "hngd"
ten = "Hôn nhân và gia đình"
linh_vuc = "hon_nhan_gia_dinh"
# Keywords in the sitemap URL slug to detect documents newer than the dataset snapshot
tu_khoa_slug = ["hon-nhan-va-gia-dinh", "ho-tich", "mang-thai-ho", "ho-tro-sinh-san", "ket-hon", "ly-hon"]

[[van_ban]]
vbpl_id = "36870"
so_hieu = "52/2014/QH13"
vai_tro = "luat_goc"
ten_ngan = "Luật Hôn nhân và gia đình 2014"

[[van_ban]]
vbpl_id = "47412"
so_hieu = "126/2014/NĐ-CP"
vai_tro = "huong_dan"
ten_ngan = "Nghị định 126/2014/NĐ-CP"
da_xac_minh_dieu = false   # true after the project owner verifies all affected Điều

[[van_ban]]
vbpl_id = "97615"
so_hieu = "01/2016/TTLT-TANDTC-VKSNDTC-BTP"
vai_tro = "huong_dan"
ten_ngan = "Thông tư liên tịch 01/2016/TTLT-TANDTC-VKSNDTC-BTP"

[[van_ban]]
vbpl_id = "179714"
so_hieu = "207/2025/NĐ-CP"
vai_tro = "huong_dan"
ten_ngan = "Nghị định 207/2025/NĐ-CP"

[[van_ban]]
vbpl_id = "92897"
so_hieu = "123/2015/NĐ-CP"
vai_tro = "lien_quan"
ten_ngan = "Nghị định 123/2015/NĐ-CP"
da_xac_minh_dieu = false

# Article-level effects — ONLY the project owner fills these in after manual verification (P1.2). Template (NOT real data):
# [[tac_dong_dieu]]
# van_ban_bi_tac_dong = "47412"
# van_ban_tac_dong = "<vbpl_id>"
# loai_quan_he = "bai_bo"          # one value in EFFECT_TYPES
# dieu = ["<Điều number>"]
# trang_thai_dieu = "het_hieu_luc" # het_hieu_luc | da_sua_doi | ngung_hieu_luc
# ghi_chu = "Verified the Lược đồ (relationship diagram) tab on date ..."
```

**`ingest/scope.py`:**
- Frozen dataclasses:
  - `ScopeDoc(vbpl_id, so_hieu, vai_tro, ten_ngan=None, url=None, da_xac_minh_dieu=False, ghi_chu="")`
  - `ArticleEffect(van_ban_bi_tac_dong, van_ban_tac_dong, loai_quan_he, dieu: tuple[str,...], trang_thai_dieu, ghi_chu="")`
  - `Scope(ma, ten, linh_vuc, tu_khoa_slug, van_ban, tac_dong_dieu)` has an `ids` property.
- `load_scope(name, scope_dir=<scope directory>)`:
  - Read with `tomllib.loads(path.read_text("utf-8-sig"))`.
  - Validate: vbpl_id not duplicated; `van_ban_bi_tac_dong` must belong to ids; `trang_thai_dieu` in {het_hieu_luc, da_sua_doi, ngung_hieu_luc}.
  - Check that `loai_quan_he` is in `EFFECT_TYPES` in Batch 3A (relations.py only exists then; before that it only needs to be non-empty).

**CLI:**
- `robots-check URL…` prints `ALLOW`/`DENY` for each URL.
- `sitemap [--refresh] [--scope hngd]` prints the total URL count and the URL of each document in the scope.
- `fetch-hf [--force]` prints the manifest.
- `crawl [--scope S] [--id X]… [--force]`: the URL comes from the TOML `url`, otherwise from `id_to_url`. Prints `[OK]`/`[THIẾU URL]`/`[LỖI]`. Exit 1 if there is an error.

**Tests** (`test_http.py`, `test_scope.py`, no network):
- `check_url_allowed` lets through: a detail URL, `/sitemap.xml`, `/sitemap/1.xml`, `/robots.txt`.
- Blocks: `https://vbpl.vn/api/x`, `https://vbpl-bientap-gateway.moj.gov.vn/api/x`, `http://vbpl.vn/van-ban/chi-tiet/x--1`, `https://vbpl.vn/van-ban/trung-uong`, `https://phapdien.moj.gov.vn/`, `https://thuvienphapluat.vn/x`.
- `RateLimiter` with a fake clock: wait, +1s, wait gives `sleeps==[≈2.0]` (min 3), then +5s, wait does not sleep any more.
- `Settings(postgres_user="u",postgres_password="p",postgres_db="d",ingest_min_delay_s=1)` raises `ValidationError`.
- `load_scope("hngd")` has all 5 ids.

**Done when:**
```powershell
docker compose run --rm --no-deps ingest robots-check "https://vbpl.vn/van-ban/chi-tiet/luat-hon-nhan-va-gia-dinh-so-52-2014-qh13--36870" "https://vbpl.vn/api/abc" "https://vbpl-bientap-gateway.moj.gov.vn/api"
#   -> ALLOW, DENY, DENY
docker compose run --rm --no-deps ingest fetch-hf          # relationships ~9.4MB, metadata ~15MB; manifest has x_repo_commit
docker compose run --rm --no-deps ingest sitemap           # >= 55000 URLs; all 5 ids in scope present
docker compose run --rm --no-deps ingest crawl --id 36870 --id 47412   # 2 html files + meta.json; gap between GET log lines >= 3s
docker compose run --rm --no-deps ingest crawl --id 36870              # "đã có cache", no GET log
docker compose run --rm --no-deps ingest page-info /data/raw/vbpl/36870.html   # prov-article: 133
docker compose run --rm --no-deps --entrypoint pytest ingest -q
```
**Stop and report immediately** if the returned page has no `initialDoc` (it may be bot-blocked), so the project owner can decide per Q9.

---

## BATCH 3A. Relationship normalization + label check (CHECKPOINT)

**`ingest/relations.py`:**
```python
# original label -> (normalized type, whether the ACTING document is "doc" (=doc_id) or "other" (=other_doc_id))
# Convention: nguon = acting/newer document (amends, guides, is the basis INTO…), dich = the affected document.
# [XN] confirmed with a real example; [VD] inferred from an example; [GT] hypothesis — check with `ingest rel-labels`.
LABEL_MAP: dict[str, tuple[str, str]] = {
    "Thay thế": ("thay_the", "doc"),                                        # [XN] 36870 -> 6117
    "Quy định chi tiết, hướng dẫn thi hành": ("huong_dan", "doc"),          # [XN] 47412 -> 36870
    "Văn bản HD, QĐ chi tiết": ("huong_dan", "other"),                      # [XN] 36870 -> 47412
    "Văn bản quy định hết hiệu lực 1 phần": ("het_hieu_luc_mot_phan", "other"),  # [XN] 47412 -> 92897
    "Văn bản bổ sung": ("bo_sung", "other"),                                # [VD] 47412 -> 92897
    "Bãi bỏ": ("bai_bo", "doc"),                                            # [VD] 47412 -> 23101
    "Sửa đổi, bổ sung": ("sua_doi_bo_sung", "doc"),                         # [GT]
    "Văn bản sửa đổi": ("sua_doi", "other"),                                # [GT]
    "Văn bản được sửa đổi": ("sua_doi", "doc"),                             # [GT]
    "Văn bản được bổ sung": ("bo_sung", "doc"),                             # [GT]
    "Văn bản hết hiệu lực": ("het_hieu_luc", "doc"),                        # [GT]
    "Văn bản quy định hết hiệu lực": ("het_hieu_luc", "other"),             # [GT]
    "Văn bản bị hết hiệu lực 1 phần": ("het_hieu_luc_mot_phan", "doc"),     # [GT]
    "Văn bản được HD, QĐ chi tiết": ("huong_dan", "doc"),                   # [GT]
    "Hướng dẫn áp dụng": ("huong_dan_ap_dung", "doc"),                      # [GT]
    "Giải thích": ("giai_thich", "doc"),                                    # [GT]
    "Căn cứ": ("can_cu", "doc"),                                            # [GT] direction uncertain
    "Văn bản căn cứ": ("can_cu", "doc"),                                    # [GT] direction uncertain
    "Dẫn chiếu": ("dan_chieu", "doc"),                                      # [GT]
    "Văn bản dẫn chiếu": ("dan_chieu", "other"),                            # [GT] direction uncertain
    "Hợp nhất": ("hop_nhat", "doc"),                                        # [GT] direction uncertain
    "Đính chính": ("dinh_chinh", "doc"),                                    # [GT]
    "Tạm ngưng hiệu lực": ("tam_ngung", "doc"),                             # [GT]
    "Đình chỉ thi hành": ("dinh_chi", "doc"),                               # [GT]
    "Văn bản liên quan khác": ("lien_quan", "doc"),                         # undirected
    "Bản dịch": ("ban_dich", "doc"),                                        # undirected
}
EFFECT_TYPES = frozenset({"sua_doi", "bo_sung", "sua_doi_bo_sung", "thay_the", "bai_bo", "het_hieu_luc",
                          "het_hieu_luc_mot_phan", "dinh_chinh", "tam_ngung", "dinh_chi"})
GUIDANCE_TYPES = frozenset({"huong_dan", "huong_dan_ap_dung", "giai_thich"})
UNDIRECTED_TYPES = frozenset({"lien_quan", "ban_dich", "khac"})
KEEP_EXTERNAL_TYPES = EFFECT_TYPES | GUIDANCE_TYPES | {"hop_nhat"}

def normalize_label(label) -> str: return " ".join(nfc(str(label)).split())

@dataclass(frozen=True)
class Edge:
    nguon: str; dich: str; loai: str; nhan_goc: str

def normalize_edge(doc_id, other_doc_id, label) -> Edge:
    lab = normalize_label(label)
    loai, actor = LABEL_MAP.get(lab, ("khac", "doc"))
    return Edge(str(doc_id), str(other_doc_id), loai, lab) if actor == "doc" else Edge(str(other_doc_id), str(doc_id), loai, lab)

def edges_touching(rels: pd.DataFrame, ids) -> list[Edge]:
    ids = set(ids)
    sub = rels[rels["doc_id"].isin(ids) | rels["other_doc_id"].isin(ids)]
    return [normalize_edge(a, b, l) for a, b, l in sub[["doc_id", "other_doc_id", "relationship"]].itertuples(index=False, name=None) if a != b]

def collapse(edges) -> dict[tuple[str, str, str], list[str]]:
    g = defaultdict(set)
    for e in edges: g[(e.nguon, e.dich, e.loai)].add(e.nhan_goc)
    return {k: sorted(v) for k, v in g.items()}
```

**`label_report(rels, meta) -> pd.DataFrame`:**
- Get the issue dates of doc and other: use `pd.to_datetime(meta.ngay_ban_hanh, format="%d/%m/%Y", errors="coerce")`, mapped by id (after drop_duplicates on id).
- Group by normalized label, compute: `n`, `doc_moi_hon` (doc newer), `doc_cu_hon` (doc older), `pct = moi/(moi+cu)`.
- Verdict:
  - Not in the map: "CHƯA ÁNH XẠ".
  - Undirected type: "vô hướng".
  - Direction "doc": `pct ≥ 0.7` is OK, `≤ 0.3` is "NGƯỢC?". For direction "other" it is the reverse.
  - In between: "KHÔNG RÕ".

The `rel-labels` command prints the table above, plus the top-30 values of `tinh_trang_hieu_luc` and `loai_van_ban` from the metadata (to check `STATUS_BY_NAME`/`DOC_TYPE_BY_NAME`).

**Test `test_relations.py`:** the 4 [XN] examples give the correct (nguon, dich, loai). `collapse` merges the 2 directions of the 36870/47412 pair into 1 key `("47412","36870","huong_dan")` with 2 labels. An unknown label gives `khac`.

**Done when:** pytest passes. `docker compose run --rm --no-deps ingest rel-labels` runs to completion.
**CHECKPOINT:** the executor pastes the `rel-labels` output verbatim into the report and then **stops**. The architect or project owner fixes `LABEL_MAP` (the NGƯỢC?/KHÔNG RÕ/CHƯA ÁNH XẠ rows) before moving on to Batch 3B.

---

## BATCH 3B. `discover`: the automatic part of P1.2

**`ingest/discover.py`:**
```python
def find_effect_candidates(rels, seeds: set[str], max_depth: int = 2) -> dict[str, tuple[int, list[Edge]]]:
    found: dict[str, tuple[int, list[Edge]]] = {}
    frontier = set(seeds)
    for depth in range(1, max_depth + 1):
        new: set[str] = set()
        for e in edges_touching(rels, frontier):
            if e.dich in frontier and e.loai in EFFECT_TYPES and e.nguon not in seeds:
                if e.nguon not in found:
                    found[e.nguon] = (depth, []); new.add(e.nguon)
                if e not in found[e.nguon][1]:
                    found[e.nguon][1].append(e)
        frontier = new
        if not frontier: break
    return found

def find_guidance_candidates(rels, seeds, exclude) -> dict[str, list[Edge]]:
    out: dict[str, list[Edge]] = {}
    for e in edges_touching(rels, seeds):
        if e.dich in seeds and e.loai in GUIDANCE_TYPES and e.nguon not in seeds and e.nguon not in exclude:
            out.setdefault(e.nguon, []).append(e)
    return out

def new_docs_in_sitemap(id_to_url, meta_ids: set[str], keywords) -> list[tuple[str, str]]:
    return sorted((i, u) for i, u in id_to_url.items()
                  if i not in meta_ids and any(k in u.rsplit("/", 1)[-1] for k in keywords))

EFFECT_VERB_RE = re.compile(r"(sửa đổi|bổ sung|bãi bỏ|thay thế|hết hiệu lực|thay cụm từ)", re.I)
ARTICLE_REF_RE = re.compile(r"(?:(?:điểm\s+[a-zđ]\s+)?khoản\s+\d+[a-zđ]?\s+)?Điều\s+\d+[a-zđ]?", re.I)
def effect_hints(actor_content_html: str, target_so_hieu: str, window: int = 40) -> list[str]:
    """Hints (NOT conclusions): paragraphs of the acting document that mention the number of the affected document,
    plus up to `window` following paragraphs that have an effect verb + 'Điều N'. Stop at the 'Điều N.' heading of the acting document itself."""
    paras = [" ".join(p.get_text(" ").split()) for p in BeautifulSoup(actor_content_html, "lxml").find_all("p")]
    out, i = [], 0
    while i < len(paras):
        if target_so_hieu in paras[i]:
            out.append(paras[i])
            for p in paras[i + 1:i + 1 + window]:
                if re.match(r"^Điều\s+\d+[a-zđ]?\.", p): break
                if EFFECT_VERB_RE.search(p) and ARTICLE_REF_RE.search(p): out.append("  " + p)
        i += 1
    return out[:80]
```

**`PageCheck` (dataclass)** contains: vbpl_id, url, da_tai, loi, so_hieu, ten, loai_goc, eff_code, eff_name, tinh_trang, ngay_hieu_luc, ngay_het_hieu_luc, legal_force, khop_legal_force, has_clause_relation, hf_so_hieu, hf_ten, hf_tinh_trang, khop_hf.

**`check_page(client, settings, vbpl_id, url, meta, fetch)`:**
- Fill the hf_* part from the metadata (via `none_if_blank`, `normalize_status(None, …)`).
- If there is no url, set `loi="Không có trong sitemap trung ương"`.
- If there is no cache and `fetch=False`, set `loi`.
- Otherwise: `crawl_document`, then `parse_vbpl_page` and `doc_meta_from_page`.
- Catch `CrawlError`, `ForbiddenUrlError`, `RscError`, `httpx.HTTPError` and record them in `loi`.
- `khop_hf = hf_tinh_trang == tinh_trang`. `khop_legal_force = LEGAL_FORCE_TO_STATUS.get(lf) == tinh_trang`.

**Suggestion for each effect candidate** (by the status on the page):
- `con_hieu_luc`/`het_hieu_luc_mot_phan`: "Đề xuất đưa vào".
- `chua_co_hieu_luc`: "Đề xuất (chưa có hiệu lực, ghi ngày)".
- `het_hieu_luc`: "Không đưa (đã hết hiệu lực)".
- Other: "Cần xem tay".

Guiding documents always get "Chủ dự án quyết".

**`run_discover(scope, settings, depth=2, max_fetch=60, fetch=True) -> Path`:**
- Check pages for the in-scope documents, then the effect candidates, then the guidance candidates. Candidates beyond `max_fetch` get `loi="bỏ qua do --max-fetch"`.
- For each pair (effect candidate, in-scope document) that was downloaded: run `effect_hints(content, so_hieu of the affected document)`.
- Write `data/discover/<ma>-<YYYYmmdd-HHMMSS>.json` (`json.dumps(default=str, ensure_ascii=False, indent=2)`) and `.md` with these sections:
  1. In-scope documents: vbpl_id | số hiệu (page) | title | effStatus code/name | effective from–to | legalForce | dataset status | match? | hasClauseRelation | URL | **Manual verification (blank)**.
  2. Acting documents (depth, relationship with original label → target, page status, suggestion).
  3. Guiding documents.
  4. Effects caused by in-scope documents (EFFECT edges whose nguon is in scope).
  5. Edge counts by type for each in-scope document.
  6. Unmapped labels.
  7. New documents on the sitemap after the dataset snapshot, matching the keywords.
  8. Article-level hints (effect_hints), with the note "only hints, the source text must be read".
  9. Header recording the HF manifest (commit, download date) and the CC BY 4.0 attribution.

CLI: `discover --scope hngd [--depth 2] [--max-fetch 60] [--no-fetch]`, prints the path of the `.md` file.

**Test `test_discover.py`** (hand-built DataFrame, only [XN] labels):
- `[("47412","92897","Văn bản quy định hết hiệu lực 1 phần"), ("92897","A1","Văn bản quy định hết hiệu lực 1 phần"), ("36870","47412","Văn bản HD, QĐ chi tiết"), ("X9","36870","Căn cứ")]`, seeds `{36870,47412}` give `found["92897"][0]==1`, `found["A1"][0]==2`, and X9 is not in found.
- `find_guidance_candidates(rels, {"36870"}, set())` contains "47412".
- `new_docs_in_sitemap` with a small map.
- `effect_hints` on hand-built HTML: "Sửa đổi, bổ sung một số điều của Nghị định số 126/2014/NĐ-CP như sau:" + "1. Sửa đổi khoản 2 Điều 5 như sau:" gives 2 lines.

**Done when:** pytest passes. `discover --scope hngd` produces the `.md`/`.json`. Section 1 has all 5 documents with effStatus taken from the page. The executor sends the file path and **stops**: hand over to the project owner for manual verification (§5).

---

## BATCH 4. prov-\* parser + chunks (P1.5, offline; can be done in parallel with Batch 2–3)

**`ingest/provisions.py` (full code, logic already run on real data):**
```python
"""Split the vbpl.vn full text (<p class="prov-*">) into Chương/Mục/Điều/Khoản/Điểm.
- Before the first Điều: preamble. After the last prov-* paragraph: signature/recipients (stored in trailer, not in an Điều).
- The prov-* class is the main signal; regexes on the text catch class assignment errors.
- A paragraph inside quotation marks “...” (quoted by an amending document) is always content, it never creates a new Điều/Khoản.
- The id of <p> is NOT unique -> stored for reference only.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from bs4 import BeautifulSoup, Tag
from .textnorm import clean_text, one_line

PROV_PREFIX = "prov-"
_F = re.S | re.I
ARTICLE_RE = re.compile(r"^Điều\s+(\d+[a-zđ]?)\s*[.:]\s*(.*)$", _F)
ARTICLE_LOOSE_RE = re.compile(r"^Điều\s+(\d+[a-zđ]?)\b[\s.:]*(.*)$", _F)
CLAUSE_RE = re.compile(r"^(\d+[a-zđ]?)\.(?:\s+(.*))?$", re.S)
ITEM_RE = re.compile(r"^([a-zđ]\d*)\)(?:\s*(.*))?$", re.S)
PART_RE = re.compile(r"^Phần\s+(thứ\s+\S+|[IVXLCDM]+|\d+)\b\.?\s*(.*)$", _F)
CHAPTER_RE = re.compile(r"^Chương\s+([IVXLCDM]+|\d+)\b\.?\s*(.*)$", _F)
SECTION_RE = re.compile(r"^Mục\s+(\d+|[IVXLCDM]+)\b\.?\s*(.*)$", _F)
REPEALED_RE = re.compile(r"\(\s*(?:đã\s+)?(?:được\s+|bị\s+)?(?:bãi\s+bỏ|hết\s+hiệu\s+lực)\s*\)", re.I)
LEFT_QUOTE, RIGHT_QUOTE = "“", "”"
QUOTE_OPENERS = (LEFT_QUOTE, '"', "‘", "'", "„")
ITEM_LETTERS = "abcdđeghiklmnopqrstuvxy"

@dataclass
class Block:
    kind: str            # "p" | "table"
    cls: str | None
    prov_id: str | None
    text: str            # already clean_text; table: one row per line, cells joined with " | "

@dataclass
class Item:
    so: str
    text: str
    prov_id: str | None = None

@dataclass
class Clause:
    so: str
    prov_id: str | None
    lines: list[str] = field(default_factory=list)   # the first line is "1. ..."
    items: list[Item] = field(default_factory=list)
    @property
    def text(self) -> str: return "\n".join(self.lines)

@dataclass
class Article:
    dieu_so: str
    heading: str          # verbatim heading line, e.g. "Điều 8. Điều kiện kết hôn"
    tieu_de: str
    prov_id: str | None
    thu_tu: int
    phan: str | None = None
    chuong: str | None = None
    muc: str | None = None
    intro: list[str] = field(default_factory=list)
    clauses: list[Clause] = field(default_factory=list)
    lan_xuat_hien: int = 1
    co_bang: bool = False
    bi_bai_bo_trong_van_ban: bool = False
    @property
    def body_lines(self) -> list[str]:
        return [*self.intro, *(l for c in self.clauses for l in c.lines)]
    @property
    def text(self) -> str: return "\n".join([self.heading, *self.body_lines])

@dataclass
class ParsedDocument:
    preamble: list[str]
    articles: list[Article]
    warnings: list[str]
    trailer: list[str] = field(default_factory=list)

class _Heading:
    def __init__(self, label: str, title: str) -> None: self.label, self.title = label, title
    def append(self, more: str) -> None: self.title = f"{self.title} {one_line(more)}".strip()
    def render(self) -> str: return f"{self.label}. {self.title}" if self.title else self.label

def _is_prov(c) -> bool: return bool(c) and c.startswith(PROV_PREFIX)

def _prov_class(el: Tag) -> str | None:
    return next((c for c in (el.get("class") or []) if c.startswith(PROV_PREFIX)), None)

def _element_text(el: Tag) -> str:
    for br in el.find_all("br"):
        br.replace_with("\n")
    return clean_text(el.get_text())

def _table_text(table: Tag) -> str:
    lines = []
    for tr in table.find_all("tr"):
        cells = [one_line(_element_text(td)) for td in tr.find_all(["td", "th"], recursive=False)]
        cells = [c for c in cells if c]
        if cells: lines.append(" | ".join(cells))
    return "\n".join(lines)

def extract_blocks(content_html: str) -> tuple[list[Block], int]:
    """(blocks in document order, number of prov-* elements with text in the HTML)."""
    soup = BeautifulSoup(content_html, "lxml")
    prov_total = sum(1 for el in soup.find_all(class_=_is_prov) if el.get_text(strip=True))
    blocks: list[Block] = []
    opaque: set[int] = set()
    for el in soup.find_all(["p", "table"]):
        outer = el.find_parents("table")
        if el.name == "table":
            if outer: continue                                   # nested table: already merged into the outer table
            if el.find(class_=_is_prov) is not None: continue    # table containing prov-*: handle each <p> inside
            opaque.add(id(el))
            text = _table_text(el)
            if text: blocks.append(Block("table", None, None, text))
            continue
        if outer and id(outer[-1]) in opaque: continue
        text = _element_text(el)
        if text: blocks.append(Block("p", _prov_class(el), el.get("id"), text))
    return blocks, prov_total

def _num(so: str) -> int:
    m = re.match(r"\d+", so); return int(m.group()) if m else -1

def _is_next_clause(a: Article, so: str) -> bool:
    return _num(so) == (1 if not a.clauses else _num(a.clauses[-1].so) + 1)

def _is_next_item(last: str | None, letter: str) -> bool:
    if letter not in ITEM_LETTERS: return False
    if last is None: return letter == "a"
    i = ITEM_LETTERS.find(last)
    return 0 <= i < len(ITEM_LETTERS) - 1 and ITEM_LETTERS[i + 1] == letter

def _classify(cls, text, quoted, cur, prev_kind, last_item) -> tuple[str, str | None]:
    if quoted: return "content", None
    first = text.split("\n", 1)[0]
    if cls == "prov-part" or (PART_RE.match(text) and (cls in ("prov-chapter", "prov-section") or first.isupper())):
        return "part", None
    if cls == "prov-chapter": return ("chapter", None) if CHAPTER_RE.match(text) else ("heading_cont", None)
    if cls == "prov-section": return ("section", None) if SECTION_RE.match(text) else ("heading_cont", None)
    m = CHAPTER_RE.match(text)
    if m and cls in (None, "prov-content") and (not m.group(2) or m.group(2).isupper()):
        return "chapter", f"đoạn class={cls} '{text[:30]}' được nhận là Chương"
    m = SECTION_RE.match(text)
    if m and cls in (None, "prov-content") and (not m.group(2) or m.group(2).isupper()):
        return "section", f"đoạn class={cls} '{text[:30]}' được nhận là Mục"
    if ARTICLE_RE.match(text):
        return "article", None if cls == "prov-article" else f"đoạn class={cls} '{text[:30]}' được nhận là Điều"
    if cls == "prov-article":
        if ARTICLE_LOOSE_RE.match(text): return "article", None
        if prev_kind == "article": return "article_title_cont", None
        return "content", f"prov-article không có dạng 'Điều N' '{text[:30]}', coi là nội dung"
    m = CLAUSE_RE.match(text)
    if m:
        if cls == "prov-clause": return "clause", None
        if cur is not None and _is_next_clause(cur, m.group(1)):
            return "clause", f"đoạn class={cls} '{text[:30]}' được nhận là Khoản"
    m = ITEM_RE.match(text)
    if m:
        if cls == "prov-item": return "item", None
        if cur is not None and _is_next_item(last_item, m.group(1)):
            return "item", f"đoạn class={cls} '{text[:30]}' được nhận là Điểm"
    if cls in ("prov-clause", "prov-item"):
        return "content", f"{cls} không đánh số '{text[:30]}', coi là nội dung"
    return "content", None

def build_document(blocks: list[Block]) -> ParsedDocument:
    warnings: list[str] = []
    prov_idx = [i for i, b in enumerate(blocks) if b.cls]
    if not prov_idx:
        return ParsedDocument([b.text for b in blocks], [], ["Không có đoạn prov-* nào: vbpl.vn chưa tách cấu trúc văn bản này"])
    last_prov = prov_idx[-1]
    preamble: list[str] = []
    articles: list[Article] = []
    headings: dict[str, _Heading | None] = {"part": None, "chapter": None, "section": None}
    cur: Article | None = None
    prev_kind: str | None = None
    last_item: str | None = None
    quote_depth = 0
    seen: dict[str, int] = {}

    def append_body(t: str) -> None:
        if cur is None: preamble.append(t)
        elif cur.clauses: cur.clauses[-1].lines.append(t)
        else: cur.intro.append(t)

    def render(key: str) -> str | None:
        h = headings[key]; return h.render() if h else None

    for i, b in enumerate(blocks[:last_prov + 1]):
        text = b.text
        if b.kind == "table":
            if cur is not None: cur.co_bang = True
            append_body(text); prev_kind = "body"; continue
        quoted = quote_depth > 0 or text.startswith(QUOTE_OPENERS)
        quote_depth = max(0, quote_depth + text.count(LEFT_QUOTE) - text.count(RIGHT_QUOTE))
        kind, warn = _classify(b.cls, text, quoted, cur, prev_kind, last_item)
        if warn: warnings.append(f"khối {i}: {warn}")

        if kind in ("part", "chapter", "section"):
            m = {"part": PART_RE, "chapter": CHAPTER_RE, "section": SECTION_RE}[kind].match(text)
            headings[kind] = (_Heading(one_line(text[:m.start(2)]).rstrip(" ."), one_line(m.group(2)))
                              if m else _Heading(one_line(text), ""))
            if kind == "part": headings["chapter"] = headings["section"] = None
            elif kind == "chapter": headings["section"] = None
            prev_kind = kind
        elif kind == "heading_cont":
            target = headings.get(prev_kind) if prev_kind in headings else None
            if target is None:
                warnings.append(f"khối {i}: đoạn tiêu đề lạc chỗ '{text[:30]}', coi là nội dung")
                append_body(text); prev_kind = "body"
            else:
                target.append(text)
        elif kind == "article":
            m = ARTICLE_RE.match(text) or ARTICLE_LOOSE_RE.match(text)
            so = m.group(1).lower()
            seen[so] = seen.get(so, 0) + 1
            if seen[so] > 1: warnings.append(f"khối {i}: Điều {so} xuất hiện lần thứ {seen[so]}")
            cur = Article(dieu_so=so, heading=one_line(text), tieu_de=one_line(m.group(2)), prov_id=b.prov_id,
                          thu_tu=len(articles) + 1, phan=render("part"), chuong=render("chapter"), muc=render("section"),
                          lan_xuat_hien=seen[so], bi_bai_bo_trong_van_ban=bool(REPEALED_RE.search(text)))
            articles.append(cur); prev_kind = "article"; last_item = None
        elif kind == "article_title_cont":
            cur.heading = f"{cur.heading} {one_line(text)}"
            cur.tieu_de = f"{cur.tieu_de} {one_line(text)}".strip()
            if REPEALED_RE.search(text): cur.bi_bai_bo_trong_van_ban = True
        elif kind == "clause":
            if cur is None:
                warnings.append(f"khối {i}: Khoản trước Điều đầu tiên"); preamble.append(text)
            else:
                cur.clauses.append(Clause(so=CLAUSE_RE.match(text).group(1).lower(), prov_id=b.prov_id, lines=[text]))
            prev_kind = "body"; last_item = None
        elif kind == "item":
            letter = ITEM_RE.match(text).group(1)
            if cur is not None and cur.clauses:
                cur.clauses[-1].items.append(Item(letter, text, b.prov_id))
            append_body(text); prev_kind = "body"; last_item = letter
        else:
            if cur is not None and not cur.body_lines and REPEALED_RE.search(text):
                cur.bi_bai_bo_trong_van_ban = True
            append_body(text); prev_kind = "body"

    prev = 0
    for a in articles:
        n = _num(a.dieu_so)
        if n not in (prev, prev + 1): warnings.append(f"Số Điều nhảy từ {prev} sang {a.dieu_so}")
        prev = n
        for j, c in enumerate(a.clauses, start=1):
            if _num(c.so) != j:
                warnings.append(f"Điều {a.dieu_so}: Khoản thứ {j} lại đánh số {c.so}"); break
    return ParsedDocument(preamble, articles, warnings, [b.text for b in blocks[last_prov + 1:]])

def parse_provisions(content_html: str) -> ParsedDocument:
    blocks, prov_total = extract_blocks(content_html)
    doc = build_document(blocks)
    read = sum(1 for b in blocks if b.cls)
    if read != prov_total:
        doc.warnings.append(f"HTML có {prov_total} phần tử prov-* có chữ nhưng chỉ đọc được {read} đoạn <p>")
    return doc
```

**`ingest/chunking.py`:**
```python
TOKEN_RE = re.compile(r"\w+|[^\w\s]")
TOKEN_FACTOR = 1.3                 # estimate for bge-m3 (XLM-R); calibrate in P2 with the real tokenizer
INTRO_PREFIX_MAX_TOKENS = 128
ID_NAMESPACE = uuid.UUID("6f1c2a52-6c1e-5b8e-9d4a-7a0e1b2c3d4e")   # fixed, do NOT change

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
        return [ChunkDraft(0, None, full, cite, n)]          # may exceed the threshold if there are no Khoản -> stats reports it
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
```

**CLI `parse-file PATH [--show DIEU] [--max-tokens 512]`** prints:
- The số hiệu and effStatus.
- The number of Điều, Khoản, Điểm; the number of Điều with tables, the number of Điều with a repeal mark.
- The list of warnings.
- The number of chunks and the number of chunks over the threshold.
- The first 3 lines of the preamble and trailer (cut to 120 characters).
- `--show 8` prints `Article.text` and the chunks of Điều 8.

**Tests:**
- `conftest.parsed_doc(id)` is cached.
- `test_provisions.py`, the real-data part:
  - Parameters `(36870,133,294,80)`, `(47412,67,167,101)`, `(97615,9,27,22)`: check the number of Điều, Khoản, Điểm; `warnings==[]`; `dieu_so == ["1".."N"]`.
  - Luật 52 Điều 8: `heading=="Điều 8. Điều kiện kết hôn"`, `chuong=="Chương II. KẾT HÔN"`, `muc is None`, Khoản `["1","2"]`, the Điểm of khoản 1 are `a,b,c,d`. Line 2 is `"1. Nam, nữ kết hôn với nhau phải tuân theo các điều kiện sau đây:"`, the last line is `"2. Nhà nước không thừa nhận hôn nhân giữa những người cùng giới tính."`.
  - NĐ 126 Điều 1: `chuong=="Chương I. PHẠM VI ĐIỀU CHỈNH, ÁP DỤNG TẬP QUÁN VỀ HÔN NHÂN VÀ GIA ĐÌNH"`. Điều 27: `muc=="Mục 2. CẤP GIẤY XÁC NHẬN TÌNH TRẠNG HÔN NHÂN CHO CÔNG DÂN VIỆT NAM CƯ TRÚ TRONG NƯỚC ĐỂ ĐĂNG KÝ KẾT HÔN VỚI NGƯỜI NƯỚC NGOÀI TẠI CƠ QUAN CÓ THẨM QUYỀN CỦA NƯỚC NGOÀI Ở NƯỚC NGOÀI"`.
  - No Điều contains "CHỦ TỊCH QUỐC HỘI" or "Nơi nhận". The Luật 52 preamble has a line containing "Căn cứ Hiến pháp".
- The synthetic part (helper `_html(*(cls,text))`; cls `"TABLE"` means insert the table HTML as is):
  - **Điều 8a:** "Điều 8. A"/"1. x"/"Điều 8a. B"/"1. y"/"Điều 9. C" gives `["8","8a","9"]`, no warnings.
  - **Repeal:** "Điều 1. A", "Điều 2. (được bãi bỏ)", "Điều 3. Hiệu lực" + content "(Đã bị bãi bỏ)", "Điều 4. Bãi bỏ văn bản" + "Bãi bỏ Nghị định số X." gives the flags `[False,True,True,False]`.
  - **Table:** Điều 1 + "1. Mức phí như sau:" + `<table><tr><td>Loại</td><td>Mức</td></tr><tr><td>A</td><td>100.000 đồng</td></tr></table>` + Điều 2. Result: `co_bang` True, and `clauses[0].lines[1]=="Loại | Mức\nA | 100.000 đồng"`. Điều 2 has `co_bang` False.
  - **Head/tail:** the national-motto table and `<p>LUẬT X</p>` before Điều 1 go into the preamble. The signature table and "Nơi nhận:" after the last prov paragraph go into the trailer.
  - **Unnumbered content:** intro `["Mở đầu:"]`, khoản 1 has 2 lines, no warnings.
  - **Wrong class:** prov-clause "Điều 2. B" is recognized as an Điều (the warning contains "được nhận là Điều"). prov-content "2. z" is recognized as a Khoản. "4. w" remains content. prov-content "b) l" after "a) k" is recognized as an Điểm, while "d) m" is not.
  - **Quotation marks:** "1. Sửa đổi Điều 5 như sau:", "“Điều 5. Nguyên tắc", "1. aaa", "2. bbb”.", "2. Bổ sung Điều 6" gives 1 Điều, Khoản `["1","2"]`, khoản 1 has 4 lines.
  - **Chương with `<br>`:** "Chương I<br>PHẠM VI" + "VỀ HÔN NHÂN" gives "Chương I. PHẠM VI VỀ HÔN NHÂN".
  - **NFD + `&nbsp;`:** `unicodedata.normalize("NFD","Điều 1.")+"&nbsp;Phạm vi"` gives the NFC heading "Điều 1. Phạm vi".
  - **Điểm without a Khoản:** goes into intro.
  - **`<div class="prov-article">`:** produces a warning about the number of prov-\* elements.
- `test_chunking.py`:
  - Luật 52 Điều 8 gives 1 chunk, `trich_dan=="Điều 8 Luật Hôn nhân và gia đình 2014"`.
  - Luật 52 Điều 3 gives `len(chunks)==len(a.clauses)>=2`, each chunk `startswith(a.heading+"\n"+a.intro[0])`, the first chunk has a `trich_dan` starting with "khoản 1 Điều 3".
  - A long Điều without Khoản gives 1 chunk with `so_token>512`.
  - A long intro gets its own chunk `vi_tri` 0.
  - uuids are deterministic; `estimate_tokens("Điều 8. Điều kiện kết hôn")==10`.

**Done when:** pytest 0 failed. `parse-file tests/fixtures/vbpl_36870.html` prints "Điều: 133 | Khoản: 294 | Điểm: 80 | Cảnh báo: 0".

---

## BATCH 5. Schema + Alembic (P1.3)

- **`alembic.ini`:** `[alembic] script_location = migrations`, `prepend_sys_path = .`, plus the standard logging block (loggers root/sqlalchemy/alembic, console handler to stderr, `format = %(levelname)-5.5s [%(name)s] %(message)s`).
- **`migrations/env.py`:**
  - `fileConfig(config.config_file_name, disable_existing_loggers=False)`, `target_metadata=None`.
  - Online: `create_engine(get_settings().sqlalchemy_url(), poolclass=pool.NullPool)` then `context.configure(connection=…)` and run the migration inside `begin_transaction`.
  - Offline: `url=…render_as_string(hide_password=False)`.
- **`script.py.mako`:** the standard Alembic template.
- **`versions/0001_khoi_tao_schema.py`:** `revision="0001"`, `down_revision=None`. `upgrade()` runs `for sql in STATEMENTS: op.execute(sql)` (one execute per statement). `downgrade()` drops `quan_he_van_ban, chunk, dieu_khoan, van_ban`.

```sql
CREATE TABLE van_ban (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  vbpl_id text NOT NULL UNIQUE,              -- vbpl.vn id (number or UUID)
  so_hieu text, ten text, ten_ngan text, loai text, loai_goc text, co_quan_ban_hanh text,
  ngay_ban_hanh date, ngay_hieu_luc date, ngay_het_hieu_luc date,
  tinh_trang text NOT NULL DEFAULT 'chua_xac_dinh',
  tinh_trang_goc text,                        -- 'CHL','HHL1P'... or the dataset label
  nguon_metadata text NOT NULL,               -- 'vbpl' | 'hf_dataset'
  trong_pham_vi boolean NOT NULL DEFAULT false,
  linh_vuc text[] NOT NULL DEFAULT '{}',
  nguon_url text, raw_path text, raw_sha256 text, loi_mo_dau text,
  vbpl_cap_nhat_luc timestamp, crawl_luc timestamptz,
  cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT van_ban_tinh_trang_chk CHECK (tinh_trang IN ('con_hieu_luc','het_hieu_luc','het_hieu_luc_mot_phan',
    'chua_co_hieu_luc','ngung_hieu_luc','ngung_hieu_luc_mot_phan','khong_con_phu_hop','chua_xac_dinh','khac')),
  CONSTRAINT van_ban_nguon_chk CHECK (nguon_metadata IN ('vbpl','hf_dataset'))
);
CREATE INDEX van_ban_so_hieu_idx ON van_ban (so_hieu);       -- NOT unique (a số hiệu can repeat across agencies)
CREATE INDEX van_ban_linh_vuc_idx ON van_ban USING gin (linh_vuc);

CREATE TABLE dieu_khoan (                     -- ONE row = ONE Điều
  id uuid PRIMARY KEY,
  van_ban_id bigint NOT NULL REFERENCES van_ban(id) ON DELETE CASCADE,
  thu_tu int NOT NULL, phan text, chuong text, muc text,
  dieu_so text NOT NULL, lan_xuat_hien smallint NOT NULL DEFAULT 1,
  dieu_tieu_de text NOT NULL DEFAULT '',
  noi_dung text NOT NULL,                     -- verbatim text of the whole Điều, the first line is the heading
  cau_truc jsonb NOT NULL,                    -- {"mo_dau":[...],"khoan":[{"so","prov_id","noi_dung","diem":[...]}]}
  trich_dan text NOT NULL, vbpl_prov_id text, co_bang boolean NOT NULL DEFAULT false,
  tinh_trang text NOT NULL, tinh_trang_nguon text NOT NULL, ghi_chu_hieu_luc text,
  noi_dung_sha256 text NOT NULL, cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT dieu_khoan_vi_tri_uq UNIQUE (van_ban_id, dieu_so, lan_xuat_hien),
  CONSTRAINT dieu_khoan_tinh_trang_chk CHECK (tinh_trang IN ('con_hieu_luc','het_hieu_luc','da_sua_doi','ngung_hieu_luc','chua_co_hieu_luc','chua_xac_dinh')),
  CONSTRAINT dieu_khoan_tt_nguon_chk CHECK (tinh_trang_nguon IN ('theo_van_ban','thu_cong','trong_van_ban'))
);
CREATE INDEX dieu_khoan_van_ban_thu_tu_idx ON dieu_khoan (van_ban_id, thu_tu);

CREATE TABLE chunk (                          -- retrieval unit; Qdrant point id = chunk.id
  id uuid PRIMARY KEY,
  dieu_khoan_id uuid NOT NULL REFERENCES dieu_khoan(id) ON DELETE CASCADE,
  van_ban_id bigint NOT NULL REFERENCES van_ban(id) ON DELETE CASCADE,
  vi_tri smallint NOT NULL,                   -- 0 = whole Điều / preamble part; i = the i-th Khoản
  khoan_so text, thu_tu int NOT NULL, noi_dung text NOT NULL, trich_dan text NOT NULL,
  so_token_uoc_tinh int NOT NULL, noi_dung_sha256 text NOT NULL,
  cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chunk_vi_tri_uq UNIQUE (dieu_khoan_id, vi_tri)
);
CREATE INDEX chunk_van_ban_idx ON chunk (van_ban_id, thu_tu);

CREATE TABLE quan_he_van_ban (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nguon_id bigint NOT NULL REFERENCES van_ban(id) ON DELETE CASCADE,   -- acting document
  dich_id bigint NOT NULL REFERENCES van_ban(id) ON DELETE CASCADE,    -- affected document
  loai text NOT NULL, nhan_goc text[] NOT NULL DEFAULT '{}',
  pham_vi text, ngay_hieu_luc date,
  nguon_du_lieu text NOT NULL,                -- 'hf_relationships' | 'thu_cong'
  da_xac_minh boolean NOT NULL DEFAULT false, ghi_chu text,
  cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT quan_he_uq UNIQUE (nguon_id, dich_id, loai, nguon_du_lieu),
  CONSTRAINT quan_he_khac_nhau_chk CHECK (nguon_id <> dich_id),
  CONSTRAINT quan_he_nguon_chk CHECK (nguon_du_lieu IN ('hf_relationships','thu_cong'))
);
CREATE INDEX quan_he_dich_idx ON quan_he_van_ban (dich_id, loai);
CREATE INDEX quan_he_nguon_idx ON quan_he_van_ban (nguon_id, loai);
```

- **`ingest/db.py`:** `connect(settings) = psycopg.connect(**settings.postgres_conninfo(), autocommit=True)`. Every write operation is wrapped in `with conn.transaction():`.
- **CLI:**
  - `_alembic_config()`: `Config(root/"alembic.ini")` + `set_main_option("script_location", str(root/"migrations"))`, with `root = Path(__file__).resolve().parent.parent`.
  - `db-upgrade [revision=head]` calls `command.upgrade`. `db-current` calls `command.current`. `db-downgrade [revision=base]`.
  - `stats` (first version) prints `count(*)` of the 4 tables.

**Done when:**
```powershell
docker compose run --rm ingest db-upgrade      # "Running upgrade  -> 0001"
docker compose run --rm ingest db-current      # "0001 (head)"
docker compose run --rm ingest db-downgrade; docker compose run --rm ingest db-upgrade   # no error
docker compose run --rm ingest stats           # 4 tables = 0
```

---

## BATCH 6. DB load (P1.6). Only do this after the project owner has updated `scope/hngd.toml` per §5

**`ingest/load.py`:**
```python
def article_status(doc_tt: str, a: Article, sd: ScopeDoc, effects: dict[str, ArticleEffect]) -> tuple[str, str, str | None]:
    e = effects.get(a.dieu_so)
    if e: return e.trang_thai_dieu, "thu_cong", f"{e.loai_quan_he} bởi vbpl {e.van_ban_tac_dong}. {e.ghi_chu}".strip()
    if a.bi_bai_bo_trong_van_ban: return "het_hieu_luc", "trong_van_ban", "Văn bản ghi Điều này đã bị bãi bỏ/hết hiệu lực"
    if doc_tt in ("con_hieu_luc", "het_hieu_luc", "chua_co_hieu_luc", "ngung_hieu_luc"): return doc_tt, "theo_van_ban", None
    if doc_tt == "het_hieu_luc_mot_phan" and sd.da_xac_minh_dieu:
        return "con_hieu_luc", "theo_van_ban", "Văn bản HHL1P; Điều này không thuộc danh sách bị tác động đã xác minh"
    return "chua_xac_dinh", "theo_van_ban", None

def build_rows(van_ban_id, vbpl_id, parsed, ten_ngan, doc_tt, sd, effects, max_tokens) -> tuple[list[dict], list[dict]]:
    """Pure function (does not touch the DB): returns the dieu_khoan and chunk rows."""
    dieu_rows, chunk_rows, order = [], [], 0
    for a in parsed.articles:
        aid = article_uuid(vbpl_id, a.dieu_so, a.lan_xuat_hien)
        st, src, note = article_status(doc_tt, a, sd, effects)
        text = a.text
        dieu_rows.append(dict(id=aid, van_ban_id=van_ban_id, thu_tu=a.thu_tu, phan=a.phan, chuong=a.chuong, muc=a.muc,
            dieu_so=a.dieu_so, lan_xuat_hien=a.lan_xuat_hien, dieu_tieu_de=a.tieu_de, noi_dung=text,
            cau_truc=article_structure(a), trich_dan=make_citation(ten_ngan, a.dieu_so), vbpl_prov_id=a.prov_id,
            co_bang=a.co_bang, tinh_trang=st, tinh_trang_nguon=src, ghi_chu_hieu_luc=note, noi_dung_sha256=sha256_text(text)))
        for d in chunk_article(a, ten_ngan, max_tokens):
            order += 1
            chunk_rows.append(dict(id=chunk_uuid(aid, d.vi_tri), dieu_khoan_id=aid, van_ban_id=van_ban_id, vi_tri=d.vi_tri,
                khoan_so=d.khoan_so, thu_tu=order, noi_dung=d.noi_dung, trich_dan=d.trich_dan,
                so_token_uoc_tinh=d.so_token, noi_dung_sha256=sha256_text(d.noi_dung)))
    return dieu_rows, chunk_rows
```

**`load_document(conn, settings, scope, sd)`:**
- Read the raw file (if not crawled yet, report an error with instructions to run crawl). `parse_vbpl_page` then `doc_meta_from_page`; check `meta.vbpl_id == sd.vbpl_id`. `parse_provisions`; 0 Điều is an error.
- Read `<id>.meta.json`. `ten_ngan = sd.ten_ngan or f"{meta.loai_goc} {meta.so_hieu}"`.
- `effects = {d: e for e in scope.tac_dong_dieu if e.van_ban_bi_tac_dong == sd.vbpl_id for d in e.dieu}`.
- Inside `conn.transaction()`:
  1. UPSERT `van_ban` with `ON CONFLICT (vbpl_id) DO UPDATE` updating all columns, including `nguon_metadata='vbpl'`, `trong_pham_vi=true`, `linh_vuc = ARRAY(SELECT DISTINCT x FROM unnest(van_ban.linh_vuc || EXCLUDED.linh_vuc) x ORDER BY x)`, `cap_nhat_luc=now()`, and `RETURNING id`. Store `raw_path` in relative form `raw/vbpl/<id>.html` and `loi_mo_dau = "\n".join(parsed.preamble)`.
  2. `DELETE FROM dieu_khoan WHERE van_ban_id=%s` (cascades to chunk).
  3. `executemany` INSERT dieu_khoan (wrap `cau_truc` with `Jsonb(...)`), then `executemany` INSERT chunk.
- Return the number of Điều, number of chunks, number of warnings.

**`load_relations(conn, settings, scope)`:**
- `edges_touching(rels, scope.ids)` then `collapse`.
- Keep keys where (nguon and dich both belong to ids) or `loai ∈ KEEP_EXTERNAL_TYPES`.
- `needed` = the kept endpoints, plus scope.ids, plus every `van_ban_tac_dong` in the TOML.
- In 1 transaction:
  1. UPSERT stubs from the metadata. Columns: `so_ky_hieu`, `title`, `loai_van_ban`, dates via `parse_vn_date`, `tinh_trang = normalize_status(None, tinh_trang_hieu_luc)`, `nguon_metadata='hf_dataset'`, `trong_pham_vi=false`. Use `ON CONFLICT (vbpl_id) DO UPDATE SET … WHERE van_ban.nguon_metadata='hf_dataset'`. An id not in the metadata leaves every column NULL, `chua_xac_dinh`.
  2. `id_map` is obtained with `SELECT vbpl_id, id … WHERE vbpl_id = ANY(%s)`.
  3. `DELETE … WHERE nguon_du_lieu IN ('hf_relationships','thu_cong') AND (nguon_id = ANY(%s) OR dich_id = ANY(%s))`, with the DB ids of the in-scope documents as parameters.
  4. INSERT hf edges (`nhan_goc` = list of labels).
  5. INSERT `thu_cong` edges: group `[[tac_dong_dieu]]` by (acting, affected, loai); `pham_vi = "Điều a, Điều b"`, `da_xac_minh=true`.
  6. `UPDATE quan_he_van_ban q SET ngay_hieu_luc=v.ngay_hieu_luc FROM van_ban v WHERE v.id=q.nguon_id AND q.ngay_hieu_luc IS NULL`.
- Return the number of edges by loai and the number of dropped edges by loai.

**CLI:**
- `load --scope hngd [--skip-relations]`: for each document prints `[OK]`/`[LỖI]` (an error in one document only rolls back that document). Exit 1 if there is an error.
- `stats` (full version):
  - Each in-scope document: vbpl_id, so_hieu, tinh_trang, number of Điều, number of chunks, number of chunks over `chunk_max_tokens`.
  - `tinh_trang` of dieu_khoan, counted by group.
  - quan_he by (loai, nguon_du_lieu).
  - Number of stubs.

**Test `test_load_rows.py`** (pure, uses fixtures):
- NĐ 126 with `doc_tt="het_hieu_luc_mot_phan"`, not verified: 67 rows, all `chua_xac_dinh`, chunk ids are unique.
- A **hypothetical** effect (clearly labeled "test data, not a legal claim") for Điều 19 with `da_xac_minh_dieu=True`: Điều 19 is `het_hieu_luc/thu_cong`, Điều 20 is `con_hieu_luc`.
- Luật 52 with `con_hieu_luc`: 133 rows, all `con_hieu_luc`.
- Calling `build_rows` twice gives identical ids.

**Done when:**
```powershell
docker compose run --rm ingest crawl --scope hngd      # every document [OK]
docker compose run --rm ingest load --scope hngd       # every document [OK]
docker compose run --rm ingest stats                   # 36870: 133 Điều; 47412: 67; 97615: 9; the other documents > 0
docker compose run --rm ingest load --scope hngd; docker compose run --rm ingest stats   # numbers IDENTICAL to the previous run
docker compose run --rm --no-deps --entrypoint pytest ingest -q
```
Attach the `parse-file` table for **every** crawled document, especially NĐ 207/2025, NĐ 123/2015 and the amending documents. If a document has 0 Điều or many warnings, stop and report.

---

## BATCH 7. "Done when" check

**`ingest/verify.py`:**
```python
HEADING_GAP_RE = re.compile(r"^(Phần|PHẦN|Chương|CHƯƠNG|Mục|MỤC)")

def longest_prefix(hay: str, needle: str) -> int:
    lo, hi = 0, len(needle)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if needle[:mid] in hay: lo = mid
        else: hi = mid - 1
    return lo

def check_article(raw_compact: str, article_text: str, next_heading: str | None) -> tuple[bool, str]:
    """Verbatim comparison ignoring whitespace: the Điều must be one continuous segment in raw, and right after it
    (except for a Chương/Mục/Phần heading) must be the heading of the next Điều -> nothing missing, nothing extra."""
    a = compact(article_text)
    idx = raw_compact.find(a)
    if idx < 0:
        return False, f"không thấy nguyên văn; khớp {longest_prefix(raw_compact, a)}/{len(a)} ký tự đầu"
    if next_heading is None:
        return True, "khớp (Điều cuối: không kiểm phần đuôi)"
    end = idx + len(a)
    j = raw_compact.find(compact(next_heading), end)
    if j < 0:
        return False, "không thấy tiêu đề Điều kế tiếp"
    gap = raw_compact[end:j]
    if gap and not HEADING_GAP_RE.match(gap):
        return False, f"thiếu nội dung giữa Điều này và Điều sau: {gap[:80]!r}"
    return True, "khớp"
```

**`run_verify(conn, settings, n=20, seed=None, check_all=False)`:**
- For each `trong_pham_vi` document, take the Điều ordered by `thu_tu`. `next_heading` = the first line of the next Điều.
- Raw: `compact(BeautifulSoup(parse_vbpl_page(raw).content_html,"lxml").get_text(" "))`, cached per document.
- Sample selection: `random.Random(seed).sample(…, min(n, total))`, or take all if `--all`.

**`structure_check`:** for each in-scope document, the number of Điều in the DB must equal the number of Điều re-parsed from raw.

**CLI `verify [--n 20] [--seed 1] [--all]`:**
- Prints the structure_check result, then a PASS/FAIL table.
- Writes `data/verify/verify-<stamp>.md` containing a table (số hiệu, Điều, result, detail, URL) and the verbatim text of 20 Điều from the DB, so the project owner can cross-check by hand on vbpl.vn.
- Exit 1 if there is a FAIL.

**Test `test_verify.py`:**
- `RAW = compact("Chương I QUY ĐỊNH CHUNG Điều 1. Phạm vi Luật này quy định... Điều 2. Đối tượng 1. Cơ quan; 2. Cá nhân. Chương II KẾT HÔN Điều 3. Điều kiện Nội dung")`.
- Điều 1 with next "Điều 2. Đối tượng" gives True.
- Điều 2 with both khoản and next "Điều 3. Điều kiện" gives True (passes over the Chương heading).
- Điều 2 missing "2. Cá nhân." gives False, the detail contains "thiếu".
- Altered text gives False.

**Done when (= the "Done when" criterion of P1):**
```powershell
docker compose run --rm ingest verify --n 20 --seed 1   # structure matches in every document; 20/20 PASS
docker compose run --rm ingest verify --all             # every Điều PASS (on FAIL, report the list, do not fix on your own)
```
Then the project owner opens the `.md` file and cross-checks 20 Điều by hand on vbpl.vn.

---

## 5. Parts the project owner verifies by hand (P1.2). The executor does not do these

For each document in sections 1, 2, 3 of the discover report:
1. Open the URL, compare the status and effective from–to dates with the report. Write them in the "Manual verification" column.
2. The **Lược đồ** (relationship diagram) tab (and "Lịch sử hiệu lực" (effect history) if present): list the amending, supplementing, replacing, repealing, expiring (partial) and guiding documents. Compare with sections 2–3 of the report. Pay attention to documents issued **after 23/07/2026** (not in the dataset) and section 7 (new documents on the sitemap).
3. For HHL1P documents (NĐ 126, possibly NĐ 123 too) and for every amending document: determine **exactly which Điều** are affected by reading the effect/amendment provisions of the acting document (section 8 of the report is only a hint). Fill in `[[tac_dong_dieu]]` in `scope/hngd.toml` and set `da_xac_minh_dieu = true`.
4. Decide whether or not to bring each acting/guiding candidate into the scope. For documents brought in, add a `[[van_ban]]` (with `ten_ngan`).
5. Review the `LABEL_MAP` table after checkpoint 3A. Update `data-sources.md` §2.1, `architecture.md` §3 and `decisions.md` (D-12…).

## 6. Points for the project owner to decide

- Q1–Q10 in §1, especially: Q1 (splitting `dieu_khoan`/`chunk`), Q6 (edge filtering), Q7 (HHL1P documents are unusable until verified).
- Search depth for acting documents (default 2) and the slug keyword set.
- When an amending document is in scope: the original Điều being amended is tagged `da_sua_doi` (the DB keeps the original text). How to present the amended content (consolidated text or hand-merged) is settled in P3.
- Appendices and forms after the signature (trailer) are skipped. Do we need to extract them separately (for example civil-registration forms)?

## 7. Risks

1. **New documents (NĐ 207/2025, UUID id) may not yet have `prov-*` split out by vbpl**, in which case the parser yields 0 Điều. Detected in Batch 6 via `parse-file`. If it happens, a fallback regex-based parser is needed (outside this plan).
2. **Amending documents:** quoted content that uses straight quotes `"` cannot have its quote depth tracked, so a quoted Khoản may be split wrongly. The warnings "Khoản thứ j lại đánh số" and "Số Điều nhảy" will flag it.
3. A single unclosed `“` turns the rest of the document into content. If the check gives 0 or very few Điều, look into it.
4. A table at the end of the last Điều may be treated as the signature part (trailer). `verify` does not check the tail of the last Điều, so check it by hand.
5. Anti-bot protection (`/_fec_sbu`) may block a non-browser UA. There is an `initialDoc` check; if blocked, stop and ask.
6. If Next.js changes the RSC format, `RscError` reports it clearly and the fixture tests will catch it.
7. If the relationship label direction is wrong, the graph is reversed. There is the `rel-labels` checkpoint and the estimate by issue date. The dataset is a snapshot so it must be verified by hand.
8. The token estimate × 1.3 may deviate from the bge-m3 tokenizer. Calibrate in P2. Chunks are only split by Khoản so some chunks still exceed the threshold (reported in `stats`).
9. Windows/Docker:
   - Git Bash rewrites the `/app` path, so use PowerShell.
   - Writing files with PowerShell adds a BOM (the TOML is read with `utf-8-sig` to cope).
   - The PowerShell 5.1 console displays diacritics wrongly, so set OutputEncoding to UTF-8.
   - Do not pass SQL on the command line because PowerShell 5.1 corrupts the `"` character; use `ingest stats`.
10. The scratchpad directory holding the fixtures may be deleted, so do B1.1 right away.
11. `typer`/`click` version mismatch, `click==8.1.8` is pinned.
12. CC BY 4.0: the dataset must be credited (README/docs, done by the project owner).

**Dependency order:** 1 → 2 → 3A → (checkpoint) → 3B → (the project owner verifies). In parallel: 1 → 4 and 1 → 5. All three branches (verification done, Batch 4, Batch 5) must finish before Batch 6 → 7.

### Critical Files for Implementation
- D:\projects\vn-legal-agent\services\ingest\ingest\rsc.py
- D:\projects\vn-legal-agent\services\ingest\ingest\provisions.py
- D:\projects\vn-legal-agent\services\ingest\migrations\versions\0001_khoi_tao_schema.py
- D:\projects\vn-legal-agent\services\ingest\ingest\load.py
- D:\projects\vn-legal-agent\docker-compose.yml (together with D:\projects\vn-legal-agent\services\ingest\scope\hngd.toml)
