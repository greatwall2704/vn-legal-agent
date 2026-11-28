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
- (From P3) A free Gemini API key: https://aistudio.google.com/apikey

## First run

```powershell
cd D:\projects\vn-legal-agent
copy .env.example .env        # then edit POSTGRES_PASSWORD (and GEMINI_API_KEY when needed)
docker compose up -d --build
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
docker compose down               # stop (keep data)
docker compose down -v            # stop and DELETE all data (volumes)
docker compose up -d --build api  # rebuild the API after changing requirements.txt / Dockerfile
```

Code in `services/api/app/` is mounted into the container and reloads automatically when a file is saved.

## Web UI (Tra cứu, Lookup mode)

Open a browser at **http://127.0.0.1:3000** after `docker compose up -d --build`. The page has three columns: history, the Q&A panel, technical details. A `GEMINI_API_KEY` in `.env` is required for real answers.

Edit the UI with hot reload:

```powershell
docker compose --profile dev up ui-dev     # http://127.0.0.1:3001
```

## Testing

```powershell
docker compose run --rm --no-deps api pytest -q                     # api unit tests
docker compose exec api pytest -q -m db                             # tests that need a running Postgres
docker compose run --rm --no-deps --entrypoint pytest ingest -q    # ingest unit tests
docker compose --profile tools run --rm e2e                         # Playwright end-to-end (fake provider, no Gemini calls)
```

The `e2e` command additionally starts `api-e2e`, `ui-e2e` and `ui-e2e-het-luot` (no published ports), sharing the real Postgres and embedder. Each test deletes the history entries it creates.

## Structure

```
vn-legal-agent/
├── CLAUDE.md
├── docker-compose.yml
├── .env.example
├── docs/                   # project documentation (see the table above)
└── services/
    └── api/                # FastAPI: RAG + agent
        ├── Dockerfile
        ├── requirements.txt
        └── app/
            ├── config.py
            └── main.py
```

## Status

P0 (infrastructure) ✅. Working on P1 (Hôn nhân & gia đình, marriage & family data). Details in [docs/roadmap.md](docs/roadmap.md).
