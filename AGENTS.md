# MaxKB-v3

MaxKB (Max Knowledge Brain) is an open-source platform for building enterprise AI agents with RAG pipelines, agentic workflows, and MCP tool-use capabilities.

## Agent Instructions

- This file is the shared source of repository instructions for all coding agents.
- For changes under `ui/`, read and follow `ui/AGENTS.md` before editing or reviewing frontend code.
- Keep tool-specific entry files such as `CLAUDE.md` small; shared project rules belong here or in the applicable nested `AGENTS.md`.

## Tech Stack

**Backend** — Python, Django, Django REST Framework, LangChain, LangGraph, Celery and uv.
See [pyproject.toml](pyproject.toml) for Python and dependency versions. `uv.lock` is committed and used with `uv sync --locked` in CI.

**Frontend** — Vue, TypeScript, Vite, Element Plus, Pinia and Vue Router.
See [ui/package.json](ui/package.json) for Node.js and dependency versions. `ui/package-lock.json` is committed and used with `npm ci` in CI.

**Infrastructure** — PostgreSQL with pgvector, Redis and optional Milvus for vector storage.

## Project Structure

```
apps/                    # Django backend
  application/           # AI agents, workflows, long-term memory
    workflow/            # workflow runtime, nodes, concurrency limits and run registry
  knowledge/             # Knowledge base, document and vector management
    models/              # split by domain: choices, knowledge, document, paragraph, embedding
    services/            # embedding recovery, orphan audit, vector consistency, assets
    vector/              # PGVector, MilvusVector and PG full-text helpers
    management/commands/ # audit_milvus_consistency and other knowledge operations
  chat/                  # Chat functionality & MCP integration
  models_provider/       # LLM provider framework
    models/              # provider persistence models
    serializers/         # model management serializers
    impl/                # per-provider integrations (OpenAI, Anthropic, Ollama, ...)
  common/                # Shared utilities, auth, caching, locale, middleware
    job/                 # APScheduler jobs (chat cleanup, orphan audit)
    management/commands/ # audit_orphan_data and shared service commands
  maxkb/                 # Django settings, URL routing, config validation, startup
  ops/celery/            # Celery app, HMAC signed serializer, heartbeat and task logs
  users/                 # User management
  tools/                 # Tool/function management
  folders/               # Workspace folder trees
  portal/                # Agent portal
  trigger/               # Scheduled and event triggers
  system_manage/         # System administration
  homepage/              # Workspace dashboard
  local_model/           # Local model service
  oss/                   # File storage and access control
ui/                      # Vue.js frontend
  src/
    api/                 # API client services
    views/               # Page views
      workflow/          # Full-screen workflow editor
    components/          # Vue components
    workflow-canvas/     # Workflow canvas and nodes
    locales/             # Built-in zh-CN/zh-Hant/en-US and external runtime locales (e.g. ja-JP)
  tests/                 # Vitest/node tests and Playwright tests/e2e
installer/               # Docker build scripts and startup scripts
main.py                  # Application entry point
```

## Development Setup

### Backend

For a standalone checkout, run backend commands from the community repository root. For an
integrated deployment, use the parent project's backend entry points and environment.
Both `main.py dev` and `main.py start` collect static files and apply pending migrations
before starting services.

```bash
uv sync --locked
uv run python main.py dev
uv run python apps/manage.py runserver 0.0.0.0:8080  # skip static collection and migrations
uv run python apps/manage.py migrate                 # apply migrations only
uv run python main.py dev local_model                # local model development server
```

### Frontend

Follow [the frontend validation rules](ui/AGENTS.md#验证) and [command reference](ui/README.md).
From `ui/`, run `npx eslint <changed-files>` and `npm run type-check` for Vue or TypeScript changes.
Run the relevant production builds for changes that affect an entry point or its build.

```bash
cd ui
npm ci
npm run dev        # Admin dev server
npm run chat       # Chat dev server
npm run build      # Admin production build
npm run build-chat # Chat production build
npm run format     # Prettier
```

### Service Management

```bash
uv run python main.py start all -d   # web + celery
uv run python main.py start web -d   # web only
uv run python main.py start task -d  # celery worker
```

### Docker

```bash
docker build -f installer/Dockerfile -t maxkb:latest .
```

## Configuration

Key environment variables (see `.env`):

| Variable | Description |
| --- | --- |
| `MAXKB_DB_HOST` / `MAXKB_DB_PORT` | PostgreSQL connection |
| `MAXKB_DB_NAME` / `MAXKB_DB_USER` / `MAXKB_DB_PASSWORD` | PostgreSQL credentials |
| `MAXKB_REDIS_HOST` / `MAXKB_REDIS_PORT` / `MAXKB_REDIS_PASSWORD` | Redis connection |
| `MAXKB_ALLOWED_HOSTS` / `MAXKB_SECRET_KEY` | Required explicit hosts and secret in production |
| `MAXKB_SERVE_STATIC_FILES` | Set `false` when Nginx/CDN serves collected static assets |
| `MAXKB_EXTERNAL_LOCALE_PATH` | External locale package directory (e.g. `ja-JP` folder or ZIP) |
| `MAXKB_CELERY_WORKER_CONCURRENCY` | Celery worker concurrency (default 5, 1-1024) |
| `MAXKB_WORKER_HEARTBEAT_DIR` | Worker ready/heartbeat marker directory (default `PROJECT_DIR/tmp`) |
| `MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEY` | Primary Celery HMAC key |
| `MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEYS` / `..._PREVIOUS_KEYS` | Comma-separated key rotation verification keys |
| `MAXKB_METRICS_TOKEN` | Bearer token for `/metrics` when scraped from non-loopback clients |
| `MAXKB_WORKFLOW_MAX_CONCURRENT_RUNS` / `..._PER_WORKSPACE` | Workflow concurrency limits (default 32 / 8) |
| `MAXKB_WORKFLOW_RUN_TIMEOUT_SECONDS` / `..._NODE_TIMEOUT_SECONDS` | Workflow run/node deadlines (default 1800 / 600) |
| `MAXKB_ORPHAN_AUTO_CLEAN` | Set `1`/`true` to let the daily orphan audit delete safe orphans |
| `MAXKB_VECTOR_STORE_NAME` / `MAXKB_MILVUS_URI` / `MAXKB_MILVUS_TOKEN` | Vector store selection and Milvus connection |

Settings files:

- `apps/maxkb/conf.py` — main config manager (reads env vars and validates production security)
- `apps/maxkb/settings/base/web.py` — Django settings
- `apps/maxkb/settings/lib.py` — Celery/Redis settings

## Testing

```bash
cd apps && python manage.py test --top-level-directory .
cd apps && python manage.py test knowledge.tests.retrieval
cd apps && python manage.py test knowledge.tests.retrieval.test_vector_metadata
```

Keep backend tests in each app's `tests/` package with `test_*.py` modules. Apps with a single
legacy `tests.py` can be converted when adding more modules. Knowledge tests are grouped into
`documents/`, `imports/`, `assets/`, `retrieval/`, and `sync/`; knowledge-base creation and editing
tests live in `tests/test_knowledge.py`. Every test directory needs an `__init__.py`; keep it free
of test imports to avoid duplicate discovery. Shared test fixtures belong in helper modules,
not in another test module.

```bash
npm --prefix ui run test          # node test runner + Vitest
npm --prefix ui run type-check    # vue-tsc
npm --prefix ui run test:e2e      # Playwright smoke test (requires Chromium)
uv run --with pip-audit pip-audit # backend dependency audit
npm --prefix ui audit --omit=dev --audit-level=high # frontend dependency audit
```

## Operational Commands

```bash
uv run --directory apps python manage.py audit_orphan_data --json
uv run --directory apps python manage.py audit_orphan_data --delete
uv run --directory apps python manage.py audit_milvus_consistency --repair --json
uv run --directory apps python manage.py audit_milvus_consistency --knowledge-id <uuid> --rebuild
```

- `GET /healthz` checks the database and cache and returns 200/503 without exposing secrets.
- `GET /metrics` exposes process workflow gauges/counters in Prometheus text format. Non-loopback scrapes require `Authorization: Bearer <MAXKB_METRICS_TOKEN>`.
- Logs pass through `SensitiveDataFilter`, masking passwords, tokens, API keys and URL credentials; Celery task logs use JSON-only consumers.

## Code Style

- Python: Ruff linter, line length 120 (`pyproject.toml`)
- TypeScript/Vue: ESLint + Prettier (`ui/`)
- Migrations in `apps/*/migrations/`

## Key Concepts

- **Knowledge Base**: Documents are chunked, embedded, and stored in PostgreSQL with pgvector for semantic search. Optional Milvus mirrors embedding vectors while PostgreSQL remains the metadata source of truth; use `audit_milvus_consistency` to reconcile them.
- **Applications/Agents**: Built on top of knowledge bases; support workflow-based and RAG-based configurations.
- **Models Provider**: Abstraction layer in `apps/models_provider/` supporting 10+ LLM providers via LangChain.
- **MCP**: Model Context Protocol tools integrated via `langchain-mcp-adapters` in `apps/chat/mcp/`.
- **Task Queue**: Heavy document processing runs async via Celery workers with HMAC-signed serialization and configurable concurrency.

## Internationalization

Built-in translations live in `apps/locales/` (`zh_CN`, `en_US`, `zh_Hant`, `ja_JP`) and `ui/src/locales/` (`zh-CN`, `en-US`, `zh-Hant`, `ja-JP`). Japanese includes Element Plus/Day.js/Markdown editor locales and `html[lang^='ja']` font/line-height/line-break typography rules. Additional languages are deployed as external language packs through `MAXKB_EXTERNAL_LOCALE_PATH`; each folder or ZIP contains a `.po` catalog and a `<locale>.json` bundle with a `lang` display name. See `ui/src/locales/LOCALE_README.md`.
