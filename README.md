# QuickCompare + Marketplace

A quick-commerce **price comparator** (Blinkit, Zepto, Instamart, compared **per pincode**) and a **multi-vendor grocery marketplace** (customer, vendor, admin), sharing one FastAPI backend and one PostgreSQL database.

## Live demo

| What | URL |
|---|---|
| **Task 1**: price comparison (Blinkit / Zepto / Instamart) | https://quickcompare-marketplace.vercel.app/ |
| **Task 2**: multi-vendor marketplace | https://quickcompare-marketplace.vercel.app/shop |
| **Task 3**: REST API docs (Swagger) | https://quickcompare-api-production.up.railway.app/docs |
| API health (app + database) | https://quickcompare-api-production.up.railway.app/readyz |

Hosting: frontend on **Vercel**, API on **Railway** (Docker), database on **Supabase** (Mumbai), 15-minute price refresh on **GitHub Actions**. Demo accounts are listed under [Demo accounts](#demo-accounts-seed-data).

| | |
|---|---|
| Frontend | Next.js (App Router) · TypeScript · Tailwind CSS |
| Backend | Python 3.11 · FastAPI · Pydantic v2 · SQLAlchemy 2 · Alembic |
| Database | PostgreSQL 16 (Supabase in production, Docker locally) with `pg_trgm` |
| Data collection | httpx (async requests) · BeautifulSoup · Playwright (only where permitted) · rapidfuzz matching |
| Scheduling | APScheduler locally · **GitHub Actions cron every 15 min** in production |
| Auth | JWT bearer tokens + role-based access (customer / vendor / admin) |
| CI | GitHub Actions: ruff, migrations, pytest, Next.js lint + build |

---

## 1. What it does

### Task 1: price comparison
- Search a grocery item ("amul milk") and pick a **pincode**. See every platform's price, MRP, discount, stock, delivery ETA, unit price and **last-updated time**.
- The **cheapest in-stock** offer is highlighted. Out-of-stock offers are never marked lowest, and prices older than 30 minutes get a **Stale** badge.
- Filter by platform, sort by price, unit price or savings, and show in-stock items only.

### Task 2: marketplace
- **Customer:** browse, search, filter by category or price, cart, checkout (mock payment), order history with per-vendor status.
- **Vendor:** register (starts *pending*), product CRUD, price and inventory, see own orders, move status pending → accepted → shipped → delivered.
- **Admin:** approve or reject vendors, manage categories (with commission rates) and products, see all orders, run settlements, and watch data health (scrape runs).
- **Bonus:**
  - **Vendor-wise order splitting:** one order becomes one sub-order per vendor.
  - **Commission per item:** vendor override, otherwise the category rate, otherwise the default, with the rate snapshotted at order time.
  - **GST on commission**, **payout per vendor**, and a **settlement** step.

### Task 3: backend and database
- 11 required entities plus supporting tables (see [Data model](#4-data-model)).
- REST + CRUD, foreign keys and CHECK constraints, JWT + RBAC, Pydantic validation, and a single error format:
  ```json
  {"error": {"code": "OUT_OF_STOCK", "message": "Only 2 left of Tata Salt 1kg", "details": {}}}
  ```

---

## 2. Architecture

```mermaid
flowchart LR
  U[Shopper / Vendor / Admin] -->|HTTPS| W[Next.js on Vercel]
  W -->|REST /api/v1 + JWT| A[FastAPI on Railway]
  A -->|SQL| D[(PostgreSQL · Supabase)]
  C[GitHub Actions cron<br/>every 15 min] -->|python -m app.jobs.refresh| P
  subgraph P[Collection pipeline]
    direction LR
    F[fetch via adapter] --> R[parse] --> N[normalise] --> M[match] --> S[append snapshot]
  end
  P -->|writes product_prices| D
  P -.->|seed · fixtures · permitted sources| X[Data sources]
```

**Key decision: no request ever scrapes a website.**
- Collection runs on a schedule and appends **timestamped snapshots**. Search only reads Postgres.
- So user latency never depends on a third-party site, and a blocked source can't break the site.
- If a source fails, the last known price is shown with its real age, plus a "Stale" badge after 30 minutes.

The full design write-ups (with the 3–4 day "production" version) are in [`architecture/`](architecture/).

---

## 3. Data extraction (Blinkit / Zepto)

| Mode | How | Status in this repo |
|---|---|---|
| `seed` | The brief's sample prices, for 3 platforms × 2 pincodes, with small per-cycle jitter so timestamps move | **On**: this is what the 15-min cycle runs |
| `fixture` | **BeautifulSoup** parses saved, synthetic HTML pages, both JSON-LD `ItemList` and CSS-selector product cards, across **2 pages (pagination)** | Built and tested (`tests/test_pipeline.py`); not in the scheduled cycle |
| `feed` / `public_html` | **httpx**, honest User-Agent, timeout, retry with exponential backoff on 429/5xx honouring `Retry-After`; 403 or a challenge page means stop | Implemented, **disabled** |
| `browser` | **Playwright** headless Chromium for JS-rendered pages, setting the delivery location like a user | Example only, **disabled** |

How the pipeline works ([`backend/app/comparator`](backend/app/comparator)):
1. **Work units:** platform × pincode × search term. Each unit is one search page (20–40 items), so 15 requests cover 5 products on 3 platforms.
2. **Policy gate** ([`policy.py`](backend/app/comparator/policy.py)): is the platform enabled, is the mode allowed, does robots.txt allow it. Then a per-platform **token-bucket rate limit** (1 request every 2 s).
3. **Errors:**
   - 429 or 5xx: retry with backoff.
   - 403, a CAPTCHA or a Cloudflare challenge: raise `Blocked`, open the **circuit breaker** for 30 min and stop that platform.
   - Layout change: raise `ParseError`, save the payload to `backend/var/samples/` and keep the old prices.
4. **Normalise:** brand aliases (Aashirwad → aashirvaad), quantity regex converted to base units (5 kg → 5000 g), noise words removed, unit price per 100 g/ml.
5. **Match** ([`matcher.py`](backend/app/comparator/matcher.py)):
   - Score = 0.40·name (rapidfuzz `token_set_ratio`) + 0.20·brand + 0.25·quantity + 0.10·variant + 0.05·category.
   - **Hard gates:** a brand conflict, or quantities more than 2% apart, means no match.
   - **Bands:** a score of 0.88 or more auto-links; 0.70–0.88 goes to admin review; below 0.70 creates a new product.
   - Worked example: "Tata Salt Iodised 1 kg" (Blinkit) and "Tata Salt 1kg" (Zepto) score **0.944**, so they auto-match.
6. **Store:** upsert `platform_products`, then **append** a `product_prices` row (pincode, price, MRP, stock, ETA, `scraped_at`), plus a `scrape_runs` audit row.

**Compliance stance.** Blinkit and Zepto use Cloudflare, JavaScript rendering and CAPTCHAs.
- We **do not** solve CAPTCHAs, rotate proxies, use stealth plugins or spoof location.
- A block is a signal to stop and back off.
- Live adapters stay disabled unless robots.txt and the ToS allow them, or a partner feed exists. Partner or affiliate feeds are the real production answer.

### Multiple pincodes
Quick-commerce prices and stock belong to a **dark store**, and each pincode is served by one. So every snapshot carries a `pincode`, and search takes `?pincode=`. The demo tracks 560001 and 560103. At 560103 the prices differ and Blinkit milk is out of stock.

At national scale (about 19k pincodes) we would:
- **group pincodes by dark store**,
- refresh only **active** pincodes,
- refresh **popular items more often**,
- refresh **on demand** for a new pincode, showing stale data meanwhile.

---

## 3a. Where AI fits in data collection (design)

> **Status:** this section is a **design proposal** for the next iteration. The deterministic pipeline above is built and tested. The AI helpers below are **not built yet**.

We compared three ways to collect prices:

| | **Classic pipeline** (built) | **LLM computer use** (Claude API, screenshots + clicks) | **Claude in Chrome / browser MCP** (a person's own Chrome) |
|---|---|---|---|
| Speed | ms–s per page | Several seconds **per action** | Same, and one desktop only |
| Cost at 30 pages × 96 runs/day | ~free | High: a model call with a screenshot per step | High |
| Same output every time | ✅ | ❌ | ❌ |
| Runs as a 15-min server job | ✅ | ⚠️ needs a sandboxed VM | ❌ needs a live desktop session |
| Gets past Cloudflare / CAPTCHA | No (by design) | **No**: it is still automated traffic, and the model won't solve CAPTCHAs | **No**, and it would risk the person's own accounts |
| Survives a layout change | ❌ raises `ParseError` | ✅ reads pages like a human | ✅ |
| **Best role** | **The collector** | **Repairing a broken parser, exploring a new site** | **Developer research while building an adapter** |

**Decision: a deterministic pipeline with AI helpers.** The classic pipeline does the high-volume work. An LLM is used only where judgement matters and volume is low. AI never bypasses access controls, and the same ToS and robots.txt rules apply whether code or AI does the fetching.

```mermaid
flowchart TD
  S[Scheduler · every 15 min] --> G{Policy gate<br/>allowed? rate limit? circuit closed?}
  G -- no --> K[Skip · keep last price · Stale badge]
  G -- yes --> F[Adapter fetch<br/>httpx / BeautifulSoup / Playwright]
  F -->|403 · CAPTCHA| B[Stop platform 30 min<br/>alert admin · never evade]
  F --> P{Parser OK?}
  P -- yes --> N[Normalise] --> M{Match score}
  P -- "ParseError (layout changed)" --> AI1["AI helper 1: Claude API reads the saved HTML as text<br/>→ listings as strict JSON + suggested new selectors"]
  AI1 --> V{Schema valid and<br/>sane prices?}
  V -- yes --> N
  V -- no --> Q1[Saved sample → developer fixes the adapter]
  AI1 -.->|selector suggestion| DEV[Developer reviews the PR]
  M -- "≥ 0.88" --> W[(Append price snapshot)]
  M -- "< 0.70" --> NEW[New canonical product] --> W
  M -- "0.70–0.88" --> AI2["AI helper 2: Claude same-product check<br/>cannot override the brand/quantity hard gates"]
  AI2 -- "SAME, confidence ≥ 0.8" --> W
  AI2 -- unsure --> Q2[Admin review queue]
  R["AI helper 3 (offline, by a person): Claude in Chrome /<br/>computer use explores a new platform's public pages<br/>and drafts a new adapter + fixtures"] -.-> F
```

**Guardrails for every AI step:**
- Text in, JSON out against a Pydantic schema.
- Prices sanity-checked against the last snapshot (e.g. reject a change of more than 50%).
- A daily token budget.
- Every AI decision logged with `match_method = "llm"` for audit.
- The model never sees credentials, and its output never runs as code.

**Interview line:** *"AI goes where it adds judgement, not cost: the classic pipeline collects, Claude repairs and breaks ties, and nothing bypasses protections."*

---

## 3b. Data flows

### Price refresh (every 15 minutes)

```mermaid
sequenceDiagram
  autonumber
  participant GH as GitHub Actions cron
  participant PL as Pipeline (app.jobs.refresh)
  participant AD as Source adapter
  participant DB as Postgres (Supabase)
  GH->>PL: run one cycle
  loop each platform × pincode × term
    PL->>PL: policy gate + token bucket (1 req / 2 s)
    PL->>AD: fetch(term, pincode, page)
    AD-->>PL: RawPage (has_next)
    PL->>PL: parse → normalise → match
    PL->>DB: upsert platform_product, append product_prices row
  end
  PL->>DB: scrape_runs row (ok / partial / blocked / skipped)
```

### Shopper search

```mermaid
sequenceDiagram
  autonumber
  participant U as Browser (Next.js)
  participant API as FastAPI /compare/search
  participant DB as Postgres
  U->>API: GET ?q=milk&pincode=560103&sort=price
  API->>DB: fuzzy match canonical products (ILIKE / pg_trgm)
  API->>DB: latest snapshot per listing for that pincode (DISTINCT ON)
  API->>API: is_lowest (cheapest in stock), discount %, unit price, is_stale
  API-->>U: results + data_freshness
  U->>U: table with Lowest / Stale / Out-of-stock badges
```

### Checkout (one database transaction)

```mermaid
sequenceDiagram
  autonumber
  participant C as Customer
  participant API as FastAPI /checkout
  participant DB as Postgres
  C->>API: POST shipping_address, payment_method=mock
  API->>DB: SELECT inventory ... FOR UPDATE (ordered by product_id)
  alt any line short or unavailable
    API-->>C: 409 OUT_OF_STOCK / PRODUCT_UNAVAILABLE (nothing changed)
  else all good
    API->>DB: decrement stock
    API->>DB: insert order + one vendor_order per vendor + order_items (snapshots)
    API->>DB: payment (mock, captured) + commission per item
    API->>DB: vendor_order totals: commission, GST once, payout
    API->>DB: clear cart · COMMIT
    API-->>C: 201 order with vendor sub-orders
  end
```

### Vendor sub-order lifecycle

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> accepted
  pending --> cancelled: restores stock
  accepted --> shipped
  accepted --> cancelled: restores stock
  shipped --> delivered
  delivered --> [*]: due for settlement
```

---

## 3c. Tech stack and why

| Layer | Choice | Why | Brief preferred? |
|---|---|---|---|
| Web | Next.js + TypeScript + Tailwind | React per the brief; typed API client; fast to build clean tables | ✅ |
| API | FastAPI + Pydantic v2 | Async, automatic OpenAPI `/docs`, same language as the scrapers | ✅ |
| ORM / migrations | SQLAlchemy 2 + Alembic | Explicit relationships, row locks, versioned schema | — |
| Database | PostgreSQL 16 / Supabase | Transactions + `FOR UPDATE`, exact `NUMERIC` money, `pg_trgm` fuzzy search | ✅ |
| Collection | httpx · BeautifulSoup · Playwright | The tools the brief lists; Playwright only where permitted | ✅ |
| Matching | rapidfuzz + rules (Claude as tie-break, designed) | Explainable, deterministic score | — |
| Scheduling | APScheduler (local) · GitHub Actions cron (prod) | Free, logged, works while the free-tier API sleeps | — |
| Auth | JWT + role dependencies | Same mechanism for web and a future mobile app | — |
| AI tooling | Claude Code (Opus plans and reviews, Sonnet builds) | Task 4 | ✅ |
| CI / hosting | GitHub Actions · Railway · Vercel · Supabase | Free tiers, deploy from Git | yes |

---

## 4. Data model

```mermaid
erDiagram
  users ||--o| vendors : "is"
  users ||--o{ orders : places
  users ||--o| carts : has
  carts ||--o{ cart_items : contains
  vendors ||--o{ products : sells
  categories ||--o{ products : groups
  categories ||--o{ categories : parent
  products ||--|| inventory : stock
  orders ||--o{ vendor_orders : "split into"
  vendors ||--o{ vendor_orders : fulfils
  vendor_orders ||--o{ order_items : contains
  order_items ||--|| commissions : earns
  orders ||--o{ payments : "paid by"
  platforms ||--o{ platform_products : lists
  canonical_products ||--o{ platform_products : "matched to"
  platform_products ||--o{ product_prices : "snapshots (per pincode)"
  platforms ||--o{ scrape_runs : audited
  products }o--o| canonical_products : "optional link"
```

**Brief entity → table mapping:** Users → `users` · Vendors → `vendors` · Products → `products` · Categories → `categories` · Inventory → `inventory` · Orders → `orders` (+ `vendor_orders`) · Order_Items → `order_items` · Payments → `payments` · Commissions → `commissions` · Product_Prices → `product_prices` · Platforms → `platforms`.

**Design choices to note:**
- Money is `NUMERIC(12,2)`, never float.
- `order_items` **snapshot** the name and price, and `commissions` snapshot the rate, so later edits never change past orders or payouts.
- Constraints: `CHECK (stock >= 0)`, `CHECK (price <= mrp)`, unique `(cart_id, product_id)` and unique `(order_id, vendor_id)`.
- Checkout locks inventory rows with `SELECT … FOR UPDATE` in product-id order. This prevents overselling (two buyers can't both get the last unit) and deadlocks.
- `product_prices` is append-only. "Latest price" is a `DISTINCT ON` query over an index on `(platform_product_id, pincode, scraped_at)`.

**Commission worked example** (tested in [`test_cart_checkout.py`](backend/tests/test_cart_checkout.py)):

| ₹ | FreshMart | DailyNeeds |
|---|---|---|
| Items | 774.00 | 366.00 |
| Commission (category 8%/6%; DailyNeeds override 7%) | 59.00 | 25.62 |
| GST 18% on commission | 10.62 | 4.61 |
| **Payout** | **704.38** | **335.77** |

The order total is ₹1,140.00, and payout + commission + GST adds back exactly to each vendor's items total.

---

## 5. API

Interactive docs at **`/docs`** (Swagger) when the API is running. Full contract: [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md).

| Area | Endpoints (prefix `/api/v1`) |
|---|---|
| Auth | `POST /auth/register`, `/auth/register-vendor`, `/auth/login`, `GET /auth/me` |
| Catalog | `GET /categories`, `/products?q&category&min_price&max_price&in_stock&sort&page`, `/products/{slug}` |
| Cart / orders | `GET/POST /cart`, `PATCH/DELETE /cart/items/{id}`, `POST /checkout`, `GET /orders`, `/orders/{id}` |
| Vendor | `/vendor/me`, `/vendor/products` (CRUD), `PUT /vendor/products/{id}/inventory`, `/vendor/orders`, `PATCH /vendor/orders/{id}/status`, `/vendor/summary` |
| Admin | `/admin/vendors` (+ approve/reject), `/admin/categories` (CRUD), `/admin/products`, `/admin/orders`, `/admin/settlements` (+ mark-paid), `/admin/scrape-runs` |
| Compare | `GET /compare/search?q&pincode&sort&in_stock_only&platforms`, `/compare/products/{id}`, `/compare/platforms`, `/compare/pincodes` |
| Health | `GET /healthz`, `GET /readyz` (includes `data_freshness`, so a stopped scheduler is visible) |

---

## 6. Run it locally

**Prerequisites:** Docker, Python 3.11 with [uv](https://docs.astral.sh/uv/), Node 20+.

```bash
# 1. Database (Postgres 16 + pg_trgm on localhost:5433)
docker compose up -d db

# 2. Backend
cd backend
cp .env.example .env            # then set JWT_SECRET_KEY
uv sync
uv run alembic upgrade head
uv run python -m app.seed       # demo accounts, vendors, products, first price refresh
uv run uvicorn app.main:app --reload --port 8000     # http://localhost:8000/docs

# 3. Frontend (new terminal)
cd frontend
cp .env.example .env.local      # NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
npm install
npm run dev                     # http://localhost:3000
```

### Demo accounts (seed data)

| Role | Email | Password |
|---|---|---|
| Admin | admin@demo.local | Admin@123 |
| Vendor (approved) | freshmart@demo.local | Vendor@123 |
| Vendor (approved, 7% commission) | dailyneeds@demo.local | Vendor@123 |
| Vendor (pending approval) | greenbasket@demo.local | Vendor@123 |
| Customer | customer@demo.local | Customer@123 |

These are public demo credentials for seeded data only.

---

## 7. Tests

```bash
cd backend && uv run pytest          # needs the Docker DB; uses database qcommerce_test
cd frontend && npm run test:e2e      # Playwright, against running servers on :3000 / :8000
```

**Backend:**
- auth and RBAC (401/403 boundaries, tampered/expired tokens),
- catalog filters,
- cart limits,
- checkout (exact commission maths, out-of-stock rollback, a **concurrent last-unit purchase**),
- vendor status transitions and stock restore,
- admin approval, categories and settlements,
- matcher (5 positive matches, 2 counter-examples),
- normaliser,
- pipeline (snapshots append, pincodes differ, blocked → circuit open, parse error → partial),
- fixture pagination, HTTP retry and backoff,
- compare API (lowest, stale, pincode),
- edge-case fuzzing: junk JSON never returns a raw 500.

**Frontend:** Playwright tests for every page and every role, including error and empty states and a 375 px mobile layout.

---

## 8. Deployment

| Piece | Where | Config |
|---|---|---|
| Database | Supabase (Mumbai) | Use the **Session pooler** URL (IPv4). `uv run python scripts/setup_supabase.py` asks for the DB password (hidden), then migrates and seeds. |
| API | **Railway** (live, Docker, root `backend/`); Render also supported via [`render.yaml`](render.yaml) | `DATABASE_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS`, `SCHEDULER_ENABLED=false` |
| Web | Vercel (root `frontend/`) | `NEXT_PUBLIC_API_URL=https://<api>/api/v1` |
| 15-min refresh | GitHub Actions [`refresh-prices.yml`](.github/workflows/refresh-prices.yml) | Repository secret `DATABASE_URL`; optional variable `API_BASE_URL` to wake the API |

Why GitHub Actions for the cron:
- Render's free web service sleeps when idle, so an in-process timer would stop.
- The Action runs on schedule even then, logs every run, and has a "Run workflow" button for demos.
- GitHub may start scheduled runs a few minutes late. The UI's "updated N min ago" shows the true age of every price.

Troubleshooting the refresh job (admins):
- Each run first runs `scripts/check_db_url.py`. It prints only the URL's shape (user, host, password length, flags for brackets, quotes or unencoded characters) and never the password, then names the problem: wrong password, unknown project ref, DNS or SSL.
- `password authentication failed for user "postgres"` means the host and ref are right but the password is wrong. Reset it in Supabase, re-run `setup_supabase.py`, paste the new URL into the secret, and check that "Last updated" changed.
- Check a URL locally (hidden input): `cd backend; uv run python scripts/check_db_url.py`

### Environment variables and secrets
- Every secret comes from the environment. Validation is by `pydantic-settings` ([`config.py`](backend/app/core/config.py)).
- Only `.env.example` files are committed.
- `.gitignore` covers `.env*`, `env/`, `venv/`, keys and logs.
- [`scripts/check_secrets.sh`](scripts/check_secrets.sh) runs before each push. It fails if a secret file name or a credential pattern (database URL with password, tokens, private keys) would be committed.

---

## 9. How AI was used (Task 4)

Built with **Claude Code**, using a planner/executor split:

| Stage | Model | Work |
|---|---|---|
| Architecture review and validation | Opus (4 agents in parallel) | Reviewed the design docs against the brief, cross-checked the 3 docs for contradictions (found 16 issues, e.g. two names for the price table, 15 vs 30 min token lifetime), and cut the scope to fit one day |
| Contracts | Opus (main session) | Wrote the DB models, auth, error format and [`API_CONTRACT.md`](docs/API_CONTRACT.md) **first**, so parallel builders couldn't drift apart |
| Build | Sonnet (3 agents in parallel) | Marketplace API, comparator pipeline and Next.js frontend, each in its own files, each with its own test database |
| QA | Opus (2 agents in parallel) | Edge-case tests for every endpoint, and Playwright tests for every page |

**Debugging AI-generated code (real examples from this build):**
1. **Missed refreshes after sleep.** The generated scheduler had `misfire_grace_time=60`. After the laptop slept, a run that was 5 minutes late was silently skipped, so prices went 3+ hours stale. Found via `/readyz` `data_freshness`. Fixed with `misfire_grace_time=None` + `coalesce=True`, so a late run still happens once.
2. **Commission rounding.** The design doc rounded GST per line, which gave ₹10.63 instead of ₹10.62. Now it rounds **once per vendor order**, with a test that asserts payout + commission + GST = subtotal.
3. **Matcher arithmetic.** A review caught a design-doc example score of 0.838 that is really 0.788. The outcome was the same, but the number was fixed.
4. **JWT hardening.** The edge-case agent found that tokens without `sub`/`exp`, or with a non-numeric or overflowing `sub`, raised 500s. Now they're rejected with 401.
5. **Double-click checkout created two orders.** The generated checkout locked inventory rows but not the cart, so two simultaneous requests both read the same cart. A concurrency test caught it. Fixed by locking the cart row first (`SELECT … FOR UPDATE`), so the second request sees an empty cart. Two simultaneous cancels restoring stock twice was fixed the same way.
6. **Spec conflicts.** The cross-check found `/compare/search` vs `/comparator/search` and two refresh cadences (15 vs 360 min). One contract was chosen before any code was written.

Every important part (checkout transaction, matcher, pipeline, auth) was reviewed and is explained in this README and in [`architecture/`](architecture/).

---

## 10. Production design (explained, not built in this version)

- Celery + Redis workers with per-platform queues and a distributed rate limiter.
- Razorpay Route split payouts and webhooks, with idempotency keys.
- Stock reservation with an expiry sweeper.
- Refresh-token rotation in an httpOnly cookie.
- Ledger with T+7 settlement batches and TCS/TDS.
- Claude tie-breaker for ambiguous matches, and natural-language search.
- Dark-store clustering per pincode.
- Expo mobile app on the same API.
- Sentry and metrics.
