# Development environment

## 1. Machine

| Component | Specification |
|---|---|
| Machine | Dell Inspiron 15 5510, Windows 11 Home (22000) |
| CPU | Intel i5-11320H, 4 cores / 8 threads |
| RAM | 32GB |
| GPU | Intel Iris Xe, **no CUDA**: every model runs on CPU |
| Disks | C: small (~72GB free), **D: large (~300GB free)**: keep the project and data on D: |
| Tools | Docker Desktop 4.45 (WSL2), Git, Python 3.12 (`py`), Conda, Node 22 |

## 2. Docker configuration

- **Docker data** is stored at `D:\DockerData\DockerDesktopWSL`. Change it in Docker Desktop → Settings → Resources → Advanced → Disk image location.
- **Resource limits** are set in `C:\Users\ngtuo\.wslconfig`:
  ```ini
  [wsl2]
  memory=20GB
  processors=6
  swap=8GB
  ```
  After editing this file: `docker desktop stop`, then `wsl --shutdown`, then reopen Docker Desktop.
- Docker Desktop **does not start automatically with Windows**; it must be opened before running `docker compose`.

## 3. Ports in use

| Host port | Used by |
|---|---|
| 5432, 5433 | **PostgreSQL installed directly on Windows** (not part of the project). Do not use these two ports. |
| 15432 | The project's Postgres |
| 6333, 6334 | Qdrant |
| 8000 | API |
| 8001 | Embedder |
| 3000 | UI (Next.js) |
| 3001 | UI dev (profile `dev`) |
| 11434 | Ollama (planned, optional) |

Windows reserves some port ranges in advance (Hyper-V/WinNAT). To see them, run `netsh interface ipv4 show excludedportrange protocol=tcp`. The reserved ranges currently include 28385, 28390, 50000–50059, 50161–50760 and 51116–51215. Binding to a port in these ranges fails with `EACCES`; see section 5.

## 4. Problems encountered and how they were handled

### Docker reports `"robocopy": executable file not found in %PATH%` when changing Disk image location
- **Cause:** the system PATH was missing `C:\WINDOWS\system32`, probably overwritten by some installer.
- **Fixed (26/11/2026):** added `C:\WINDOWS\system32` to the start of the system PATH and restarted the machine. A backup of the old PATH is at `C:\Users\ngtuo\path-backup-20261126-234057.txt`.

### `robocopy exit status 8` dialog when moving the Docker drive
- **Cause:** clicking Apply several times while files were being copied, so the later attempts failed because the files were locked. The first attempt still succeeded.
- **Lesson:** for large data-copy operations, click once and wait.

### `ports are not available ... 127.0.0.1:5433 ... forbidden`
- **Cause:** PostgreSQL installed on Windows occupies port 5433.
- **Handling:** the project's Postgres moved to port 15432 (`POSTGRES_HOST_PORT` in `.env`).

### Note when writing files with PowerShell 5.1
`Set-Content -Encoding utf8` and `Out-File -Encoding utf8` write files **with a BOM**, which can break `.env` or scripts. To write UTF-8 without a BOM:
```powershell
[IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding($false)))
```

### `Python was not found; run without arguments to install from the Microsoft Store`
- **Cause:** on Windows, the `python` command points to the Microsoft Store App Execution Alias stub. The real Python 3.12 is invoked via `py`.
- **Handling:** use `py` on the host. For scripts that touch project data, prefer running in a temporary container so no packages need to be installed on the host:
  ```powershell
  docker run --rm -v "<data directory>:/data:ro" -v "<script directory>:/scripts:ro" python:3.12-slim sh -c "pip install -q pandas==2.2.3 pyarrow==18.1.0; python /scripts/x.py"
  ```

### `OCI runtime exec failed: ... Cwd must be an absolute path` from Git Bash
- **Cause:** Git Bash rewrites Unix-looking arguments such as `-w /app` or `/tmp/x.py` into Windows paths before `docker compose exec` sees them.
- **Handling:** prefix the command with `MSYS_NO_PATHCONV=1`. A script copied to `/tmp` in the api container also needs `-e PYTHONPATH=/app` to import `app`.

### Groq `loi_429_ngay` "tokens per day (TPD): Limit 200000"
- **Cause:** the Groq free tier caps `openai/gpt-oss-120b` at 200,000 tokens/day (besides 1000 requests/day and 8000 tokens/minute). A batch of ~37 one-flow questions uses it up (08/12/2026, P4.3).
- **Handling:** after that the answer chain falls back to gemini-3.6-flash (20/day). Keep real-question batches under ~30 per day, and space them ≥ 70 s apart for the per-minute limit.

### `grep -oE '.{0,2000}…'` hangs on vbpl.vn HTML files
- **Cause:** Next.js HTML consists of a few very long lines (hundreds of KB per line), so a regex with `.{0,N}` backtracks very slowly.
- **Handling:** cut the string with `IndexOf` and `Substring` (PowerShell/Python), or parse it properly with an HTML parser.

### Code edited on Windows but the container does not reload automatically
A bind mount from Windows into the container does not emit file-change events, so compose sets `WATCHFILES_FORCE_POLLING=true` for `api`. Any new service that needs `--reload` must also set this variable.

## 5. Web v1: UI, e2e and versions

### Pinned versions

| Component | Version | Note |
|---|---|---|
| Node (images `ui`, `ui-dev`) | `node:26.13.1-bookworm-slim` | Pinned by full tag, checked with `node -v` in the image |
| Next.js | `16.4.6` | Hard-pinned in `services/ui/package.json`, `.npmrc` has `save-exact=true` |
| `@playwright/test` | `1.65.1` | Matches the image `mcr.microsoft.com/playwright:v1.65.1-noble` (service `e2e`) |
| Python (api) | `python:3.12-slim` | Includes tzdata for `America/Los_Angeles` |

When upgrading `@playwright/test`, also upgrade the image tag of the `e2e` service to match. Look up the real tag on mcr.microsoft.com before editing.

### Running the UI

- Open the browser at `http://127.0.0.1:3000` (service `ui`, started by `docker compose up -d --build`).
- Edit the UI with hot reload: `docker compose --profile dev up ui-dev`, open `http://127.0.0.1:3001`. A bind mount from Windows needs `WATCHPACK_POLLING=true` (already set in compose) for Next to see file changes.

### Running e2e

```powershell
docker compose --profile tools run --rm e2e
```

This command starts `api-e2e`, `api-e2e-het-luot`, `ui-e2e`, `ui-e2e-het-luot` (none publish ports) and runs Playwright in Microsoft's image. The LLM provider is a fake provider, so it does not call Gemini and costs no real quota. The first run takes a few minutes to download the image and run `npm ci`. The Q&A history shares the real Postgres, so each test deletes the entry it creates.

### Problems and notes

- **Local server port gets EACCES.** Windows reserves port ranges for Hyper-V/WinNAT, including 50000–50059 and 50161–51215 (see section 3). If a process picks a random port that falls in these ranges, it reports `EACCES`. Check with `netsh interface ipv4 show excludedportrange protocol=tcp`. In this project every port is fixed in compose, so this error does not occur.
- **The browser page appears "hung" while streaming.** The server-side proxy of `ui` must disable compression (`compress: false` in `next.config.ts`) and must not buffer SSE. If the first step does not appear within 2 seconds, check with `curl.exe -N http://127.0.0.1:3000/api/ask`.
- **The Gemini key must not leak.** `ui` has no `env_file: .env`. Check with `docker compose exec ui printenv` (no `GEMINI`) and search for `AIza` in the page's static files.

## 6. Public trial link (Tailscale Funnel, D-28)

One-time setup (Tailscale free Personal plan):
1. Create a Tailscale account. In the admin console: **DNS** → enable MagicDNS and HTTPS Certificates; **Access controls** → Funnel → "Add Funnel to policy" (adds the `funnel` node attribute for `autogroup:member`).
2. **Settings → Keys** → generate an auth key (not tagged). Put it in `.env` as `TS_AUTHKEY=`.
3. Put a long random password in `.env` as `UI_PASSWORD=`. Give it to trial users by a private channel.
4. Start, then turn on Funnel once (the setting is kept in the `tailscale_state` volume):
   ```powershell
   docker compose up -d ui                              # picks up UI_PASSWORD
   docker compose --profile public up -d tailscale
   docker compose exec tailscale tailscale funnel --bg 3000
   docker compose exec tailscale tailscale funnel status   # shows https://vn-legal-agent.<tailnet>.ts.net
   ```
   DNS for a new Funnel name can take up to 10 minutes.

Day to day:
- Turn the link off: `docker compose stop tailscale`. On again: `docker compose --profile public up -d tailscale`.
- `tailscale` shares the network of `ui`. After `ui` is rebuilt or recreated, run `docker compose --profile public up -d --force-recreate tailscale`, or the link stops answering.
- Stop everything including the link: `docker compose --profile public down`.
- If `UI_PASSWORD` is empty, `tailscale` exits with "UI_PASSWORD is empty: refusing to start Funnel".
- Check the gate locally: `curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:3000/` gives 401 when a password is set, and 200 with `-u x:<password>`.
