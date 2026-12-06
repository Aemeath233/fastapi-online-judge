# FastAPI OJ

English · [简体中文](README.zh-CN.md)

FastAPI OJ is an online judge for programming practice and individual ACM-style contests. It includes a problem bank, an in-browser Monaco editor, sandboxed judging, submission history, user profiles, leaderboards, and an administration console. The application interface is in Simplified Chinese.

The backend uses FastAPI, SQLAlchemy, PostgreSQL, Redis, and Celery. The Vue 3 frontend uses TypeScript, Element Plus, and Vite. go-judge runs submissions in a separate sandbox, and Nginx serves the web application and API from the same origin.

See the [API contract](docs/API_CONTRACT.md), [operations guide](docs/OPERATIONS.md), and [problem package format](docs/PROBLEM_PACKAGE.md) for more detail. These guides are in Chinese. The [OpenAPI schema](docs/openapi.json) is also available.

## 1. Requirements

| Component | Version | Where to look |
| --- | --- | --- |
| Python | 3.12 | `backend/pyproject.toml`, `backend/uv.lock` |
| Node.js / pnpm | 22 / 10 | `frontend/pnpm-lock.yaml` |
| PostgreSQL | 17 | `deploy/compose.dev.yml` and `deploy/compose.test.yml` |
| Redis | 7 | Cache, rate limiting, and Celery broker and results |
| go-judge | v1.14.0 | Linux with cgroups via `deploy/judge`, or the native Windows binary for local development |
| Nginx | 1.27 | `deploy/nginx/oj.conf` |

On Windows, use `python -m app` to start the API. This entry point selects the event loop required by psycopg on Windows.

## 2. Local development

Run from the repository root on Linux.

```bash
docker compose -f deploy/compose.dev.yml up -d
```

On Windows, run from the repository root with Docker Engine installed in the Ubuntu WSL2 distribution.

```powershell
wsl -d Ubuntu -- docker compose -f deploy/compose.dev.yml up -d
```

Set up the database and create an administrator. The sample environment file points to PostgreSQL on port 5432 and Redis on port 6379.

```bash
cd backend
uv sync --frozen
cp .env.example .env
uv run alembic upgrade head
uv run python -m app.cli seed-demo
uv run python -m app.cli init-admin
```

Start the API, dispatcher, and worker in separate terminals, each from `backend/`.

```bash
uv run python -m app --host 127.0.0.1 --port 8000
uv run python -c "import asyncio; from app.judge.dispatcher import run_forever; asyncio.run(run_forever())"
uv run celery -A app.tasks.celery_app worker --pool=solo --loglevel=INFO
```

Start the frontend in another terminal from the repository root.

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

Open [the local app](http://127.0.0.1:5173). The API exposes `/api/v1/health/live` and `/api/v1/health/ready`. If go-judge is unavailable, the API still serves requests, and judging retries before returning `SE` (System Error). Admins can check the sandbox at `/admin/judge-health`.

### Import problems from ZIP

In the admin console, open **题目管理** (Problems) and select **导入整题 ZIP** (Import problem ZIP). Select or drop several ZIP files to import them in one batch. Valid packages publish immediately and are public by default. For each rejected ZIP, the dialog identifies the affected file or field and gives limits or a suggested correction where applicable. [Problem package format](docs/PROBLEM_PACKAGE.md)

Add images and downloadable files under `attachments/` and reference them from the Markdown statement. To add imported problems to one or more featured lists, copy the list IDs from **精选题单** (Featured Lists) and put them in `problem.json` as `"featured_list_ids": ["12", "34"]`, using IDs from your own site. Admins can edit list membership from the problem settings. Users' personal lists and favorites are visible only to their owners. [Example ZIP](frontend/public/examples/problem-package-v1.zip)

### Accounts and password recovery

Production sign-up requires email verification. Users sign in with their username. Existing users can verify an email address under account settings using their current password, then recover access with an emailed code. Only the account owner can see their email address in account settings.

Configure `EMAIL_CODE_SECRET` and `SMTP_*` in `deploy/.env.prod` and apply the production migrations. For local testing with an SMTP capture service, set `EMAIL_ACCOUNTS_ENABLED=true` in `backend/.env`. [Email operations](docs/OPERATIONS.md#9-邮件账号运维)

Administrators can search accounts, review roles and status, enable or disable accounts, and issue one-time password reset tokens at `/admin/users`.

- Disabling an account revokes all of its sessions. The user must sign in again after the account is enabled. The admin table omits the disable action for the signed-in administrator.
- A reset token is shown once in the confirmation flow and cleared when the dialog closes, the administrator leaves the page, or their session expires. Share it with the intended user over a secure channel.
- Users enter the token and choose a new password at `/reset-password`. A successful reset invalidates the old password and sessions. Used, expired, or invalid tokens return HTTP 422.
- A disabled account receives `ACCOUNT_DISABLED` at sign-in until an administrator enables it.
- CLI equivalents are available through `uv run python -m app.cli` using `disable-user`, `enable-user`, `issue-reset-token`, and `init-admin`.

### Practice progress and acceptance rate

Signed-in users can filter `/problems` by solved, attempted, or not started. Solved requires an effective AC. Attempted includes practice submissions waiting for a verdict or ending in `SE` when there is no effective AC. Progress is grouped by problem across versions, and combines with text, difficulty, and tag filters before pagination. Contest submissions are tracked separately.

The public acceptance rate counts effective practice verdicts of AC, WA, CE, TLE, MLE, OLE, and RE. It excludes pending submissions, system errors, contest submissions, and submissions by administrators or disabled accounts. For anonymous visitors, `my_practice_status` is `null`.

### Judging on Linux and Windows

Linux is the default judging platform. The development Compose stack exposes go-judge on `127.0.0.1:5050` and uses `dev-judge-token` by default. The worker reads configuration from `backend/.env` with process environment variables taking precedence. A Windows-hosted worker can use the Linux sandbox with the default `OJ_JUDGE_PLATFORM=linux`.

The Linux judge image supports C++17, Python 3, and Java 21. After applying migration `0010_java21` and rebuilding the judge image, enable Java 21 on the problem before publishing. Contests also need to allow Java 21 and use a problem version that supports it. Java submissions use `Main` in the default package as the entry point. A submission retains its original language profile for rejudging.

For native Windows development with C++17 and Python 3, download and extract the [go-judge v1.14.0 Windows amd64 release](https://github.com/criyle/go-judge/releases/tag/v1.14.0). Run the following command from the extraction directory.

```powershell
.\go-judge.exe -http-addr 127.0.0.1:5055 -auth-token win-judge-token -parallelism 2
```

Install MinGW-w64 with `g++.exe` and add it to `PATH` or set `OJ_WINDOWS_GPP` to its full path. Use `OJ_WINDOWS_PYTHON` to select a Python interpreter, or leave it unset to use the worker's interpreter. Set these values in `backend/.env` or in the process environment, then run the API, dispatcher, and worker on Windows.

```dotenv
JUDGE_URL=http://127.0.0.1:5055
JUDGE_AUTH_TOKEN=win-judge-token
OJ_JUDGE_PLATFORM=windows
```

The Windows execution profile uses `main.exe`, preserves raw output bytes, and supports interpreter paths containing spaces. Its resource limits rely on go-judge's native Windows controls. Use the Linux sandbox with cgroups for production.

### Preview the production frontend locally

```bash
cd frontend
pnpm build
pnpm exec vite preview --host 127.0.0.1 --port 8080
```

Vite preview proxies `/api` to port 8000 for local verification. Production uses Nginx.

## 3. Production deployment

### First deployment on Linux

From the repository root, copy the environment template and set the database password, `JUDGE_AUTH_TOKEN`, and `ALLOWED_ORIGINS` before starting Compose. If a reverse proxy terminates HTTPS, set `SESSION_COOKIE_SECURE=true` and include the public HTTPS origin in `ALLOWED_ORIGINS`.

```bash
cp deploy/.env.prod.example deploy/.env.prod
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod config --quiet
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d --build
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend \
  python -m app.cli init-admin
```

Compose runs `alembic upgrade head` in a dedicated `migrate` service before starting the API. The dispatcher, worker, and Nginx wait until the API is ready. Run the administrator setup after the API becomes healthy.

Use the same `up -d --build` command after updating the source. If migration fails, the API and its dependents wait. Inspect the migration logs, fix the underlying issue, and rerun Compose.

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps -a
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs migrate
```

- The production sandbox requires a privileged container and access to the host's cgroup namespace.
- On the default Compose network, the API trusts forwarded headers only from Nginx at `172.28.0.10`. When sharing a host with other installations, set `COMPOSE_SUBNET`, `NGINX_IP`, `FORWARDED_ALLOW_IPS`, and `HTTP_PORT` together. If an external TLS proxy sits in front of Nginx, configure real client IP handling for that proxy chain.
- The `testdata` volume is mounted read-write by the API and read-only by the worker. Nginx serves the SPA and proxies `/api/`. Unknown paths return 404, and private test data has no public route.
- Docker builds exclude environment files, dependencies, caches, local output, and backup artifacts from the build context. Use the tracked `deploy/.env.prod.example` as the starting point for server configuration.

### Update an existing Alibaba Cloud ECS installation

The PowerShell 7 updater uses Alibaba Cloud Workbench and WSL Docker. It targets an existing `/opt/fastapi-oj` installation and builds from a committed Git snapshot.

```powershell
.\deploy\ecs-update.ps1 -InstanceId i-your-instance-id -Region cn-beijing -PublicOrigin https://oj.example.com
```

`OJ_ECS_INSTANCE_ID` can supply the instance ID. Without `-PublicOrigin`, the updater checks readiness on the ECS instance. If you pass `-Revision`, run the launcher from that revision. Use the Linux Compose procedure for updates to Compose, sandbox build inputs, mounts, backup entry points, or Alembic migrations.

The updater checks available disk space, verifies checksums, creates a backup, and switches the images. It verifies API readiness, the worker, and a real judge run that outputs `42`. The probe requires Python, an active administrator, and a published problem snapshot. Failed validation restores the previous image configuration while keeping the current database and mounted data. The release directory contains `deploy.log`, `backup.log`, and `compose.ecs.rollback.yml`.

### Backups and database configuration

The production backend image includes `pg_dump`, `pg_restore`, and `psql`. Restore to a new database and a new directory inside the persistent test data volume before switching `POSTGRES_DB` and `TEST_DATA_DIR`. If you set `DATABASE_URL` explicitly, switch the database in that URL and update `TEST_DATA_DIR`. Keep the original database and test data available so you can switch back. [Backup and restore procedures](docs/OPERATIONS.md#7-备份与恢复)

The application builds its default connection URL from `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, and `POSTGRES_DB`, encoding reserved characters automatically. An explicit `DATABASE_URL` takes precedence and requires percent-encoding reserved characters in credentials. The PostgreSQL container expects the original password.

## 4. Tests

From the repository root on Linux, start the test services. They use separate PostgreSQL and Redis ports (15432 and 16379).

```bash
docker compose -p fastapi-oj-test -f deploy/compose.test.yml up -d
```

On Windows, run the equivalent command from the repository root.

```powershell
wsl -d Ubuntu -- docker compose -p fastapi-oj-test -f deploy/compose.test.yml up -d
```

Run the backend test suite. For the Linux integration test, start the development go-judge service first.

```bash
cd backend
uv run pytest -q tests tests_unit
# Linux go-judge integration test
OJ_REAL_JUDGE=1 uv run pytest -q tests/test_judge_real.py
```

For Windows integration tests, start the native go-judge instance on port 5055, then run from `backend/`.

```powershell
$env:OJ_WINDOWS_JUDGE="1"
$env:JUDGE_URL="http://127.0.0.1:5055"
$env:JUDGE_AUTH_TOKEN="win-judge-token"
uv run pytest -q tests/test_judge_windows.py
```

If pytest hits the Windows path-length limit (`WinError 206`), specify a short base directory such as `--basetemp C:\Temp\ojtest`.

Run the frontend checks from the repository root.

```bash
cd frontend
pnpm test
pnpm type-check
pnpm build
```

## 5. Repository layout

```text
backend/   FastAPI application, migrations, judging, and tests
frontend/  Vue 3 and TypeScript application
deploy/    Compose, Dockerfiles, Nginx, judge image, and backup scripts
docs/      API contract, OpenAPI schema, operations, and problem package format
```
