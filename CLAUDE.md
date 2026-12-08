# CLAUDE.md

An AI assistant for Vietnamese legal documents. Every question goes through one flow (D-26): **Tra cứu** (Lookup) finds the relevant Điều/Khoản (Article/Clause), then **Phân tích** (Analysis, a small LangGraph stage) applies them to the user's situation and answers with citations. Three domains: Hôn nhân & gia đình (marriage & family) → Dân sự (civil) → Lao động (labour). Constraints: **100% free**, **everything runs in Docker**, **the machine has no GPU**.

The project owner communicates in Vietnamese and has intermediate Python skills. Claude replies to the owner in Vietnamese.

## Read before working

| File | When needed |
|---|---|
| [docs/roadmap.md](docs/roadmap.md) | **Always read first.** The "▶ Start here" section points to the next task. |
| [docs/scope.md](docs/scope.md) | Scope, out of scope, completion criteria |
| [docs/architecture.md](docs/architecture.md) | Services, data schema, processing flows, interfaces |
| [docs/decisions.md](docs/decisions.md) | Rationale for the choices made. Do not re-propose rejected options without a new reason. |
| [docs/data-sources.md](docs/data-sources.md) | Data sources, list of documents, crawl rules |
| [docs/evaluation.md](docs/evaluation.md) | Evaluation set format, metrics, rubric |
| [docs/environment.md](docs/environment.md) | Machine, Docker, ports, problems already encountered |
| [docs/glossary.md](docs/glossary.md) | Legal and technical terms |

## Commands

```powershell
# Docker Desktop does NOT start automatically: open it first
cd D:\projects\vn-legal-agent
docker compose up -d --build        # run everything
docker compose ps
docker compose logs -f api
curl http://localhost:8000/health   # expect {"status":"ok",...}
docker compose down                 # stop, keep data
```

Services and ports (all on 127.0.0.1): `ui` 3000 (`docker compose --profile dev up ui-dev`: 3001, hot reload), `api` 8000, `embedder` 8001, Postgres 15432, Qdrant 6333.

```powershell
docker compose exec api pytest -q                                # api unit tests
docker compose exec api pytest -q -m db                          # tests that need Postgres
docker compose run --rm --no-deps --entrypoint pytest ingest -q  # ingest unit tests
docker compose --profile tools run --rm e2e                      # Playwright, fake provider
docker compose run --rm ingest db-upgrade                        # run Alembic migrations
docker compose exec api python -m app.cli --help                 # api utility commands
```

## Environment (easy to trip over)

- Windows 11 + PowerShell 5.1: no `&&`. PowerShell writes UTF-8 **with a BOM**; to write without a BOM use `[IO.File]::WriteAllText(..., (New-Object System.Text.UTF8Encoding($false)))`.
- **Ports 5432/5433 are already taken by a PostgreSQL installed on Windows.** The project's Postgres uses **15432**. Other ports: Qdrant 6333/6334, API 8000. All ports are exposed only on `127.0.0.1`.
- CPU only (i5, 4 cores; Docker gets 20GB RAM and 6 CPUs). Do not propose solutions that need a GPU. The main LLM is the Gemini API free tier (D-03).
- A bind mount from Windows needs `WATCHFILES_FORCE_POLLING=true` for `--reload` to work.
- psql: `docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -A -c "..."'` (the user is not `postgres`).
- curl sending Vietnamese JSON from Git Bash garbles the encoding; test with a question without diacritics, or through a test.
- Retrieval on CPU takes 13–19 seconds per question; when the machine is busy e2e times out (150-second timeout), which is not a code bug.
- `services/ui` uses Next.js 16: read `services/ui/AGENTS.md` before editing the UI.

## Conventions

- Each service lives in `services/<name>/`, has its own `Dockerfile` and `requirements.txt`, and is declared in `docker-compose.yml`. Running the system must not require installing Python packages on the host.
- Docker images must be version-pinned, never `latest`.
- Configuration goes through `.env` and `pydantic-settings` (`services/api/app/config.py`). Secrets use `SecretStr`. When adding a new variable, update `.env.example` too.
- Code: Python 3.12, type hints. Function and variable names in English. Business tables and columns use Vietnamese without diacritics (`van_ban`, `dieu_khoan`). Comments, docstrings, docs and commit messages are in English. End-user-facing text (UI, LLM prompts, answers) stays Vietnamese.
- LLM, embedding, reranker and retriever all sit behind interfaces (architecture.md §5). Do not call a provider's SDK directly in business logic.
- Normalise Vietnamese text to Unicode **NFC** before storing, embedding or matching.

## Business rules (mandatory)

- Every legal assertion in an answer must have a citation matching a chunk that really exists in the DB. If there is no basis, say nothing was found, **do not fabricate**.
- Use only provisions that are **in effect** (còn hiệu lực). If a provision has been amended or replaced, say so clearly.
- Answers for end users always carry the notice "not a substitute for advice from a lawyer".
- **Do not crawl thuvienphapluat.vn.** Crawling official sources must be slow (≥ 2 seconds per request), respect robots.txt and store raw copies locally.
- Answers in the evaluation set are checked by a person against the source document, not taken from LLM output.
- The model's knowledge of legal documents may be outdated, especially after the reform of 01/07/2025. Verify document numbers (số hiệu) and legal effect (hiệu lực) on official sources; do not assert them from memory.

## Workflow

- When a task is done, mark it `[x]` in `docs/roadmap.md` and update the "▶ Start here" section.
- When there is a new architecture decision or a change to an old one, add an entry to `docs/decisions.md`.
- When a new environment problem is hit, record it in `docs/environment.md`.
- Commit or push only when the project owner asks. Never commit `.env` or `data/`.
