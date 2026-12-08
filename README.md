# VN Legal Agent

An AI assistant for looking up Vietnamese legal documents and analysing legal case situations, with Điều/Khoản (Article/Clause) citations.
Everything runs for free, in Docker, on a machine without a GPU.

> ⚠️ A lookup and study aid, **not a substitute for advice from a lawyer**.

## Documentation

| Document | Content |
|---|---|
| [docs/scope.md](docs/scope.md) | Scope definition: goals, users, in and out of scope, completion criteria |
| [docs/roadmap.md](docs/roadmap.md) | Roadmap P0–P6, progress, next task |
| [docs/architecture.md](docs/architecture.md) | Architecture, data model, processing flows |
| [docs/decisions.md](docs/decisions.md) | Decision log and rationale |
| [docs/data-sources.md](docs/data-sources.md) | Data sources, list of documents by domain |
| [docs/evaluation.md](docs/evaluation.md) | Evaluation set, metrics, rubric |
| [docs/environment.md](docs/environment.md) | Machine environment, Docker, ports, troubleshooting |
| [docs/glossary.md](docs/glossary.md) | Legal and technical glossary |
| [CLAUDE.md](CLAUDE.md) | Instructions for Claude Code when working in the repo |

## Requirements

- Docker Desktop (WSL2 backend), opened before running any command
- Free API keys for real answers:
  - Gemini (`GEMINI_API_KEY`): https://aistudio.google.com/apikey
  - Groq (`GROQ_API_KEY`), for the main answer model `openai/gpt-oss-120b`: https://console.groq.com/keys

## First run

```powershell
cd D:\projects\vn-legal-agent
copy .env.example .env        # then edit POSTGRES_PASSWORD, GEMINI_API_KEY, GROQ_API_KEY
docker compose up -d --build
```

Load the marriage-and-family data on a fresh database (the crawl is deliberately slow, ≥ 2 s per request):

```powershell
docker compose run --rm ingest db-upgrade          # Alembic migrations (also needed after pulling new migrations)
docker compose run --rm ingest crawl --scope hngd  # download source pages from vbpl.vn into data/raw
docker compose run --rm ingest load --scope hngd   # parse and load into Postgres
docker compose exec api python -m app.cli index    # embed chunks into Qdrant
```

Check:

| Address | Content |
|---|---|
| http://localhost:8000/health | Status of the API, Postgres, Qdrant |
| http://localhost:8000/docs | API documentation (Swagger) |
| http://localhost:6333/dashboard | Qdrant UI |
| `localhost:15432` | Postgres (user/db as in the `.env` file) |

## Common commands

```powershell
docker compose ps                 # show the status of the services
docker compose logs -f api        # show the API log
docker compose down               # stop (keep data); add --profile public to also stop the trial link
docker compose down -v            # stop and DELETE all data (volumes)
docker compose up -d --build api  # rebuild the API after changing requirements.txt / Dockerfile
```

Code in `services/api/app/` is mounted into the container and reloads automatically when a file is saved.

## Web UI

Open a browser at **http://127.0.0.1:3000** after `docker compose up -d --build`. The page has three columns: history, the Q&A panel, technical details. Every question goes through one flow (D-26): **Tra cứu** (Lookup) finds the relevant Điều, then **Phân tích** (Analysis) extracts the facts, identifies the legal issues and answers with citations, by case when facts are missing. Follow-up questions in the same conversation are supported. The API keys in `.env` are required for real answers.

**Share with trial users (D-28):** Tailscale Funnel gives a public HTTPS link `https://<machine>.<tailnet>.ts.net` behind a shared password (`UI_PASSWORD` in `.env`; when set, the browser asks for it on `127.0.0.1:3000` too, any user name). The laptop and Docker must be running. One-time setup: [docs/environment.md](docs/environment.md), section "Public trial link".

```powershell
docker compose --profile public up -d tailscale                          # link on (refuses to start if UI_PASSWORD is empty)
docker compose stop tailscale                                            # link off
docker compose --profile public up -d --force-recreate tailscale         # needed after ui is rebuilt or recreated
```

Edit the UI with hot reload:

```powershell
docker compose --profile dev up ui-dev     # http://127.0.0.1:3001
```

## Testing

```powershell
docker compose run --rm --no-deps api pytest -q                     # api unit tests
docker compose exec api pytest -q -m db                             # tests that need a running Postgres
docker compose run --rm --no-deps --entrypoint pytest ingest -q    # ingest unit tests
docker compose --profile tools run --rm e2e                         # Playwright end-to-end (fake provider, no LLM calls)
```

The `e2e` command additionally starts `api-e2e`, `ui-e2e` and `ui-e2e-het-luot` (no published ports), sharing the real Postgres and embedder. Each test deletes the history entries it creates.

## Structure

```
vn-legal-agent/
├── CLAUDE.md
├── docker-compose.yml
├── .env.example
├── docs/                   # project documentation (see the table above)
└── services/               # each has its own Dockerfile and requirements
    ├── api/                # FastAPI: /ask SSE, retrieval, LLM chains, analysis stage (app/agent, LangGraph)
    ├── embedder/           # bge-m3 embeddings + reranker on CPU (port 8001)
    ├── ingest/             # crawl vbpl.vn, parse, load Postgres, Alembic migrations
    └── ui/                 # Next.js chat UI (port 3000)
```

## Status

P0–P3 built (data, hybrid search, web UI with multi-turn conversations); the evaluation set and end-to-end evaluation (P2.4, P3.5) are still open. P4: the one-flow lookup-then-analysis is built and draft-graded on 22 in-corpus VLegal-Bench cases (D-27). A public trial link for a few users runs through Tailscale Funnel (D-28). Only the Hôn nhân & gia đình (marriage & family) domain is loaded so far. Details in [docs/roadmap.md](docs/roadmap.md).
