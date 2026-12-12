# 01. System Architecture and Data-Collection Pipeline

## 1. Executive Summary

We are building one platform that serves two products.

1. **PriceCompare, the quick-commerce price comparator (Task 1).** A shopper types a grocery product such as "Amul milk 500ml", enters a pincode, and sees a comparison across Blinkit, Zepto, Swiggy Instamart and other platforms. Each row shows the platform's price, MRP, discount, stock status, delivery ETA and a "last updated" timestamp. The lowest valid price is highlighted, and the results can be filtered and sorted by price, unit price, discount or ETA.
2. **The multi-vendor marketplace (Task 2).** Vendors list products, customers buy them, and admins moderate. Payments run through Razorpay in test mode, using Route for vendor splits.

Both products share one backend: a FastAPI service with JWT and RBAC (customer, vendor and admin roles), one PostgreSQL schema, one Redis instance and one Celery worker fleet. Several pieces are reused across both. The **canonical product catalogue** that the comparator builds through product matching also serves as the reference taxonomy for marketplace listings. **Search** uses the same pg_trgm fuzzy index in both. The **AI layer** (natural-language search and "smart basket") works over comparator prices and marketplace inventory alike.

Collecting quick-commerce data is the hard part of this project. Prices and stock depend on location, since each pincode maps to a different dark store, and they change minute to minute. The platforms also do not publish open APIs. Our design deals with this using four ideas:

- **Pluggable source adapters.** Every source plugs into the same `fetch -> parse -> normalise -> match -> upsert` contract. Adapters can be mock, partner-feed, public-JSON or browser-based.
- **Snapshot storage.** Every observed price is stored as a time-stamped snapshot for a specific platform and location. The UI therefore always knows how fresh a number is.
- **Graceful degradation.** If a source fails, we serve the last known price with a "stale" badge. We never show a blank screen.
- **A compliance-first collection policy.** We respect robots.txt and ToS, apply polite per-platform rate limits, and treat any block or challenge as a signal to stop, back off and alert. We do not try to evade it. A production deployment would move to official data partnerships.

The demo runs on seed data that matches the sample in the brief, so it works end-to-end with no live source. The live adapters show that the real-data approach is technically sound.

---

## 2. Technology Stack

| Layer | Choice | Why | Brief-preferred? |
|---|---|---|---|
| Web frontend | Next.js 14 (App Router) + TypeScript | Server components give fast first paint on search pages and SEO-friendly product pages. Route handlers are available if needed. Supports Vercel preview deploys per PR. | Yes (React/Next.js) |
| UI kit | Tailwind CSS + shadcn/ui | Accessible primitives (Table, Badge, Dialog, Command palette) that we own as source. Fast to build a clean comparison table. | No (our choice) |
| Client data layer | TanStack Query | Caching, background refetch and stale-while-revalidate on the client, which fits "prices that change by the minute". | No |
| Mobile (later) | Expo React Native | Reuses the same REST API and the `/packages/shared` types. No backend changes needed. | No |
| API | Python 3.11 + FastAPI + Pydantic v2 | Async I/O, automatic OpenAPI docs (easy to explain in the interview), and the same language as the scrapers, so models and normalisers are shared. | Yes (FastAPI/Django) |
| ORM / migrations | SQLAlchemy 2.0 (async) + Alembic | Typed, explicit SQL and versioned migrations that are easy to walk through. | No |
| Auth | JWT access token (15 min) + refresh token (7 d, rotated) with RBAC | Stateless, works the same for web and mobile, and gives roles for customer, vendor and admin. | No |
| Database | PostgreSQL 16 on Supabase, with `pg_trgm` | Relational integrity for the marketplace, trigram fuzzy search for product names, and a managed free tier. | Yes (PostgreSQL/Supabase) |
| Object storage | Supabase Storage | Product images, vendor uploads, and raw payload samples kept for parser debugging. | Yes (Supabase) |
| Cache / broker | Redis (Upstash in prod) | Search-result cache, Celery broker, token-bucket rate limiters and circuit-breaker state, all in one store. | No |
| Background jobs | Celery workers + Celery Beat | Mature scheduling, per-platform queues, retries with countdown. Matches the "scheduled refresh" requirement. | No |
| HTTP collection | httpx (async) + tenacity | Async fetching of JSON endpoints, with declarative retry and exponential backoff. | Partly (brief cites Python requests and APIs) |
| HTML parsing | BeautifulSoup (lxml) | Parses server-rendered pages and embedded JSON (`__NEXT_DATA__`, JSON-LD). | Yes (brief cites BeautifulSoup) |
| Browser automation | Playwright (headless Chromium) | Only for sources where browser automation is permitted and content needs JS rendering. No stealth plugins. | Yes (Playwright) |
| Product matching | Normalisation + rapidfuzz, with an optional Claude tie-breaker | Deterministic, explainable scoring. The LLM only handles the ambiguous band. | Yes (AI tools) |
| In-product AI | Claude API (structured output / tool use) | Turns natural-language queries into structured search and explains smart-basket results. | Yes (ChatGPT/Claude) |
| Payments | Razorpay test mode + Route, with a mock fallback | India-native, Route handles vendor payouts, and test mode needs no real money. | No |
| Hosting | Vercel (web), Render/Railway (API, worker, beat via Docker), Supabase, Upstash | Free or cheap tiers, Git-driven deploys, and Docker parity with local. | Partly (Supabase) |
| CI | GitHub Actions | Lint, type-check, test, build, migrate. | Yes (GitHub) |
| Dev tooling | Cursor / Claude Code | AI-assisted development, documented in the README for Task 4. | Yes (Cursor/Claude) |

**Fixed by the brief and chosen by us.** The brief lists these as "preferred": React/Next.js, FastAPI or Django, PostgreSQL/Supabase, Playwright, an AI assistant (ChatGPT/Claude/Cursor) and GitHub. We adopt every one of them, picking FastAPI over Django because it is async-first and its Pydantic models are shared with the scrapers. Everything else is our own engineering choice, made to meet the non-functional requirements the brief implies: Redis and Celery for scheduled refresh and rate limiting, rapidfuzz for matching, Razorpay for Indian payments, and shadcn/TanStack for UI speed. The monorepo layout is `/apps/web`, `/apps/api`, `/apps/worker`, `/apps/mobile`, `/packages/shared` and `/infra`. The API and the worker share one Python package (`pricecore`) that holds models, normalisers and the matcher, so the scraping and serving paths cannot drift apart.

---

## 3. High-Level System Architecture

The diagram below is a C4 container-level view. Clients only talk to the Next.js frontend and the FastAPI REST API. The API never calls an external platform while handling a user request. All collection happens asynchronously in Celery workers. This is the most important architectural decision in the system, for three reasons: user latency does not depend on third-party sites, a block on one platform cannot cascade into API outages, and rate limits are enforced in one place.

```mermaid
flowchart TD
    subgraph Clients["Clients"]
        SHOP["Shopper (browser)"]
        VEND["Vendor dashboard"]
        ADM["Admin console"]
        MOB["Expo mobile app (later)"]
    end

    subgraph Edge["Edge / Frontend - Vercel"]
        WEB["Next.js 14 App Router<br/>RSC + TanStack Query"]
    end

    subgraph ApiLayer["API - FastAPI on Render"]
        GW["REST /api/v1<br/>JWT + RBAC middleware"]
        CMP["Comparison service<br/>search, compare, filters"]
        MKT["Marketplace service<br/>vendors, catalogue, orders"]
        AIS["AI service<br/>NL search + smart basket"]
        PAY["Payments service<br/>Razorpay Route or mock"]
        ADMS["Admin service<br/>match review, data health"]
    end

    subgraph Workers["Workers - Celery on Render"]
        BEAT["Celery Beat (scheduler)"]
        SCR["Scrape workers<br/>one queue per platform"]
        MAT["Matcher worker"]
        MISC["Misc worker<br/>webhooks, images, emails"]
    end

    subgraph Stores["Data stores"]
        PG[("PostgreSQL 16 - Supabase<br/>pg_trgm")]
        RD[("Redis - Upstash<br/>cache, broker, rate limits")]
        ST[("Supabase Storage<br/>images, raw samples")]
    end

    subgraph ExtPlatforms["External sources"]
        BL["Blinkit"]
        ZP["Zepto"]
        IM["Instamart / BigBasket"]
        FEED["Partner / affiliate feeds"]
        SEED["Seed / mock dataset"]
    end

    subgraph AiExt["AI"]
        CL["Claude API"]
    end

    RZP["Razorpay (test mode)"]

    SHOP --> WEB
    VEND --> WEB
    ADM --> WEB
    MOB --> GW
    WEB -->|"HTTPS JSON"| GW
    GW --> CMP
    GW --> MKT
    GW --> AIS
    GW --> PAY
    GW --> ADMS
    CMP --> RD
    CMP --> PG
    MKT --> PG
    MKT --> ST
    AIS --> CL
    AIS --> CMP
    PAY --> RZP
    RZP -->|"webhooks"| GW
    ADMS --> PG
    ADMS -->|"on-demand refresh"| RD

    BEAT -->|"enqueue jobs"| RD
    RD -->|"consume"| SCR
    SCR -->|"polite, rate-limited"| BL
    SCR --> ZP
    SCR --> IM
    SCR --> FEED
    SCR --> SEED
    SCR -->|"raw listings"| MAT
    MAT -->|"low-confidence pairs"| CL
    MAT -->|"upsert snapshots"| PG
    MAT -->|"invalidate keys"| RD
    SCR -->|"debug samples"| ST
    MISC --> PG
```

**How to read it.** The API layer is split into logical services that live inside one FastAPI deployable, organised as routers plus service modules. This is a modular monolith, which suits a 3–4 day build and can be split later. The Comparison service only reads from Postgres and Redis. The Workers are the only component that writes price data. The Matcher sits between raw listings and the canonical catalogue, and it is the only component that calls Claude in the data path. Inside the AI service, Claude is used only to parse queries and explain results. It never supplies prices.

---

## 4. Deployment Architecture

Every component is deployed from one GitHub repository. GitHub Actions runs CI on every PR: ruff and mypy for Python, ESLint and tsc for the web app, pytest with a Postgres service container, and a Docker build. On merge to `main`, Vercel deploys the web app and Render deploys three services built from the same `apps/api` + `apps/worker` Docker image with different start commands. Alembic migrations run as a Render pre-deploy command, so the schema is always migrated before the new code serves traffic.

```mermaid
flowchart LR
    DEV["Developer<br/>Cursor / Claude Code"] -->|"git push / PR"| GH["GitHub repo<br/>monorepo"]

    subgraph CI["GitHub Actions"]
        LINT["Lint + typecheck<br/>ruff, mypy, eslint, tsc"]
        TEST["pytest + vitest<br/>Postgres service container"]
        BUILD["Docker build<br/>api-worker image"]
    end

    GH --> LINT --> TEST --> BUILD

    subgraph VercelCloud["Vercel"]
        PREV["Preview deploy per PR"]
        PROD["Production web<br/>Next.js 14"]
    end

    subgraph RenderCloud["Render (or Railway)"]
        APIS["Web service: FastAPI<br/>uvicorn, 1-2 instances"]
        WRK["Background worker: Celery<br/>queues per platform"]
        BT["Background worker: Celery Beat<br/>exactly 1 instance"]
        MIG["Pre-deploy: alembic upgrade head"]
    end

    subgraph SupabaseCloud["Supabase"]
        SPG[("Postgres 16 + pg_trgm")]
        SST[("Storage buckets")]
    end

    subgraph UpstashCloud["Upstash"]
        URD[("Redis (TLS)")]
    end

    EXT["Claude API, Razorpay, Sentry"]

    GH -->|"auto deploy"| PREV
    GH -->|"main branch"| PROD
    BUILD -->|"deploy hook on main"| MIG
    MIG --> APIS
    MIG --> WRK
    MIG --> BT
    PROD -->|"NEXT_PUBLIC_API_URL"| APIS
    APIS --> SPG
    APIS --> URD
    APIS --> SST
    WRK --> SPG
    WRK --> URD
    WRK --> SST
    BT --> URD
    APIS --> EXT
    WRK --> EXT
```

**Notes on the deployment.**

- **Beat runs as a singleton.** Two Beat instances would schedule every job twice, so Beat is its own service, pinned to one instance.
- **Upstash as the Celery broker.** This works over `rediss://`. We set `broker_transport_options = {"visibility_timeout": 3600}` and keep the polling interval moderate to stay inside free-tier command limits. If command volume becomes a problem, Render Key-Value (a Redis-compatible store) can replace it without code changes.
- **Local parity.** `infra/docker-compose.yml` runs postgres:16 (with pg_trgm), redis:7, api, worker, beat, web and Flower. `make dev` starts everything and seeds the mock dataset.
- **Secrets.** Secrets live in each platform's environment settings: `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `ANTHROPIC_API_KEY`, `RAZORPAY_KEY_ID/SECRET` and `SENTRY_DSN`. Nothing is committed. A `.env.example` documents them all.

---

## 5. Data-Collection Pipeline

### 5.1 Source Adapter Contract

Every data source implements the same five-stage contract. A new platform is added by writing one adapter class and one config entry. The scheduler, matcher, storage and UI need no changes.

| Stage | Responsibility | Output |
|---|---|---|
| `fetch` | Obtain raw data for one `(platform, location, query or category, page)` unit. Applies the token bucket, robots/ToS gate and circuit breaker before any network call. | `RawPage` (status, body, headers, fetched_at) |
| `parse` | Turn the raw payload (JSON, embedded JSON or HTML) into platform-native records. Validated by a Pydantic model, so schema drift fails loudly. | `list[RawListing]` |
| `normalise` | Clean the brand, title, quantity and unit, compute the unit price, and map the category. Platform-independent. | `list[NormalisedListing]` |
| `match` | Link each listing to a `canonical_product` (auto-match, send to review, or create a new canonical product). | `list[MatchedListing]` |
| `upsert` | Upsert the `platform_product` row, insert a `price_snapshot`, update the `latest_price` materialised row, and invalidate the Redis keys. | DB rows + cache invalidations |

Four adapter kinds implement `fetch` and `parse`. Normalise, match and upsert are shared.

| Adapter kind | When used | Technique |
|---|---|---|
| `SeedAdapter` | Default in the demo and CI, and the fallback when any live source is down | Reads `seed/prices.json`, which contains the brief's sample (Amul, Tata, Aashirvaad, Fortune, Maggi) plus synthetic variation over time |
| `PartnerFeedAdapter` | Preferred production path | Official or affiliate product feeds (CSV/JSON/API) under contract |
| `PublicJsonAdapter` | Where robots.txt and ToS permit | httpx GET of the same public JSON endpoints the platform's own web app calls (found via the browser DevTools Network tab). No authentication bypass. Sends an honest User-Agent with a contact URL. |
| `BrowserAdapter` | Only where browser automation is permitted and the data is rendered client-side | Playwright headless Chromium. Sets the location through the site's normal UI or a permitted cookie, then reads the DOM or intercepts the page's own XHR JSON. No stealth plugins and no fingerprint changes. |

Each platform has a **source policy** entry in `apps/worker/config/platforms.yaml`. This is the compliance registry, and admins can toggle it at runtime through a DB override:

```yaml
blinkit:
  enabled: true
  allowed_modes: [seed, public_json]     # what this platform may be collected with
  robots_checked_at: 2026-12-10
  tos_reviewed: true
  rate: { tokens_per_sec: 0.5, burst: 3, max_concurrency: 2 }
  max_pages: 5
  circuit: { block_threshold: 2, open_minutes: 30, max_open_minutes: 360 }
```

### 5.2 Full ETL Flow

The flowchart shows one unit of work from scheduling to cache invalidation. The pre-flight gates (enabled, robots, circuit, token bucket) come before any network I/O. Several exit paths end in "serve stale": a failure never deletes or overwrites the last good price.

```mermaid
flowchart TD
    S["Celery Beat tick<br/>or on-demand trigger"] --> PLAN["Planner builds work units<br/>platform x location x query/category"]
    PLAN --> Q["Enqueue on queue scrape.platform"]
    Q --> G1{"Platform enabled<br/>and mode allowed?"}
    G1 -->|"no"| SKIP["Skip, log scrape_run = skipped"]
    G1 -->|"yes"| G2{"robots.txt allows path?<br/>cached 24h"}
    G2 -->|"no"| SKIP
    G2 -->|"yes"| G3{"Circuit breaker closed?"}
    G3 -->|"open"| STALE["Serve last-known price<br/>mark stale"]
    G3 -->|"closed / half-open"| G4["Acquire token<br/>Redis token bucket"]
    G4 --> F["fetch page N<br/>httpx or Playwright"]
    F --> R{"Response class"}
    R -->|"2xx"| P["parse to RawListing<br/>Pydantic validated"]
    R -->|"429 / 5xx / timeout"| RT["tenacity retry<br/>exp backoff + jitter, honour Retry-After"]
    RT -->|"attempts left"| G4
    RT -->|"exhausted"| FAIL["Mark failed"]
    R -->|"403 / challenge page"| BLK["Mark blocked<br/>open circuit, alert, stop"]
    BLK --> STALE
    FAIL --> STALE
    P -->|"schema mismatch"| DRIFT["ParseError<br/>save sample to Storage, alert"]
    DRIFT --> STALE
    P --> PG2{"More pages and<br/>page below max_pages?"}
    PG2 -->|"yes"| G4
    PG2 -->|"no"| N["normalise<br/>brand, title, qty, unit, unit price"]
    N --> M["match to canonical_product<br/>rapidfuzz + rules"]
    M --> MQ{"Confidence band"}
    MQ -->|"auto"| U["upsert platform_product<br/>insert price_snapshot"]
    MQ -->|"review"| RV["match_review queue<br/>+ optional Claude tie-break"]
    MQ -->|"reject"| NEW["Create new canonical_product"]
    RV --> U
    NEW --> U
    U --> L["Update latest_price row<br/>per platform_product x location"]
    L --> INV["Invalidate Redis keys<br/>cmp:canonical:loc, search:*:loc"]
    INV --> DONE["Close scrape_run<br/>success / partial + metrics"]
```

### 5.3 One Scheduled Refresh Cycle (Sequence)

This sequence follows one refresh job end-to-end for Zepto at one location cluster. The `alt` blocks show how a challenge page is handled: the worker stops, records it, opens the circuit and alerts. It does not retry around the block.

```mermaid
sequenceDiagram
    autonumber
    participant Beat as Celery Beat
    participant Broker as Redis broker
    participant W as Worker (scrape.zepto)
    participant RL as Token bucket (Redis)
    participant A as ZeptoAdapter
    participant Z as Zepto public endpoint
    participant Pa as Parser
    participant Mt as Matcher
    participant DB as Postgres
    participant C as Redis cache
    participant Al as Alerting (Sentry / Slack)

    Beat->>Broker: enqueue refresh(platform=zepto, loc=PUNE_411001, tier=hot)
    Broker->>W: deliver task
    W->>DB: INSERT scrape_runs (status=running)
    W->>A: run(location, queries)
    A->>A: check policy, robots cache, circuit state
    loop for each page up to max_pages
        A->>RL: acquire(zepto)
        RL-->>A: token granted or wait ms
        A->>Z: GET search JSON with store context for location
        alt 200 OK
            Z-->>A: JSON page
            A->>Pa: parse(page)
            Pa-->>A: RawListing list
        else 429 or 5xx
            Z-->>A: error
            A->>A: backoff with jitter, honour Retry-After, retry up to 4
        else 403 or challenge page
            Z-->>A: blocked
            A->>C: open circuit zepto for 30 min
            A->>DB: UPDATE scrape_runs status=blocked
            A->>Al: alert platform blocked, collection paused
            A-->>W: abort, no evasion attempted
        end
    end
    A->>Mt: normalise and match listings
    Mt->>DB: lookup candidates via pg_trgm and brand/qty index
    Mt-->>A: matched listings with confidence
    A->>DB: upsert platform_products, insert price_snapshots, update latest_price
    A->>C: DEL cmp:{canonical_id}:{loc} and bump search version for loc
    W->>DB: UPDATE scrape_runs status=success or partial, counts, duration
```

### 5.4 Location and Pincode Handling

Quick-commerce prices are not national. Each platform serves a pincode or lat/lng from a specific dark store, and price, discount, stock and ETA can all differ between stores. The design reflects this:

- **`locations` table.** Holds `pincode`, `city`, `lat`, `lng` and `cluster_id`. Several pincodes served by the same dark store collapse into one **location cluster**, which is what we scrape. Clustering is approximate: we group pincodes within about 3 km of a centroid and refine it when a platform reports the same store ID.
- **`platform_store_map`.** Holds `(platform, cluster_id) -> store_id, serviceable, last_checked`. A platform that does not serve a cluster gets `serviceable=false`, and the UI shows "Not serviceable at 411001" rather than "out of stock".
- **Every snapshot is location-scoped.** Each `price_snapshot` row carries `location_cluster_id`. The comparison API always takes a `pincode` (or lat/lng) and resolves it to a cluster.
- **Tracked versus on-demand locations.** Beat refreshes a fixed set of seeded clusters (for the demo, around 5 metro pincodes) plus any "hot" cluster a user has searched in the last 24 hours. A search from an untracked pincode returns the nearest tracked cluster's data, labelled "showing prices near 4110xx". It also enqueues a high-priority on-demand job, de-duplicated by a Redis `SETNX` lock with a 5-minute TTL.
- **How location is passed to the platform.** This is adapter-specific. A public JSON adapter passes lat/lng or store ID as the site's own web app does. A browser adapter sets the location through the normal location picker. We never use fake GPS or spoofing beyond choosing a delivery address, which is the same thing an ordinary user does.

### 5.5 Pagination

Adapters implement `iter_pages(unit)`, which yields pages until one of these stop conditions is met. Each stop condition is recorded in `scrape_runs.stop_reason`.

1. The page is empty or `has_more=false`, or the next-cursor field is absent.
2. A page contains only product IDs already seen in this run. This guards against platforms that loop back to page 1.
3. `max_pages` from the platform policy is reached. Default is 5: search relevance falls off quickly, and the comparator only needs the top matches.
4. The run's time budget (90 s per unit) is exhausted. The run is marked `partial`.

Offset, page-number and cursor styles are all supported through a small `Paginator` strategy object. Every page request goes through the token bucket separately, so pagination cannot burst.

### 5.6 Rate Limiting (Token Bucket per Platform)

Rate limiting is enforced centrally in Redis, so it holds across all worker processes and machines.

- **Token bucket.** One bucket per platform (`rl:{platform}`), implemented as an atomic Lua script. It refills at `tokens_per_sec` up to `burst`. Defaults are deliberately conservative: 0.5 req/s with a burst of 3, about 30 requests per minute per platform in total, across all locations.
- **Concurrency cap.** A Redis semaphore (`sem:{platform}`, default 2) limits in-flight requests, which matters for Playwright because each browser page is expensive.
- **Queue isolation.** Each platform has its own Celery queue (`scrape.blinkit`, `scrape.zepto`, and so on), with `worker_prefetch_multiplier=1`. A slow or blocked platform cannot starve the others.
- **Tiered refresh cadence.** This keeps total load small:

| Tier | Which products | Refresh interval |
|---|---|---|
| Hot | Top 200 searched canonical products in active clusters | 15 min |
| Warm | Products searched in the last 7 days | 60 min |
| Cold | Everything else in the catalogue | 6 h |
| On-demand | User searched an untracked or stale item | Immediately, de-duplicated, max 1 per (product, cluster) per 5 min |

### 5.7 Retries and Backoff

Retries use `tenacity` at the request level, plus Celery `autoretry_for` at the task level for crashes.

- **Request level.** Up to 4 attempts, `wait_exponential_jitter(initial=2, max=60)`. A `Retry-After` header always overrides the computed wait. Only `TransientNetworkError`, `RateLimited` and `UpstreamServerError` are retried.
- **Task level.** Celery retries the whole unit at most twice, with `countdown=300`. After that the run is `failed` and the next scheduled cycle tries again.
- **Never retried.** `Blocked`, `RobotsDisallowed`, `ParseError` and `NotServiceable`. Retrying these would be pointless, or impolite in the case of a block.

### 5.8 Error Taxonomy

| Error class | Typical signal | Retry? | Action | User-facing effect |
|---|---|---|---|---|
| `TransientNetworkError` | Timeout, DNS, connection reset | Yes (backoff) | Retry. Fail the unit after attempts are exhausted. | Last-known price, stale badge if old |
| `RateLimited` | HTTP 429 | Yes, after `Retry-After` | Halve that platform's bucket refill rate for 1 h (adaptive slowdown) | Same as above |
| `UpstreamServerError` | HTTP 5xx | Yes (backoff) | Retry, then fail | Same as above |
| `Blocked` | HTTP 403, a challenge/CAPTCHA interstitial, or a bot-check page detected by content markers | **No** | **Stop. Open the circuit (30 min, doubling to a 6 h maximum). Alert the admin. No CAPTCHA solving, proxy rotation or fingerprint changes.** Repeated blocks escalate to "pursue a data partnership" in the admin dashboard. | Stale badge. After 6 h the platform row is greyed out as "data temporarily unavailable" |
| `RobotsDisallowed` | robots.txt disallows the path for our UA | No | Skip permanently until the policy is re-reviewed | Platform shows seed/partner data only |
| `ParseError` (schema drift) | Pydantic validation fails, or an expected selector or key is missing | No | Save a redacted raw sample to Storage, alert, keep serving the last good data | Stale badge |
| `NotServiceable` | Platform says the location is outside its delivery area | No | Set `platform_store_map.serviceable=false` | "Not serviceable here" |
| `NotFound` | Product no longer listed | No | Mark `platform_product.active=false` after 3 consecutive misses | Row hidden |

### 5.9 Observability

Every unit of work writes one `scrape_runs` row. This table is the audit trail and the source for the admin "Data health" page.

| Column | Purpose |
|---|---|
| `id`, `platform`, `location_cluster_id`, `job_type` (scheduled/on_demand/backfill), `tier` | What ran |
| `adapter_kind`, `adapter_version` | Which code path ran (seed, public_json, browser, partner) |
| `status` (queued/running/success/partial/blocked/failed/skipped) | Outcome |
| `started_at`, `finished_at`, `duration_ms` | Timing |
| `pages_fetched`, `items_parsed`, `items_matched_auto`, `items_review`, `items_new` | Funnel counts |
| `http_status_counts` (jsonb), `retries`, `stop_reason` | Network behaviour |
| `error_class`, `error_detail`, `sample_storage_path` | Debugging |

**Metrics.** The worker emits these as structured logs and Prometheus-style counters. The admin dashboard reads aggregates straight from SQL.

- Success rate per platform over 24 h, and blocked count per platform. Alert if blocked > 0.
- **Freshness.** p50 and p95 age of `latest_price.scraped_at` per platform for hot products. This is the headline SLO, with a target p95 under 30 min for hot items.
- **Match quality.** Auto-match rate, review-queue depth, and reviewer overturn rate.
- **Cache.** Hit ratio for `cmp:*` keys.
- **Tooling.** Sentry captures exceptions in the API and worker, Flower shows queue depth locally, and all logs are JSON with `run_id` correlation.

---

## 6. Scrape Job Lifecycle

The state machine below is enforced in code through the `scrape_runs.status` transitions. "StaleServed" is not a status of the run itself. It is the state the platform/location data enters whenever a run does not produce fresh data. It is drawn here to show that every failure path ends in a defined user experience.

```mermaid
stateDiagram-v2
    [*] --> Queued : Beat tick or on-demand trigger
    Queued --> Skipped : platform disabled or robots disallow
    Queued --> Running : worker picks job, gates pass
    Running --> Success : all pages parsed and upserted
    Running --> Partial : some pages failed or time budget hit
    Running --> Retry : timeout, 429 or 5xx
    Retry --> Running : backoff elapsed, attempts remain
    Retry --> Failed : attempts exhausted
    Running --> Blocked : 403 or challenge page detected
    Running --> Failed : parse error or schema drift
    Blocked --> StaleServed : circuit opened, admin alerted
    Failed --> StaleServed : last good price kept
    Partial --> StaleServed : only for items not refreshed
    state "Stale served" as StaleServed
    StaleServed --> Queued : next cycle or circuit half-open probe
    Success --> [*]
    Skipped --> [*]
```

**The half-open probe.** When a circuit's open period ends, exactly one low-cost request (a single page) is allowed through. If it succeeds, the circuit closes and normal cadence resumes. If it is blocked again, the open period doubles, up to 6 h, and the admin is alerted again. After three consecutive block cycles the platform is auto-disabled until an admin re-enables it.

---

## 7. Product Matching Design

The same product appears under different names on each platform. "Amul Taaza Toned Fresh Milk 500 ml" on one might be "Amul Taaza Milk (Pouch) - 500ml" on another. The comparator is only as good as its matching, so we use a **canonical product model** and a transparent, rule-based scorer.

### 7.1 Canonical Model

- **`canonical_products`.** `id`, `brand`, `name_normalised`, `variant` (for example "toned", "select", "sunflower"), `quantity_value` (in base unit), `base_unit` (g/ml/count), `pack_count`, `category_id`, `image_url`, `search_vector` (trigram on `brand || ' ' || name_normalised`).
- **`platform_products`.** `id`, `platform`, `platform_sku`, `raw_title`, `raw_brand`, `raw_quantity_text`, `image_url`, `url`, `canonical_product_id` (nullable), `match_confidence`, `match_method` (auto/llm/manual/seed), `active`.
- **`price_snapshots`.** Append-only: `platform_product_id`, `location_cluster_id`, `price`, `mrp`, `discount_pct`, `in_stock`, `eta_minutes`, `delivery_fee`, `scraped_at`, `scrape_run_id`.
- **`latest_price`.** One row per `(platform_product_id, location_cluster_id)`, upserted on every snapshot, so reads stay O(1).
- **`match_reviews`.** Pairs in the review band, with the scorer breakdown, the optional LLM verdict, and the admin decision.

### 7.2 Normalisation Rules

These are applied identically to platform titles and to canonical names, using shared code in `pricecore.normalise`:

1. **Case and characters.** Lowercase, Unicode NFKC, strip punctuation except `.` inside numbers, collapse whitespace.
2. **Brand extraction.** Use the platform-provided brand if present. Otherwise match the longest prefix against a brand dictionary with aliases, for example `{"aashirvaad","ashirvad","aashirwad"} -> aashirvaad` and `{"tata salt","tata"} -> tata`.
3. **Quantity regex.** `(?P<n>\d+(?:\.\d+)?)\s*(?P<u>kg|g|gm|gms|grams?|l|ltr|litre|liter|ml|pcs?|pack)` with multipack support `(\d+)\s*[x×]\s*...`. Converted to base units: 1 kg -> 1000 g, 1 L -> 1000 ml. "Pack of 2 x 500 ml" becomes `pack_count=2, quantity_value=500, base_unit=ml`.
4. **Noise removal.** Strip marketing and packaging tokens such as "fresh", "pouch", "pack", "combo offer", "new", "best price", "(pouch)" and "|". Remove the brand and quantity substrings so the name contains only the product identity.
5. **Variant detection.** Look up a curated list of identity-changing tokens: toned/full cream/double toned, select/multigrain/sharbati, sunflower/soyabean/mustard, iodised/rock/pink, masala/atta noodles. Variants are compared separately, because "Aashirvaad Atta" and "Aashirvaad Select Atta" are different products.
6. **Unit price.** `price / (quantity_value * pack_count) * 100`, giving price per 100 g, per 100 ml or per unit. This powers the "sort by unit price" option.

### 7.3 Scoring Formula and Thresholds

Candidate generation is cheap. We use the pg_trgm similarity of the normalised name, restricted to the same `base_unit`, filtered by brand when one is known, and capped at the top 10. Each candidate is then scored:

```
score = 0.40 * name_sim      (rapidfuzz token_set_ratio / 100 on normalised names)
      + 0.20 * brand_match   (1 exact/alias, 0.5 one side unknown, 0 mismatch)
      + 0.25 * qty_match     (1 if total quantity within 2 percent, else 0)
      + 0.10 * variant_match (1 same variant set, 0.5 one side has none, 0 conflict)
      + 0.05 * category_match
```

**Hard gates** apply before the weighted sum. A brand conflict where both sides are known, or a quantity mismatch above 2% after unit conversion, means **reject** whatever the score. Fortune Oil 1 L must never match Fortune Oil 5 L.

| Band | Score | Action |
|---|---|---|
| Auto-match | >= 0.88 | Link `canonical_product_id`, `match_method=auto` |
| Review | 0.70 to 0.88 | Link provisionally only if the Claude tie-breaker says SAME with confidence >= 0.8. Otherwise queue for admin review. Unlinked items are not shown in comparisons. |
| Reject | < 0.70, or any hard gate fails | Create a new `canonical_product` (or attach to a "needs curation" bucket) |

The **Claude tie-breaker** receives only the two normalised records (brand, name, variant, quantity, image URLs) and must return JSON: `{"verdict": "SAME|DIFFERENT|UNSURE", "confidence": 0-1, "reason": "..."}`. It is validated by Pydantic. Results are cached by pair hash, so each pair is asked about only once, and calls are rate-limited and budget-capped per day. The LLM never overrides a hard gate.

### 7.4 Matching Flow

```mermaid
flowchart TD
    IN["Incoming RawListing<br/>platform title, brand, qty text, price"] --> NZ["Normalise<br/>brand alias, qty regex, noise strip, variant"]
    NZ --> EX{"Already linked?<br/>same platform + sku"}
    EX -->|"yes"| KEEP["Reuse canonical link<br/>skip scoring"]
    EX -->|"no"| CG["Candidate generation<br/>pg_trgm top 10, same base_unit, brand filter"]
    CG --> HG{"Hard gates pass?<br/>brand and quantity"}
    HG -->|"no"| REJ["Reject candidate"]
    HG -->|"yes"| SC["Weighted score<br/>name, brand, qty, variant, category"]
    SC --> BAND{"Best score band"}
    BAND -->|"0.88 or more"| AUTO["Auto-match"]
    BAND -->|"0.70 to 0.88"| LLM["Claude tie-breaker<br/>JSON verdict, cached"]
    BAND -->|"below 0.70"| REJ
    LLM -->|"SAME, conf 0.8 or more"| AUTO
    LLM -->|"DIFFERENT"| REJ
    LLM -->|"UNSURE"| REV["Admin review queue"]
    REJ --> NEWC["Create new canonical_product"]
    AUTO --> LINK["Write canonical_product_id<br/>+ confidence + method"]
    REV -->|"admin approves"| LINK
    REV -->|"admin rejects"| NEWC
    KEEP --> OUT["Proceed to upsert snapshot"]
    LINK --> OUT
    NEWC --> OUT
```

### 7.5 Worked Example with the Brief's Sample Data

| Canonical product | Blinkit title (illustrative) | Zepto title (illustrative) | name_sim | brand | qty | variant | Score | Result |
|---|---|---|---|---|---|---|---|---|
| Amul Taaza Toned Milk 500 ml | "Amul Taaza Toned Fresh Milk 500 ml" | "Amul Taaza Toned Milk (Pouch) 500ml" | 1.00 (after noise strip, both are "taaza toned milk") | 1 | 1 | 1 | **1.00** | Auto |
| Tata Salt 1 kg | "Tata Salt Iodised 1 kg" | "Tata Salt - Vacuum Evaporated Iodised Salt 1kg" | 0.86 | 1 | 1 | 1 | 0.944 | Auto |
| Aashirvaad Atta 5 kg | "Aashirvaad Shudh Chakki Atta 5 kg" | "Aashirwad Whole Wheat Atta 5kg" | 0.74 | 1 (alias) | 1 | 1 | 0.896 | Auto |
| Fortune Sunflower Oil 1 L | "Fortune Sunlite Refined Sunflower Oil 1 L" | "Fortune Refined Sunflower Oil Pouch 1 l" | 0.90 | 1 | 1 | 1 | 0.96 | Auto |
| Maggi Masala Noodles 70 g | "Maggi 2-Minute Masala Noodles 70 g" | "Nestle Maggi Masala Instant Noodles 70g" | 0.83 | 1 | 1 | 1 | 0.932 | Auto |
| *Counter-example* | "Aashirvaad Shudh Chakki Atta 5 kg" | "Aashirvaad Select Sharbati Atta 5 kg" | 0.72 | 1 | 1 | 0 (variant conflict) | 0.838 | Review. Claude says DIFFERENT, so a new canonical product is created |
| *Counter-example* | "Fortune Sunflower Oil 1 L" | "Fortune Sunflower Oil 5 L" | n/a | 1 | **gate fail** | n/a | n/a | Rejected by quantity gate |

Once matching is done, the comparison for pincode 411001 reads as follows. In stock and fresh is assumed. Bold marks the lowest price, which is highlighted in the UI.

| Product | Blinkit | Zepto | Lowest | Saving vs other |
|---|---|---|---|---|
| Amul Milk 500 ml | ₹34 | **₹32** | Zepto | ₹2 (5.9%) |
| Tata Salt 1 kg | ₹28 | **₹26** | Zepto | ₹2 (7.1%) |
| Aashirvaad Atta 5 kg | ₹265 | **₹259** | Zepto | ₹6 (2.3%) |
| Fortune Oil 1 L | **₹145** | ₹149 | Blinkit | ₹4 (2.7%) |
| Maggi 70 g | **₹14** | ₹15 | Blinkit | ₹1 (6.7%) |

**Lowest-price rule.** The highlight is chosen only among offers that are `in_stock = true`, serviceable at the user's location, and not expired (scraped within 6 h). Ties are broken by lower ETA, then by fresher `scraped_at`. Stale offers (30 min to 6 h old) can still win, but carry a stale badge.

---

## 8. User Search Request Flow

A search is served entirely from our own stores. Redis holds the assembled comparison payload, and Postgres is the source of truth. The response carries everything the UI needs: the lowest-price flag, ETA, `last_updated`, and the stale flag per offer.

```mermaid
sequenceDiagram
    autonumber
    actor U as Shopper
    participant Web as Next.js (Vercel)
    participant API as FastAPI /api/v1
    participant R as Redis cache
    participant DB as Postgres (pg_trgm)
    participant Bk as Celery broker

    U->>Web: types "amul milk", pincode 411001
    Web->>Web: debounce 250 ms, TanStack Query key [search, q, pin, sort, filters]
    Web->>API: GET /compare/search?q=amul milk&pincode=411001&sort=price_asc
    API->>API: validate (Pydantic), resolve pincode to cluster PUNE_C1
    API->>R: GET search:v{ver}:PUNE_C1:hash(q, filters)
    alt cache hit (TTL 60 s)
        R-->>API: cached comparison JSON
    else cache miss
        API->>DB: trigram search canonical_products, top 20
        DB-->>API: canonical ids
        API->>DB: SELECT latest_price JOIN platform_products WHERE cluster = PUNE_C1
        DB-->>API: offers per platform (price, mrp, stock, eta, scraped_at)
        API->>API: compute discount, unit price, freshness, lowest flag
        API->>R: SET search key, TTL 60 s
    end
    opt any hot offer older than 30 min
        API->>Bk: enqueue on-demand refresh (SETNX lock 5 min)
    end
    API-->>Web: 200 results with offers, is_lowest, eta_minutes, last_updated, is_stale
    Web-->>U: comparison table, lowest price highlighted, stale badges, filter and sort controls
```

The response shape is defined once in `/packages/shared` and generated from the FastAPI OpenAPI schema with `openapi-typescript`:

```json
{
  "query": "amul milk",
  "location": { "pincode": "411001", "cluster": "PUNE_C1", "approximate": false },
  "results": [{
    "canonical_id": "c_8812",
    "name": "Amul Taaza Toned Milk",
    "quantity": "500 ml",
    "image_url": "https://.../amul-taaza-500.webp",
    "offers": [
      { "platform": "zepto",   "price": 32, "mrp": 34, "discount_pct": 5.9, "in_stock": true,
        "eta_minutes": 9,  "unit_price_per_100": 6.4, "last_updated": "2026-12-11T10:42:00+05:30",
        "is_stale": false, "is_lowest": true },
      { "platform": "blinkit", "price": 34, "mrp": 34, "discount_pct": 0, "in_stock": true,
        "eta_minutes": 11, "unit_price_per_100": 6.8, "last_updated": "2026-12-11T10:05:00+05:30",
        "is_stale": true, "is_lowest": false }
    ]
  }]
}
```

Filtering by platform, in-stock only, or max price, and sorting by price, unit price, discount or ETA, all happen server-side, so mobile and web behave the same. The client sorts locally only for instant feedback when a sort toggle changes.

---

## 9. Data Flow and Freshness

This view shows how a price travels from a source platform to the shopper's screen, and where freshness is lost or bounded at each hop. In the worst case, a hot product's price is roughly 15 min (refresh interval) + about 1 min (pipeline) + 60 s (search cache) + 30 s (client stale time) old. That is about 17 minutes, and the "last updated" timestamp always shows the exact age.

```mermaid
flowchart LR
    subgraph Sources["Sources"]
        S1["Blinkit"]
        S2["Zepto"]
        S3["Instamart / others"]
        S4["Partner feed"]
        S5["Seed dataset"]
    end

    subgraph Collect["Collection - Celery workers"]
        AD["Adapters<br/>fetch + parse"]
        NM["Normalise + match"]
    end

    subgraph Persist["Persistence - Postgres"]
        SNAP["price_snapshots<br/>append-only history"]
        LATEST["latest_price<br/>one row per sku x cluster"]
        CAN["canonical_products"]
    end

    subgraph Serve["Serving"]
        RC["Redis<br/>search:* TTL 60 s<br/>cmp:* TTL 300 s"]
        API2["FastAPI compare endpoints"]
    end

    subgraph Client["Client"]
        TQ["TanStack Query<br/>staleTime 30 s, refetch on focus"]
        UI["Comparison UI<br/>lowest highlight, ETA, badges"]
    end

    S1 -->|"hot 15 min, warm 60 min, cold 6 h"| AD
    S2 -->|"same tiers"| AD
    S3 -->|"same tiers"| AD
    S4 -->|"feed schedule, e.g. hourly"| AD
    S5 -->|"on boot and as fallback"| AD
    AD -->|"raw listings, seconds"| NM
    NM --> CAN
    NM -->|"insert"| SNAP
    NM -->|"upsert"| LATEST
    NM -->|"invalidate on write"| RC
    LATEST -->|"read on cache miss"| API2
    RC -->|"read on hit"| API2
    API2 -->|"JSON with last_updated and is_stale"| TQ
    TQ --> UI
```

**Freshness labels.** These are computed on the server from `now() - scraped_at`, so every client renders them the same way:

| Age | Label | Eligible for "lowest price" | UI treatment |
|---|---|---|---|
| 0 to 30 min | Fresh | Yes | Normal row, "Updated 7 min ago" |
| 30 min to 6 h | Stale | Yes, with badge | Amber "Stale" badge, tooltip shows the exact time |
| Over 6 h | Expired | No | Greyed row, "Price may have changed" |
| Never collected, or seed only | Demo | Yes, in demo mode | "Sample data" badge |

`price_snapshots` keeps history. That enables a small "price trend (7 days)" sparkline, and lets us show interviewers that we model time-series data correctly. Snapshots older than 90 days are rolled up into daily min/avg/max by a nightly Beat job.

---

## 10. AI Feature Design: Natural-Language Search and Smart Basket

**Goal.** A shopper can type "I need milk, atta and oil for the week, cheapest overall, delivered fast" or paste a shopping list. The system returns a priced basket per platform and recommends the cheapest overall option, including delivery and handling fees, along with the ETA.

**Principle: the LLM interprets, code computes.** Claude is used for two things only:

1. **Parsing.** It turns free text into a validated structure: items with quantities, and constraints such as max ETA, preferred platforms or a budget.
2. **Explaining.** It writes a short, friendly explanation of the decision.

All prices, totals and the optimisation itself are deterministic Python running against our database. The model never invents a price. If Claude is unavailable, or the output fails validation, a rule-based parser (split on commas and "and", then run quantity regex) takes over and the feature still works.

**Smart-basket algorithm (deterministic).**

1. Resolve each parsed item to a canonical product, using the same search as Section 8. Ambiguous items such as "oil" are returned as choices for the user to confirm.
2. For each platform *p* serviceable at the user's cluster, compute `subtotal_p = sum(price of in-stock offer)`, then `total_p = subtotal_p + delivery_fee_p(subtotal_p) + handling_fee_p + small_cart_fee_p`. Fee rules are stored per platform in a `platform_fee_rules` table, maintained manually and versioned, because fees also change.
3. Rank platforms by `total_p`, mark missing items, and apply constraints such as max ETA.
4. **Split-basket check.** Compute the cheapest two-platform split, assigning each item to its cheapest platform and then adding both platforms' fees. Recommend it only if it saves more than ₹30 compared with the best single platform, since splitting means two deliveries.
5. Return the structured result. Claude then writes a two-sentence explanation from that JSON.

Example using the sample prices, with all five items, fees ignored for clarity: Blinkit totals ₹34+28+265+145+14 = **₹486** and Zepto totals ₹32+26+259+149+15 = **₹481**. Zepto is cheapest overall by ₹5, even though Blinkit wins on oil and Maggi. A split would save only ₹5 more (₹476), and that is below the ₹30 threshold once a second delivery fee is added, so we recommend Zepto alone.

```mermaid
sequenceDiagram
    autonumber
    actor U as Shopper
    participant Web as Next.js
    participant API as FastAPI AI service
    participant CL as Claude API
    participant CMP as Comparison service
    participant DB as Postgres

    U->>Web: "milk, atta, oil, salt and maggi, cheapest overall"
    Web->>API: POST /ai/basket with text and pincode
    API->>CL: parse request with JSON schema tool, items and constraints
    CL-->>API: items list with qty hints, constraints
    API->>API: validate with Pydantic, fallback to rule parser on failure
    API->>CMP: resolve items to canonical products for cluster
    CMP->>DB: latest_price for all candidates and platforms
    DB-->>CMP: offers
    CMP-->>API: per-item offers
    API->>API: compute per-platform totals with fee rules, split-basket check
    API->>CL: explain this result JSON in two sentences, no new numbers
    CL-->>API: explanation text
    API-->>Web: baskets per platform, recommendation, savings, explanation
    Web-->>U: basket cards, cheapest highlighted, add-all-to-cart links
```

**Guardrails.**

- Max 1 parse call and 1 explain call per request.
- Per-user rate limit of 10 requests/min through a Redis bucket.
- A daily spend cap set by `AI_DAILY_TOKEN_BUDGET`.
- Prompts contain no PII beyond the shopping text.
- Model outputs are validated and never executed.
- The explanation step receives only the computed JSON and is told not to introduce new figures. A post-check verifies that every ₹ amount in the text appears in the JSON.

---

## 11. Illustrative Code

### 11.1 Adapter Base Class

```python
# apps/worker/pricecore/adapters/base.py  (illustrative)
from abc import ABC, abstractmethod
from typing import AsyncIterator
from tenacity import retry, stop_after_attempt, wait_exponential_jitter, retry_if_exception_type
from pricecore.errors import Blocked, RobotsDisallowed, Transient, RateLimited
from pricecore.models import WorkUnit, RawPage, RawListing, MatchedListing
from pricecore import policy, ratelimit, circuit, normalise, matcher, store

class SourceAdapter(ABC):
    platform: str
    kind: str  # seed | partner | public_json | browser

    @abstractmethod
    async def fetch_page(self, unit: WorkUnit, cursor: str | None) -> RawPage: ...
    @abstractmethod
    def parse(self, page: RawPage) -> tuple[list[RawListing], str | None]: ...

    @retry(retry=retry_if_exception_type((Transient, RateLimited)),
           wait=wait_exponential_jitter(initial=2, max=60), stop=stop_after_attempt(4))
    async def _fetch_polite(self, unit: WorkUnit, cursor: str | None) -> RawPage:
        await ratelimit.acquire(self.platform)          # Redis token bucket
        page = await self.fetch_page(unit, cursor)
        if page.is_challenge or page.status == 403:
            raise Blocked(self.platform)                # never retried, never evaded
        return page

    async def run(self, unit: WorkUnit) -> list[MatchedListing]:
        if not policy.allows(self.platform, self.kind, unit.path):
            raise RobotsDisallowed(self.platform)
        if circuit.is_open(self.platform):
            return []                                   # caller marks data as stale-served
        listings, cursor, pages = [], None, 0
        while pages < policy.max_pages(self.platform):
            items, cursor = self.parse(await self._fetch_polite(unit, cursor))
            listings += items; pages += 1
            if not items or cursor is None:
                break
        matched = [matcher.match(normalise.listing(x)) for x in listings]
        await store.upsert_snapshots(matched, unit)     # snapshots + latest_price + cache invalidation
        return matched
```

### 11.2 Matching Scorer

```python
# apps/worker/pricecore/matcher/score.py  (illustrative)
from dataclasses import dataclass
from rapidfuzz import fuzz

AUTO, REVIEW = 0.88, 0.70
W = {"name": 0.40, "brand": 0.20, "qty": 0.25, "variant": 0.10, "category": 0.05}

@dataclass
class Norm:
    brand: str | None
    name: str            # noise-stripped, brand and qty removed
    variants: frozenset[str]
    qty_total: float     # quantity_value * pack_count, base units
    base_unit: str
    category: str | None

def _brand(a: Norm, b: Norm) -> float:
    if a.brand and b.brand:
        return 1.0 if a.brand == b.brand else 0.0
    return 0.5

def _variant(a: Norm, b: Norm) -> float:
    if not a.variants or not b.variants:
        return 0.5
    return 1.0 if a.variants == b.variants else 0.0

def score(a: Norm, b: Norm) -> tuple[float, str]:
    # hard gates: different brand or different pack size is never the same SKU
    if a.brand and b.brand and a.brand != b.brand:
        return 0.0, "reject"
    if a.base_unit != b.base_unit or abs(a.qty_total - b.qty_total) > 0.02 * max(a.qty_total, b.qty_total):
        return 0.0, "reject"
    s = (W["name"] * fuzz.token_set_ratio(a.name, b.name) / 100
         + W["brand"] * _brand(a, b)
         + W["qty"] * 1.0
         + W["variant"] * _variant(a, b)
         + W["category"] * (1.0 if a.category and a.category == b.category else 0.5))
    band = "auto" if s >= AUTO else "review" if s >= REVIEW else "reject"
    return round(s, 3), band
```

---

## 12. Why This Design Holds Up in an Interview

- **Real data is handled, not just mocked.** The adapter contract, location clustering, pagination, token-bucket rate limiting, retries, error taxonomy and the `scrape_runs` audit trail are the same machinery a production comparator needs. Mock data is just one adapter behind the same interface.
- **Responsible by design.** Collection is gated by robots.txt and a per-platform ToS policy, and runs at conservative rates. A block is treated as a stop signal, not an obstacle to get around. This protects the business legally and is the honest engineering answer. The scalable production path is official partner or affiliate feeds, and the `PartnerFeedAdapter` slot is already there.
- **Users never see a broken page.** Snapshots plus freshness labels mean the UI always has an answer and is always honest about how old it is.
- **Matching is explainable.** Every link stores its score breakdown and method (auto, llm, manual). The LLM is limited to an ambiguous band and can never override hard gates.
- **The AI is useful and safe.** Claude interprets language and explains results, while prices and optimisation stay deterministic and auditable.
