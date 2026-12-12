# 03. DevOps, Delivery, Testing, and AI-Assisted Workflow

> Scope of this section: repository layout, Git and CI/CD, environment and secret management, local development, deployment topology, AI-assisted development (Task 4), testing, security, the delivery plan to the 2026-12-13 deadline, submission package, interview preparation (Task 5), and risks.
>
> Planning date: 2026-12-11. Submission deadline: 2026-12-13 via Google Form. Remaining budget: about 2.5 working days. Every decision below favours a small, working, deployed product over a large, half-finished one.

---

## 3.1 Monorepo Layout

One repository holds every deployable unit. That keeps the OpenAPI contract, the database schema, and the scrapers versioned together, so a single PR can change an endpoint, regenerate the TypeScript client, and update the UI in one reviewable diff. JavaScript packages use **pnpm workspaces** (with Turborepo for cached `lint`, `typecheck` and `build`). Python packages use a **uv workspace**. `apps/worker` declares `apps/api` as a path dependency, so the SQLAlchemy models and DB session factory live in one place only.

```text
bpower-pricecompare/
├── .github/
│   ├── workflows/                 # ci.yml, deploy.yml, codegen-check.yml, scrape-fallback.yml
│   ├── pull_request_template.md   # checklist: tests, migration, env vars, AI usage note
│   └── dependabot.yml             # weekly pip / npm / actions updates
├── apps/
│   ├── web/                       # Next.js 14 (App Router) + TS + Tailwind + shadcn/ui, deployed to Vercel
│   │   ├── src/app/(public)/      # landing, price comparison search, product detail
│   │   ├── src/app/(customer)/    # cart, checkout, orders
│   │   ├── src/app/(vendor)/      # vendor dashboard: products, inventory, orders, settlements
│   │   ├── src/app/(admin)/       # admin: vendors, categories, commissions, scraper status
│   │   ├── src/components/        # shadcn/ui primitives + domain components (PriceCard, PlatformBadge)
│   │   ├── src/lib/               # api client wrapper, auth helpers, formatters (INR, relative time)
│   │   ├── e2e/                   # Playwright smoke tests for the web app
│   │   └── .env.example           # NEXT_PUBLIC_* and build-time vars only
│   ├── api/                       # FastAPI + Pydantic v2 + SQLAlchemy 2 async, deployed to Render (Docker)
│   │   ├── app/api/v1/            # routers: auth, products, compare, vendors, orders, payments, admin
│   │   ├── app/core/              # settings (pydantic-settings), security (JWT, hashing), RBAC deps, logging
│   │   ├── app/db/                # async engine, session dependency, base metadata
│   │   ├── app/models/            # ORM entities (Users, Vendors, Products, ... Platforms)
│   │   ├── app/schemas/           # Pydantic request/response models
│   │   ├── app/services/          # business logic: checkout split, commission, settlement, compare
│   │   ├── app/ai/                # Claude client: NL search parsing, smart basket
│   │   ├── alembic/               # migration env + versions/
│   │   ├── scripts/               # seed.py (vendors, products, demo users), export_openapi.py
│   │   ├── tests/                 # unit/ and integration/ (pytest + httpx against test DB)
│   │   ├── Dockerfile
│   │   └── .env.example
│   ├── worker/                    # Celery worker + Beat; scrapers and matching, deployed to Render
│   │   ├── worker/celery_app.py   # Celery config, queues (scrape, default), Beat schedule
│   │   ├── worker/adapters/       # one adapter per platform: blinkit, zepto, instamart, mock
│   │   ├── worker/matching/       # normalisation, unit parsing, rapidfuzz matcher, Claude tie-break
│   │   ├── worker/tasks/          # refresh_platform_prices, rematch_products, expire_stale
│   │   ├── worker/politeness/     # robots.txt cache, per-host token bucket, backoff
│   │   ├── tests/fixtures/        # recorded HTML/JSON responses per platform (no live calls in CI)
│   │   ├── Dockerfile             # Playwright base image, Chromium only
│   │   └── .env.example
│   └── mobile/                    # Expo React Native (post-deadline; README placeholder only)
├── packages/
│   └── shared/                    # OpenAPI-generated TS client and types consumed by web (and mobile later)
│       ├── openapi.json           # exported from FastAPI, committed, drift-checked in CI
│       └── src/                   # generated client (openapi-typescript + openapi-fetch)
├── infra/
│   ├── docker-compose.yml         # postgres, redis, api, worker, beat, web for local dev
│   ├── docker-compose.test.yml    # ephemeral postgres + redis for integration tests
│   ├── render.yaml                # Render blueprint: api (web service) + worker (worker service)
│   └── scripts/                   # wait-for-db, smoke.sh
├── docs/
│   ├── architecture/              # rendered sections of this plan
│   ├── adr/                       # ADR-0001 FastAPI, ADR-0002 Celery, ADR-0003 matching, ADR-0004 scraping policy
│   └── diagrams/                  # mermaid sources + exported PNG for README
├── AI_USAGE.md                    # prompt log: prompts, accepted/rejected output, AI bugs caught
├── README.md                      # submission-facing documentation
├── justfile                       # cross-platform task runner (works on Windows, macOS, Linux)
├── pnpm-workspace.yaml
├── pyproject.toml                 # uv workspace root; ruff + mypy config
└── .gitignore                     # .env*, except .env.example; node_modules, .venv, __pycache__
```

---

## 3.2 Git Branching Workflow and Commit Convention

With one developer and 2.5 days, a full GitFlow (`develop`, `release/*`, `hotfix/*`) would be ceremony without benefit. The plan uses **trunk-based development with short-lived feature branches**: `main` is protected and always deployable; every change arrives through a PR from `feature/*`, `fix/*` or `chore/*`; CI must be green before a squash merge; a merge to `main` triggers automatic deployment. A `develop` branch is optional and is only introduced if a stable demo URL must be frozen while risky work continues.

Even as a solo developer, opening PRs matters for Task 4. PRs produce a visible review trail, Vercel preview URLs, and CI history that an evaluator can inspect.

```mermaid
flowchart LR
    M["main (protected, always deployable)"] --> B["git switch -c feature/price-compare"]
    B --> C["Small commits<br/>Conventional Commits"]
    C --> P["git push + open PR"]
    P --> PV["Vercel preview deployment<br/>per PR"]
    P --> CI["CI checks<br/>ruff, mypy, pytest<br/>eslint, tsc, next build<br/>openapi drift, docker build"]
    CI --> G{"All checks green<br/>and self-review done?"}
    G -->|"no"| C
    G -->|"yes"| SQ["Squash merge into main"]
    SQ --> D["deploy.yml on push to main"]
    D --> MIG["alembic upgrade head<br/>against production DB"]
    MIG --> R["Render deploy hooks<br/>api + worker"]
    MIG --> V["Vercel production deploy"]
    R --> S["Smoke tests<br/>healthz, readyz, Playwright"]
    V --> S
    S -->|"fail"| RB["Rollback: redeploy previous build<br/>open fix/* branch"]
    S -->|"pass"| OK["Live URLs updated"]
    D -.->|"optional"| DEV["develop branch<br/>only if a frozen demo is needed"]
```

**Branch protection on `main`:** require PR, require the `ci` status checks, disallow force push, linear history (squash merge).

**Conventional Commits format:** `type(scope): imperative summary`, where type is one of `feat`, `fix`, `chore`, `build`, `ci`, `test`, `docs`, `refactor`, `perf`. A footer `AI-Assisted: claude-sonnet (reviewed)` is added when a commit contains substantial generated code, which links commits to the prompt log in `AI_USAGE.md`.

Ten example commits in build order:

| # | Commit message | Build phase |
|---|---|---|
| 1 | `chore(repo): scaffold pnpm and uv monorepo with web, api, worker apps` | Scaffold |
| 2 | `build(infra): add docker-compose for postgres, redis, api, worker, beat, web` | Local dev |
| 3 | `feat(db): add core SQLAlchemy models and initial Alembic migration` | Task 3 |
| 4 | `feat(auth): add JWT login and role-based guards for customer, vendor, admin` | Task 3 |
| 5 | `feat(worker): add Blinkit and Zepto adapters with recorded fixtures and polite rate limiter` | Task 1 |
| 6 | `feat(matching): add rapidfuzz matcher with brand and unit normalisation` | Task 1 |
| 7 | `feat(api): add /compare endpoint with filters, sorting and lowest-price flag` | Task 1 |
| 8 | `feat(web): add price comparison page with platform cards and stale-data badge` | Task 1 |
| 9 | `feat(orders): split checkout into vendor sub-orders and record commissions` | Task 2 |
| 10 | `ci: add deploy workflow with alembic migration, Render hooks and smoke tests` | Task 4 |

Fixes discovered along the way stay in the same convention, for example `fix(orders): lock inventory rows during checkout to prevent oversell`. These "fix" commits are deliberately kept visible because they demonstrate debugging of AI-generated code.

---

## 3.3 CI/CD Pipeline (GitHub Actions)

The pipeline has two stages. **CI** runs on every PR and push and must be fast: under about 6 minutes, using caching for pnpm, uv and Playwright browsers. **CD** runs only on `main` and is ordered so that migrations apply before new code starts. Migrations follow an expand/contract discipline, so the old code keeps working against the new schema during the deploy window.

```mermaid
flowchart TD
    T["Trigger<br/>pull_request or push to main"] --> SPLIT["Run jobs in parallel"]

    subgraph PY["Job: python (api + worker)"]
        P1["uv sync (cached)"] --> P2["ruff check + ruff format --check"]
        P2 --> P3["mypy --strict on app and worker"]
        P3 --> P4["pytest unit + integration<br/>service containers: postgres 16, redis 7"]
        P4 --> P5["alembic upgrade head then downgrade -1<br/>migration sanity on test DB"]
    end

    subgraph JS["Job: web"]
        W1["pnpm install (cached)"] --> W2["eslint"]
        W2 --> W3["tsc --noEmit"]
        W3 --> W4["next build"]
    end

    subgraph CG["Job: contract"]
        C1["export openapi.json from FastAPI"] --> C2["regenerate packages/shared client"]
        C2 --> C3{"git diff empty?"}
    end

    SPLIT --> P1
    SPLIT --> W1
    SPLIT --> C1

    P5 --> DB["docker build api + worker<br/>(no push on PRs)"]
    W4 --> GATE{"Branch is main?"}
    DB --> GATE
    C3 -->|"yes"| GATE
    C3 -->|"no"| FAIL["Fail: client out of date"]

    GATE -->|"no (PR)"| DONE["Report status to PR"]
    GATE -->|"yes"| MIG["alembic upgrade head<br/>PROD_DATABASE_URL secret"]
    MIG --> DR["Trigger Render deploy hooks<br/>api and worker"]
    MIG --> DV["Vercel production deploy<br/>(Git integration)"]
    DR --> WAIT["Poll /readyz until 200<br/>timeout 5 min (cold start)"]
    WAIT --> SM["Smoke tests<br/>curl /healthz, /api/v1/compare?q=milk<br/>Playwright smoke on web URL"]
    DV --> SM
    SM -->|"pass"| LIVE["Deployment complete"]
    SM -->|"fail"| ALERT["Job fails, Sentry release marked bad<br/>manual rollback in Render/Vercel"]
```

**Workflow files**

| File | Trigger | Purpose |
|---|---|---|
| `.github/workflows/ci.yml` | `pull_request`, `push` | Lint (ruff, eslint), type-check (mypy, tsc), pytest with Postgres/Redis service containers, `next build`, Docker build of api and worker |
| `.github/workflows/codegen-check.yml` | `pull_request` on `apps/api/**`, `packages/shared/**` | Export OpenAPI, regenerate TS client, fail on drift (can be merged into `ci.yml` as a job) |
| `.github/workflows/deploy.yml` | `push` to `main`, `workflow_dispatch` | `alembic upgrade head`, Render deploy hooks, wait for readiness, smoke tests |
| `.github/workflows/scrape-fallback.yml` | `schedule` (every 6 h), `workflow_dispatch` | Optional: calls an authenticated admin endpoint to enqueue a refresh if the hosted Beat process is unavailable on the free tier |
| `.github/dependabot.yml` | weekly | Dependency update PRs |

Vercel builds the web app through its native Git integration, which gives preview URLs per PR at no cost. The Actions pipeline does not duplicate that build; it only waits for it and smoke-tests the result.

---

## 3.4 Environment Variable and Secret Management

**Principles**

1. **Never commit secrets.** `.gitignore` excludes `.env`, `.env.*` and allows only `.env.example`. A `gitleaks` pre-commit hook and the GitHub secret-scanning push protection act as a second line of defence.
2. **One `.env.example` per app** (`apps/web`, `apps/api`, `apps/worker`), listing every variable with a safe placeholder and a comment. Onboarding means `cp .env.example .env` and nothing more for local dev, because local defaults point at docker-compose services.
3. **Typed, fail-fast config.** API and worker load settings with `pydantic-settings`. Secrets are typed as `SecretStr` so they never appear in logs or `repr`, and a missing required variable crashes the process at startup instead of at first use.
4. **Per-platform secret stores:** Vercel Project Environment Variables (separate Preview and Production scopes), Render Environment Groups (one group shared by api and worker), GitHub Actions Secrets for deploy-time values only.
5. **Browser exposure rule:** anything prefixed `NEXT_PUBLIC_` is shipped to the browser. Only public identifiers (API URL, Razorpay key id, Sentry DSN) may use that prefix.

```python
# apps/api/app/core/config.py (illustrative)
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: Literal["local", "test", "preview", "production"] = "local"
    database_url: PostgresDsn
    redis_url: str
    jwt_secret_key: SecretStr
    razorpay_key_secret: SecretStr
    anthropic_api_key: SecretStr | None = None   # AI features degrade gracefully when absent
    cors_origins: list[AnyHttpUrl] = []
```

**Variable inventory**

| Name | Used by | Example | Secret? |
|---|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | web | `http://localhost:8000/api/v1` | No |
| `NEXT_PUBLIC_APP_ENV` | web | `local` / `preview` / `production` | No |
| `NEXT_PUBLIC_RAZORPAY_KEY_ID` | web | `rzp_test_XXXXXXXXXXXX` | No (public key id) |
| `NEXT_PUBLIC_SENTRY_DSN` | web | `https://abc@o0.ingest.sentry.io/1` | No |
| `SENTRY_AUTH_TOKEN` | web (build, source maps) | `sntrys_...` | Yes |
| `APP_ENV` | api, worker | `production` | No |
| `LOG_LEVEL` | api, worker | `INFO` | No |
| `DATABASE_URL` | api, worker | `postgresql+asyncpg://postgres:postgres@localhost:5432/bpower` | Yes |
| `DATABASE_POOL_SIZE` | api, worker | `5` | No |
| `REDIS_URL` | api, worker, beat | `redis://localhost:6379/0` (prod: `rediss://default:***@xxx.upstash.io:6379?ssl_cert_reqs=CERT_REQUIRED`) | Yes |
| `CELERY_BROKER_URL` | worker, beat | defaults to `REDIS_URL` | Yes |
| `CELERY_RESULT_BACKEND` | worker | defaults to `REDIS_URL` with db `/1` | Yes |
| `JWT_SECRET_KEY` | api | 64 random hex chars | Yes |
| `JWT_ALGORITHM` | api | `HS256` | No |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | api | `30` | No |
| `REFRESH_TOKEN_EXPIRE_DAYS` | api | `7` | No |
| `CORS_ORIGINS` | api | `["http://localhost:3000","https://bpower.vercel.app"]` | No |
| `RATE_LIMIT_DEFAULT` | api | `60/minute` | No |
| `RATE_LIMIT_LOGIN` | api | `5/minute` | No |
| `RAZORPAY_KEY_ID` | api | `rzp_test_XXXXXXXXXXXX` | No |
| `RAZORPAY_KEY_SECRET` | api | `********` | Yes |
| `RAZORPAY_WEBHOOK_SECRET` | api | `whsec_local_dev` | Yes |
| `DEFAULT_COMMISSION_RATE` | api | `0.10` | No |
| `ANTHROPIC_API_KEY` | api, worker | `sk-ant-...` | Yes |
| `ANTHROPIC_MODEL` | api, worker | `claude-sonnet-4-x` (configurable) | No |
| `SENTRY_DSN` | api, worker | `https://def@o0.ingest.sentry.io/2` | No (but keep out of logs) |
| `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` | api (seed script) | `admin@demo.local` / `********` | Yes (password) |
| `SCRAPER_MODE` | worker | `fixture` (local, CI) / `live` / `mock` | No |
| `SCRAPER_USER_AGENT` | worker | `BPowerPriceBot/0.1 (+https://github.com/<user>/<repo>)` | No |
| `SCRAPER_MIN_DELAY_SECONDS` | worker | `5` | No |
| `SCRAPER_MAX_CONCURRENCY` | worker | `1` | No |
| `SCRAPE_INTERVAL_MINUTES` | beat | `360` | No |
| `DEFAULT_PINCODE` | worker | `560001` | No |
| `PRICE_STALE_AFTER_MINUTES` | api, worker | `720` | No |
| `MATCH_AUTO_ACCEPT` / `MATCH_REVIEW_FLOOR` | worker | `90` / `75` | No |
| `PLAYWRIGHT_HEADLESS` | worker | `true` | No |
| `RENDER_DEPLOY_HOOK_API` | GitHub Actions | `https://api.render.com/deploy/srv-...?key=...` | Yes |
| `RENDER_DEPLOY_HOOK_WORKER` | GitHub Actions | `https://api.render.com/deploy/srv-...?key=...` | Yes |
| `PROD_DATABASE_URL` | GitHub Actions (migrate job) | Supabase session-pooler URL | Yes |
| `SMOKE_API_URL` / `SMOKE_WEB_URL` | GitHub Actions | `https://bpower-api.onrender.com` | No |

**Supabase connection note:** the runtime uses the Supabase pooler. If the transaction-mode pooler (port 6543) is used with asyncpg, prepared statement caching must be disabled (`statement_cache_size=0` in `connect_args`). Alembic migrations use the session-mode or direct connection so DDL runs in a normal session.

---

## 3.5 Local Development

Local development is a single `just up`. The worker defaults to `SCRAPER_MODE=fixture`, so a fresh clone works offline and never contacts third-party sites unless the developer opts in.

```mermaid
flowchart LR
    DEVB["Developer browser"] --> WEB["web<br/>Next.js dev server<br/>:3000"]
    WEB -->|"REST /api/v1"| API["api<br/>uvicorn --reload<br/>:8000 (Swagger at /docs)"]
    API --> PG[("postgres:16<br/>:5432<br/>volume pgdata")]
    API --> RD[("redis:7<br/>:6379")]
    MIGR["migrate (one-shot)<br/>alembic upgrade head + seed"] --> PG
    BEAT["beat<br/>celery beat<br/>schedule source"] -->|"enqueue tasks"| RD
    RD -->|"consume"| WRK["worker<br/>celery worker -Q scrape,default<br/>Playwright Chromium"]
    WRK --> PG
    WRK --> FIX["tests/fixtures<br/>(SCRAPER_MODE=fixture)"]
    WRK -.->|"only when SCRAPER_MODE=live"| EXT["Permitted platform endpoints"]
    API -.->|"optional"| CLAUDE["Claude API"]

    subgraph COMPOSE["infra/docker-compose.yml"]
        WEB
        API
        PG
        RD
        MIGR
        BEAT
        WRK
    end
```

`api`, `worker` and `beat` depend on `migrate` completing successfully (`depends_on: condition: service_completed_successfully`), and `migrate` depends on Postgres being healthy (`pg_isready` healthcheck). Source folders are bind-mounted for hot reload.

**Task runner commands (`justfile`; `just` runs natively on Windows)**

| Command | What it does |
|---|---|
| `just setup` | `uv sync`, `pnpm install`, `playwright install chromium`, copy `.env.example` files where `.env` is missing |
| `just up` / `just down` | Start or stop the full compose stack |
| `just logs svc=api` | Tail logs of one service |
| `just migrate` | `alembic upgrade head` |
| `just revision m="add commissions"` | `alembic revision --autogenerate -m ...` (always review the generated file) |
| `just seed` | Load demo users (customer, two vendors, admin), categories, at least 10 products, platform prices |
| `just scrape platform=blinkit` | Enqueue one refresh task immediately |
| `just codegen` | Export `openapi.json` and regenerate `packages/shared` |
| `just lint` / `just typecheck` | ruff + eslint / mypy + tsc |
| `just test` | pytest (unit + integration) against `docker-compose.test.yml` |
| `just e2e` | Playwright smoke tests against `localhost:3000` |
| `just ci` | Everything CI runs, locally, before pushing |

---

## 3.6 Deployment Topology and Environments

```mermaid
flowchart LR
    U["Users<br/>customer, vendor, admin"] --> VER["Vercel<br/>Next.js web (edge CDN)"]
    VER -->|"HTTPS REST"| RAPI["Render web service<br/>FastAPI in Docker<br/>/healthz /readyz"]
    RAPI --> SUP[("Supabase<br/>PostgreSQL 16<br/>pooler")]
    RAPI --> UPS[("Upstash Redis<br/>broker, cache, rate-limit store")]
    RW["Render worker service<br/>Celery worker + embedded Beat"] --> UPS
    RW --> SUP
    RW -.->|"polite, permitted only"| PLAT["Grocery platforms"]
    RZP["Razorpay test mode"] -->|"signed webhook"| RAPI
    RAPI --> ANT["Claude API"]
    RAPI --> SEN["Sentry"]
    RW --> SEN
    VER --> SEN
    UP["Uptime monitor<br/>pings /healthz every 5 min"] --> RAPI
    GHA["GitHub Actions"] -->|"migrate + deploy hooks"| RAPI
    GHA -->|"cron fallback refresh"| RAPI
```

| Aspect | Local | Preview | Production |
|---|---|---|---|
| Trigger | `just up` | Every PR (Vercel) | Merge to `main` |
| Web | Next.js dev server, :3000 | Vercel preview URL per PR | Vercel production domain |
| API | uvicorn --reload in compose | Points at production API (seeded demo data); separate Render staging service only if time permits | Render web service (Docker) |
| Worker / Beat | Separate compose containers | Not deployed | One Render worker running `celery worker -B` (embedded Beat, single instance) |
| Database | Postgres 16 container | Shared with production (read-mostly demo) | Supabase Postgres 16 |
| Redis | Redis 7 container | Shared | Upstash Redis (TLS `rediss://`) |
| Scraper mode | `fixture` | n/a | `live` for permitted sources, else `mock` adapter |
| Payments | Razorpay test keys | Razorpay test keys | Razorpay test keys (no live mode for this assignment) |
| Secrets source | `.env` files | Vercel Preview scope | Vercel Production scope, Render Environment Group |
| Observability | Console JSON logs | Sentry (env=preview) | Sentry (env=production), uptime monitor |

**Free-tier realities:** Render free web services sleep after a period of inactivity and take tens of seconds to wake. The demo plan pre-warms the API before recording and before submission, and an uptime pinger keeps it warm during the evaluation window. Render background workers are not part of its free plan. If paying for the smallest instance is not acceptable, the fallback is the `scrape-fallback.yml` GitHub Actions cron that calls an authenticated admin endpoint which runs the refresh inline for a small product set. Current plan limits must be re-checked on the provider pages at deploy time.

**Scaling notes (for the write-up and interview, not for implementation this week)**

- The API is stateless (JWT, no server sessions), so it scales horizontally behind Render's load balancer. Rate-limit state moves to Redis (`slowapi` with `storage_uri=REDIS_URL`) once there is more than one instance.
- Read-heavy comparison queries are cached in Redis by normalised query and pincode, with a short TTL (5 minutes), and invalidated when a refresh task writes new prices.
- Celery queues are split: `scrape` (Playwright, memory-heavy, concurrency 1 to 2, per-host token bucket) and `default` (matching, settlements, emails). They can scale independently.
- Postgres: indexes on `product_prices(product_id, platform_id, scraped_at DESC)`, trigram index on product names for search, connection pooling through the Supabase pooler. Price history can be partitioned by month if it grows.
- Beat must remain a single instance to avoid duplicate schedules. Tasks are idempotent (upsert keyed on platform listing id and scrape window) so a duplicate run is harmless.

**Health checks**

| Endpoint / signal | Checks | Used by |
|---|---|---|
| `GET /healthz` | Process is up; no dependencies touched | Render liveness, uptime monitor |
| `GET /readyz` | `SELECT 1` on DB, Redis `PING`, Alembic head matches code | Deploy workflow wait step, Render health check path |
| Worker heartbeat | Beat writes `heartbeat:beat` key with TTL; each scrape run writes `scrape:last_run:{platform}` | Admin "Scraper status" page, `/readyz?deep=1` |
| `celery inspect ping` | Worker responsiveness | Manual / container healthcheck |

**Logging and monitoring:** `structlog` emits JSON logs with `timestamp` (UTC ISO-8601), `level`, `request_id`, `user_id`, `route`, `latency_ms`. A middleware generates `X-Request-ID` and propagates it into Celery task headers, so an API call and the task it enqueued can be correlated. Sentry SDKs are enabled for FastAPI, Celery and Next.js with the release set to the Git SHA, so errors map to commits. Scraper runs log a summary line per platform (items fetched, matched, unmatched, HTTP status distribution, duration), which feeds the admin status page.

---

## 3.7 AI-Assisted Development Workflow (Task 4)

The brief explicitly allows AI-generated code, provided the candidate understands and can explain every important component. The workflow is designed to produce that evidence: every significant generation is preceded by a written spec, reviewed line by line, covered by a test, and recorded in `AI_USAGE.md`.

**Planner/executor agent split**

| Role | Model class | Used for | Output |
|---|---|---|---|
| Planner | Opus-class model (deep reasoning) | Architecture, data model, API contract, trade-off analysis, task decomposition, reviewing risky diffs (checkout, payments, auth) | This architecture plan, ADRs, per-feature spec files, review comments |
| Executor | Sonnet-class model in a coding agent (Claude Code / Cursor) | Implementing one scoped task at a time against a spec: routers, models, components, tests, migrations | Code diffs on a feature branch |
| Human (candidate) | n/a | Owns decisions, reads every diff, runs tests, debugs, writes commit messages, records the log | Merged, understood code |

Separating the roles keeps the expensive reasoning model on decisions that are costly to get wrong, and keeps the fast model on well-bounded tasks where a precise spec limits drift. A `CLAUDE.md` (or `.cursorrules`) at the repo root gives the executor durable context: stack, folder conventions, "use `Decimal` for money", "all timestamps `timezone=True`", "no lazy loading in async code", "never add scraping evasion".

```mermaid
flowchart TD
    SPEC["1. Spec<br/>Planner writes a task card:<br/>goal, files, contract, acceptance tests"] --> PROMPT["2. Prompt<br/>Executor gets spec + CLAUDE.md rules<br/>+ relevant files only"]
    PROMPT --> GEN["3. Generate<br/>Executor proposes a diff<br/>on a feature branch"]
    GEN --> REV["4. Review<br/>Candidate reads every line<br/>checks queries, transactions, types, security"]
    REV -->|"reject or revise"| PROMPT
    REV -->|"accept"| TEST["5. Test<br/>just lint, just typecheck, just test<br/>new test for the acceptance criteria"]
    TEST -->|"red"| DBG["6. Debug<br/>reproduce, read traceback,<br/>fix by hand or targeted prompt"]
    DBG --> TEST
    TEST -->|"green"| LOG["7. Log<br/>append entry to AI_USAGE.md"]
    LOG --> COMMIT["8. Commit<br/>Conventional Commit + AI-Assisted footer<br/>push, PR, CI"]
    COMMIT --> RISK{"Risky area?<br/>payments, auth, checkout"}
    RISK -->|"yes"| PREV["Planner review of the PR diff"]
    RISK -->|"no"| NEXT["Next task card"]
    PREV --> NEXT
```

**`AI_USAGE.md` structure (one entry per significant generation)**

| Field | Example |
|---|---|
| ID / date | `AI-07`, 2026-12-12 15:10 |
| Tool / role | Claude Code, executor (Sonnet-class) |
| Task card | `orders: split cart into vendor sub-orders` |
| Prompt (abridged) | "Implement `CheckoutService.place_order` per spec S-09 ..." |
| Accepted | Service skeleton, Pydantic schemas, router wiring |
| Rejected / rewritten | Float arithmetic for commission (replaced with `Decimal` + `ROUND_HALF_UP`); stock decrement outside a transaction |
| Bugs found | See B-2 below |
| Verification | `test_checkout_concurrent_last_unit`, `test_commission_rounding` |
| Commit | `a1b2c3d fix(orders): lock inventory rows during checkout` |

**Three concrete AI-introduced bugs, how they were caught, and the fix**

| ID | Bug typically introduced by AI code | How it is caught | Fix |
|---|---|---|---|
| B-1 | **N+1 queries on the comparison endpoint.** In async SQLAlchemy, implicit lazy loading raises `MissingGreenlet`; the generated "fix" loops over products and awaits a separate query for each product's prices, giving 1 + N queries per page. | An integration test attaches a SQLAlchemy `before_cursor_execute` listener and asserts that `GET /compare?q=milk` issues at most 3 queries; it reported 41. `echo=True` in local dev showed the repeated `SELECT ... FROM product_prices WHERE product_id = $1`. | Single query with `selectinload(Product.prices).joinedload(ProductPrice.platform)`, plus `lazy="raise"` on relationships so any future implicit load fails loudly in tests. |
| B-2 | **Missing transaction and lock on stock decrement.** Generated checkout read `inventory.quantity`, checked it in Python, then wrote `quantity - n` in a separate statement, with commits spread across helper functions. Two concurrent orders for the last unit both succeed (oversell), and a payment failure leaves stock decremented. | A concurrency test runs two `place_order` calls with `asyncio.gather` for a product with stock 1 and asserts exactly one succeeds and final stock is 0. It failed with stock -1. | Wrap the whole checkout in `async with session.begin():`. Use an atomic conditional update `UPDATE inventory SET quantity = quantity - :n WHERE product_id = :id AND quantity >= :n RETURNING quantity` (or `SELECT ... FOR UPDATE`). Zero rows returned raises `409 OUT_OF_STOCK` and rolls back the order, items and commissions together. |
| B-3 | **Timezone-naive timestamps.** Generated models used `DateTime` without `timezone=True` and `datetime.utcnow()`, while the frontend parsed them as local time. "Last updated" read 5 h 30 min off for IST users and the stale badge was wrong. | A unit test with a frozen clock (`time-machine`) asserts `is_stale` flips exactly at `PRICE_STALE_AFTER_MINUTES`. Manual review also flagged `utcnow()`, which is deprecated in Python 3.12. | `DateTime(timezone=True)` on every column (`timestamptz` in Postgres), `datetime.now(UTC)` everywhere, `server_default=func.now()`, API serialises ISO-8601 with offset, web formats with `Intl.DateTimeFormat` in `Asia/Kolkata`. A ruff rule (`DTZ`) now blocks naive datetimes in CI. |

A fourth item worth logging if it happens: money stored as `Float`. The rule is `Numeric(12, 2)` in the database, `Decimal` in Python, and `string` in JSON to avoid binary rounding in commission and settlement totals.

---

## 3.8 Testing Strategy

The test suite is weighted toward fast, deterministic tests on the logic that carries the most marks and the most risk: matching, price comparison, checkout, commission. CI never makes live calls to grocery platforms. Scraper parsing is tested against recorded fixtures, which keeps CI deterministic and keeps the project polite to third parties.

```mermaid
flowchart TD
    E2E["E2E smoke (few, slowest)<br/>Playwright on web<br/>search milk, see lowest price highlighted<br/>login as vendor, add product<br/>customer checkout in Razorpay test mode"]
    INT["API integration (moderate)<br/>pytest + httpx AsyncClient + ASGITransport<br/>real Postgres test DB, transaction rollback per test<br/>auth and RBAC matrix, CRUD, checkout split, webhooks"]
    SCR["Scraper contract tests<br/>recorded HTML/JSON fixtures per platform<br/>parser returns normalised listings<br/>pagination and error pages handled"]
    UNIT["Unit (many, fastest)<br/>matcher normalisation and thresholds<br/>unit parsing 500 g vs 0.5 kg<br/>commission and settlement math<br/>stale-data rules, lowest-price selection"]

    E2E --> INT
    INT --> SCR
    SCR --> UNIT
```

| Layer | Tooling | What is covered | Where it runs |
|---|---|---|---|
| Unit | pytest, `hypothesis` for unit parsing, `time-machine` | Matcher (normalise, block by brand/unit, `token_set_ratio` thresholds), commission (`Decimal`, rounding, category overrides), settlement totals, lowest-price and stale flags | Every PR |
| Scraper | pytest with fixtures in `apps/worker/tests/fixtures/<platform>/`; `respx` to mock httpx; Playwright `page.route` to serve recorded HTML | Parsers extract name, image, price, MRP, discount, availability; pagination stops correctly; 429/5xx triggers backoff; robots disallow is honoured | Every PR (offline) |
| API integration | pytest-asyncio, httpx `AsyncClient(transport=ASGITransport(app))`, Postgres service container, Alembic-migrated schema, factory fixtures | Auth flows; RBAC matrix (each role against each protected route, expecting 200/403); validation errors return 422 with a consistent error envelope; order split per vendor; Razorpay webhook signature accept/reject; idempotent webhook replay | Every PR |
| E2E smoke | `@playwright/test` in `apps/web/e2e` | Three critical journeys only (price comparison, vendor product create, customer checkout) | Locally before demo; in `deploy.yml` against production URLs |

Fixture refresh is a manual, documented command (`just record-fixtures platform=zepto`) run sparingly and only where permitted, so tests do not depend on live site behaviour.

---

## 3.9 Security Checklist

| Area | Control | Verified by |
|---|---|---|
| Authentication | Passwords hashed with Argon2 (`argon2-cffi`) or bcrypt; short-lived access JWT (30 min) plus refresh token; tokens carry `sub`, `role`, `exp` only | Unit tests on token expiry and tampering |
| Authorisation (RBAC) | FastAPI dependencies `require_role("admin")`, `require_vendor_owner(product_id)`; vendors can touch only their own products, inventory, orders | Parametrised RBAC matrix integration tests, including the cross-vendor access attempt that must return 403 or 404 |
| Broken access control (OWASP A01) | Object-level checks on every `/{id}` route, not only role checks | Same RBAC matrix |
| Injection (A03) | SQLAlchemy ORM and bound parameters only; no f-string SQL; Pydantic validation on all inputs (constrained strings, `conint(gt=0)` quantities, enum statuses) | ruff `S608` rule, code review |
| Input validation and errors | Pydantic v2 schemas with `extra="forbid"`; global exception handlers return `{ "error": { "code", "message", "details" } }`; no stack traces in production responses | Integration tests on 422/404/409 paths |
| Rate limiting | `slowapi`: login 5/min per IP, register 3/min, search and compare 30/min, AI endpoints 10/min per user; Redis storage in production | Integration test asserts 429 |
| CORS | Explicit allow-list from `CORS_ORIGINS` (local, Vercel production, Vercel preview pattern); no `*` with credentials | Config test |
| Payments | Verify Razorpay checkout signature (HMAC-SHA256 of `order_id|payment_id` with key secret); verify webhook `X-Razorpay-Signature` over the raw body with `hmac.compare_digest`; store event id for idempotency; amounts computed server-side only | Webhook tests with valid, invalid and replayed payloads |
| Secrets | `.env` git-ignored; `SecretStr`; gitleaks pre-commit; GitHub push protection; separate Preview/Production values; keys rotated if ever exposed | CI secret scan |
| Transport and headers | HTTPS everywhere (Vercel/Render); security headers in Next.js config (`X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors`); HSTS | Manual check with browser devtools |
| Dependencies | Dependabot; `pip-audit` and `pnpm audit` in CI (non-blocking warning for the deadline) | CI logs |
| AI features | Claude output treated as untrusted: NL search is parsed into a validated Pydantic filter object, never executed as SQL; user text is not placed in system prompts; per-user rate limit and token cap | Unit tests on the parser |
| Scraping ethics | robots.txt honoured, identifiable user agent, low concurrency, no login-walled or personal data, no CAPTCHA solving or bot-detection evasion | ADR-0004, code review |
| Logging | No passwords, tokens or full card/payment payloads in logs; PII minimised | Log review |

---

## 3.10 Delivery Plan (2026-12-11 to 2026-12-13)

Time is allocated roughly in proportion to marks. Task 1 (35) and Task 2 (30) get the largest blocks, Task 3 (15) is built first because both depend on it, and Task 4 (10) is mostly a by-product of working through PRs and CI from hour one. Deployment happens early on Day 2 as a "walking skeleton", not at the end, so free-tier surprises appear while there is still time to fix them. Task 5 preparation is done in the final hours using section 3.12.

```mermaid
gantt
    title Delivery plan to submission on 13 Dec 2026
    dateFormat YYYY-MM-DD HH:mm
    axisFormat %d %H:%M

    section Day 1 Foundation and Task 3
    Monorepo scaffold and justfile and compose      :d1a, 2026-12-11 10:00, 2h
    CI skeleton with ruff mypy pytest eslint tsc    :d1b, 2026-12-11 12:00, 1h
    Models and Alembic migration for 11 entities    :d1c, 2026-12-11 13:00, 3h
    Auth JWT and RBAC dependencies                  :d1d, 2026-12-11 16:00, 2h
    CRUD routers for vendors products categories    :d1e, 2026-12-11 18:00, 2h
    Seed script with 2 vendors and demo users       :d1f, 2026-12-11 20:00, 1h
    Scraper adapters with fixtures and politeness   :d1g, 2026-12-11 21:00, 2h

    section Day 2 Task 1 Price comparison
    Matcher with rapidfuzz and unit normalisation   :d2a, 2026-12-12 08:00, 2h
    Celery tasks and Beat refresh and stale flags   :d2b, 2026-12-12 10:00, 2h
    Compare API with filter sort lowest flag        :d2c, 2026-12-12 12:00, 1h
    Walking skeleton deploy Vercel Render Supabase  :d2d, 2026-12-12 13:00, 2h
    Compare UI search cards filter sort badges      :d2e, 2026-12-12 15:00, 3h

    section Day 2 Task 2 Marketplace
    Vendor dashboard product and inventory CRUD     :d2f, 2026-12-12 18:00, 2h
    Cart and checkout with vendor order split       :d2g, 2026-12-12 20:00, 2h
    Commission ledger and Razorpay test payment     :d2h, 2026-12-12 22:00, 2h

    section Day 3 Hardening and submission
    Admin panel and settlement summary              :d3a, 2026-12-13 08:00, 2h
    Integration tests RBAC checkout webhook         :d3b, 2026-12-13 10:00, 2h
    Deploy workflow migrations and smoke tests      :d3c, 2026-12-13 12:00, 1h
    Optional Claude NL search if Must list is green :d3d, 2026-12-13 13:00, 1h
    README AI_USAGE diagrams and demo credentials   :d3e, 2026-12-13 14:00, 2h
    Loom demo recording                             :d3f, 2026-12-13 16:00, 1h
    Buffer and final checks and Google Form         :d3g, 2026-12-13 17:00, 2h
    Submission target                               :milestone, m1, 2026-12-13 19:00, 0h
```

**MVP cut line**

The rule: nothing from "Should" starts until every "Must" works on the deployed URL; nothing from "Could" starts before 13:00 on 13 Dec.

| Priority | Item | Marks it protects |
|---|---|---|
| **Must** | Monorepo, compose, CI (lint, type-check, tests) green on `main` | Task 4 |
| **Must** | All 11 entities with relationships, Alembic migration, seed data | Task 3 |
| **Must** | JWT auth, three roles, RBAC guards, validation, consistent error envelope, Swagger at `/docs` | Task 3 |
| **Must** | At least 2 platform adapters (fixture-backed, live where permitted) and a mock adapter; normalised `product_prices` with `scraped_at` | Task 1 |
| **Must** | Comparison UI: search, image, per-platform price, MRP and discount, availability, lowest highlighted, platform name, last updated, filter and sort | Task 1 |
| **Must** | rapidfuzz product matching with unit normalisation | Task 1 |
| **Must** | Marketplace: customer, vendor, admin flows; 2 or more vendors; 5 or more products; cart and order | Task 2 |
| **Must** | Deployed web + API with demo credentials; README; `AI_USAGE.md`; meaningful commit history | Task 4 |
| **Should** | Celery Beat scheduled refresh in production (or GitHub Actions cron fallback) | Task 1 |
| **Should** | Order split into vendor sub-orders, commission records, settlement summary | Task 2 bonus |
| **Should** | Razorpay test-mode payment with signature-verified webhook | Task 2, Task 3 |
| **Should** | Pagination handling and per-host rate limiter visible in logs; stale-data badge | Task 1 |
| **Should** | RBAC matrix and checkout concurrency tests; deploy smoke test | Task 3, Task 4 |
| **Could** | Claude NL search ("cheapest 1 L toned milk under 60") and smart basket | Differentiator |
| **Could** | Claude tie-break for matches in the 75 to 90 similarity band; admin match-review queue | Task 1 polish |
| **Could** | Price history chart, Redis response cache, Sentry on all three apps | Polish |
| **Won't (this deadline)** | Expo mobile app, multi-pincode pricing, separate staging environment, live payments | Documented as roadmap |

---

## 3.11 Submission Checklist

**Repository and URLs**

- [ ] GitHub repository is public; default branch `main`; no secrets in history (run `gitleaks detect` over the full history).
- [ ] Live web URL (Vercel production), live API URL (Render) with Swagger at `/docs` and ReDoc at `/redoc`.
- [ ] API pre-warmed and uptime pinger active for the evaluation window.
- [ ] Demo accounts verified on the live site just before submission.
- [ ] Loom video link set to "anyone with the link".
- [ ] Google Form submitted with repo link, live links, and video link; confirmation screenshot saved.

**README sections**

1. Overview: what the product does, in three sentences, with a screenshot.
2. Architecture diagram (exported mermaid) and a link to `/docs/architecture`.
3. Tech stack and why (short table, with links to ADRs).
4. Features mapped to Tasks 1 to 5 (checklist of what is done vs roadmap).
5. Local setup: prerequisites, `just setup`, `just up`, `just seed`.
6. Environment variables: pointer to each `.env.example` and what is secret.
7. Seed data description.
8. Demo credentials: `customer@demo.local`, `vendor1@demo.local`, `vendor2@demo.local`, `admin@demo.local` (demo-only passwords, test-mode payments; Razorpay test card noted).
9. API documentation: `/docs` Swagger, auth instructions for "Authorize".
10. Scraping approach and compliance note: adapters, fixture/live/mock modes, robots.txt and ToS respected, rate limits, caching, stale-data handling, no evasion, partner/affiliate feeds as the production path.
11. Product matching approach and thresholds.
12. AI usage: planner/executor split, link to `AI_USAGE.md`, the three bugs caught.
13. Testing: how to run, what is covered, CI badge.
14. Deployment: links, topology, free-tier caveats (cold starts).
15. Known limitations and roadmap (mobile app, multi-pincode).

**Loom demo script (target 4 minutes)**

| Time | Segment | Content |
|---|---|---|
| 0:00 to 0:20 | Hook | Problem, what was built, live URL on screen |
| 0:20 to 1:30 | Task 1 | Search "amul milk"; platform cards with image, price, discount, availability; lowest highlighted; last updated and stale badge; filter and sort; admin scraper status page; 15 seconds on adapters, matching and compliance |
| 1:30 to 2:30 | Task 2 | Vendor 1 adds a product and stock; customer adds items from two vendors; checkout in Razorpay test mode; order split into vendor sub-orders; admin sees commissions and settlement summary |
| 2:30 to 3:10 | Task 3 | Swagger: auth, try a vendor-only route as a customer (403), validation error (422); quick ER diagram |
| 3:10 to 3:45 | Task 4 | GitHub: PRs, Conventional Commits, green CI, deploy workflow; `AI_USAGE.md` with one bug that was caught and fixed |
| 3:45 to 4:00 | Close | Architecture diagram, scaling path, roadmap |

---

## 3.12 Task 5 Interview Preparation

| # | Likely question | Model answer |
|---|---|---|
| 1 | Walk me through your database design. | Eleven entities. `users` holds identity and role; `vendors` is one-to-one with a vendor user. `products` belong to a `category` and optionally a `vendor` (marketplace items) and are the canonical item for comparison. `inventory` is one-to-one with a vendor product. `orders` belongs to a customer and has many `order_items`, each of which references a product and its vendor, with the price snapshotted. `payments` references an order; `commissions` references an order item and vendor. `platforms` lists Blinkit, Zepto and others, and `product_prices` is the fact table (product, platform, price, MRP, availability, `scraped_at`). Money is `Numeric(12,2)`; timestamps are `timestamptz`. |
| 2 | Why FastAPI over Django or Express? | Native async I/O suits a service that talks to Postgres, Redis and external APIs. Pydantic v2 gives validation and an OpenAPI schema for free, which drives the generated TypeScript client and Swagger docs. It is lightweight to deploy in Docker, and the Python ecosystem gives one language for API, scrapers and matching. Django would bring an admin panel but heavier, mostly synchronous patterns. |
| 3 | How do you extract data from Blinkit and Zepto? | One adapter per platform behind a common interface (`search(query, pincode) -> list[Listing]`). Prefer a documented or public JSON endpoint via httpx where permitted; use BeautifulSoup on server-rendered HTML; use Playwright only when content is client-rendered. Adapters handle pagination, run at concurrency 1 with a per-host token bucket and exponential backoff on 429/5xx, check robots.txt, and use an identifiable user agent. If a source is not permitted or is blocked, the mock adapter serves seeded data, clearly labelled. |
| 4 | How is the same product matched across platforms? | Normalise first: lowercase, strip marketing words, extract brand, and parse quantity into a canonical unit (500 g and 0.5 kg both become 500 g). Block candidates by brand and quantity so only plausible pairs are compared. Score with rapidfuzz `token_set_ratio`: at or above 90 is auto-accepted, 75 to 90 goes to an admin review queue (optionally a Claude tie-break with a structured yes/no answer), below 75 is rejected. Each mapping stores its confidence. |
| 5 | How do you handle stale or missing prices? | Every price row has `scraped_at`. A price older than `PRICE_STALE_AFTER_MINUTES` is still shown but marked stale with "last updated X ago", and it is excluded from the "lowest price" badge unless every option is stale. Failed scrapes never delete the last known value. Missing listings show as "not available on this platform" rather than a zero price. |
| 6 | How does the scheduled refresh work? | Celery Beat enqueues `refresh_platform_prices` per platform on an interval. Workers fetch, parse, match and upsert in batches, then invalidate the comparison cache. Tasks are idempotent and have retries with backoff. Beat runs as a single instance to avoid duplicate schedules. On free hosting a GitHub Actions cron can trigger the same task. |
| 7 | How does commission work? | The rate resolves at checkout from a category or vendor override, else the platform default (for example 10 percent). For each order item, `commission = round(line_total * rate, 2)` with `Decimal` and half-up rounding, and the rate and amount are stored on a `commissions` row, so later rate changes do not rewrite history. Vendor payout for a period is the sum of line totals minus commissions minus refunds, aggregated into a settlement that moves from `pending` to `settled`. |
| 8 | How do you split a multi-vendor order? | The cart is grouped by vendor. One parent order and one payment are created for the customer; order items carry `vendor_id`, and each vendor sees only its own items as a sub-order with its own fulfilment status. Stock decrement, order creation and commission rows happen in one transaction with an atomic conditional update, so nothing is oversold or half-written. |
| 9 | How did you implement auth and RBAC? | OAuth2 password flow issues a short-lived JWT access token and a refresh token. A FastAPI dependency decodes the token and loads the user; `require_role(...)` guards routes, and ownership dependencies check that a vendor owns the resource. A test matrix verifies every role against every protected route. |
| 10 | How do you validate input and handle errors? | Pydantic v2 schemas with strict types, constraints and `extra="forbid"`. Domain errors are typed exceptions (`OutOfStock`, `NotFound`, `Forbidden`) mapped by global handlers to HTTP codes with a consistent JSON error envelope. Unexpected errors return a generic 500 and go to Sentry with the request id. |
| 11 | How would this scale to a million users? | The API is stateless, so it scales horizontally. Comparison reads are cached in Redis by query and pincode. Postgres gets read replicas, proper indexes and a pooler; price history is partitioned by time. Scraper workers scale per platform but are throttled by politeness limits, so at scale the real answer is partner or affiliate data feeds rather than more scraping. |
| 12 | Prices differ by location. How do you handle that? | Quick-commerce prices and availability depend on the delivery pincode or dark store. Prices are keyed by pincode (single default for the MVP), the UI shows the location used, and the schema allows multiple pincodes later without migration pain. |
| 13 | What would you do if a platform blocks you? | Respect it. Back off, serve last known prices marked stale, switch that platform to the mock adapter, and pursue an official partner, affiliate or data-licensing feed. No CAPTCHA solving, proxy rotation to dodge blocks, or fingerprint evasion. |
| 14 | How did you use AI, and how do you know the code is right? | A planner model for architecture and specs, an executor model for scoped implementation. Every diff was reviewed and tested before commit, and `AI_USAGE.md` logs prompts, what was accepted or rejected, and bugs caught, for example the N+1 query, the unlocked stock decrement, and naive timestamps, each with a regression test. |
| 15 | How are payments made safe? | Amounts are calculated server-side and a Razorpay order is created from the API. The client's success callback is not trusted until its signature is verified; the webhook signature is verified over the raw body with constant-time comparison, events are processed idempotently by event id, and order state changes only on a verified event. |

---

## 3.13 Risks and Mitigations

| Risk | Likelihood / impact | Mitigation |
|---|---|---|
| Platform blocks automated access or ToS disallows it | High / High | Compliance-first: check robots.txt and ToS per platform before enabling `live` mode; identifiable user agent; concurrency 1 with delays and backoff; cache results; serve last known data marked stale; per-platform switch to the mock/seed adapter; document partner, affiliate or licensed feeds as the production path. Explicitly out of scope: CAPTCHA solving, proxy rotation to evade blocks, headless fingerprint spoofing, or any anti-bot evasion. |
| Prices and availability depend on location | High / Medium | Fix a default pincode, show it in the UI, key prices by pincode in the schema, and state the limitation in the README. |
| Site layout or API changes break parsers | Medium / Medium | Parsers isolated per adapter with fixture tests; a failure flips that platform to stale rather than crashing the run; scraper status page and Sentry alert. |
| Time crunch (2.5 days) | High / High | Mark-weighted plan, Must/Should/Could cut line, walking-skeleton deploy on Day 2, AI executor for boilerplate, a two-hour buffer before submission, no new features after 13:00 on Day 3 except "Could" items that are already isolated. |
| Free-tier cold starts during evaluation | High / Medium | Pre-warm before recording and submission; uptime pinger on `/healthz`; frontend shows a "waking the server" state with retry; mention the caveat in the README. |
| No free background worker on the host | Medium / Medium | Embedded Beat in a single small worker instance, or GitHub Actions cron calling an authenticated refresh endpoint; seed data keeps the demo meaningful either way. |
| Supabase pooler incompatibility with asyncpg | Medium / Medium | `statement_cache_size=0` for transaction pooler; direct or session connection for Alembic; tested in the Day 2 skeleton deploy. |
| AI-generated code with subtle defects | High / High | Spec-first prompts, line-by-line review, tests per acceptance criterion, `lazy="raise"`, ruff `DTZ` and `S` rules, mypy strict, planner review on payments and checkout. |
| Secret leakage | Low / High | git-ignored `.env`, gitleaks pre-commit, GitHub push protection, `SecretStr`, test-mode keys only, rotation if exposed. |
| Matching false positives (wrong product compared) | Medium / High | Brand and quantity blocking before fuzzy scoring, conservative auto-accept threshold, review band, confidence stored and shown to admin. |
| Payment integration delays | Medium / Medium | Razorpay is a "Should"; checkout works with a `cash_on_delivery`/`mock` payment provider behind the same interface if Razorpay is not ready. |
| Candidate cannot explain generated code in interview | Medium / High | `AI_USAGE.md`, ADRs, and section 3.12 rehearsal; every Must component reviewed by hand; no code merged that cannot be explained. |
