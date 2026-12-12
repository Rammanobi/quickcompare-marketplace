# 2. Multi-Vendor Marketplace, Shared Database and REST API

This section covers Task 2 (multi-vendor marketplace, 30 marks) and Task 3 (database and backend, 15 marks). It also defines the shared PostgreSQL schema and the `/api/v1` contract that the price comparator (Task 1, covered in its own section) plugs into. One FastAPI service and one PostgreSQL 16 database (Supabase) serve the Next.js 14 web app now and the Expo app later.

Design goals, in priority order:

1. **Correctness of money and stock.** No overselling, no double charging, no lost commission. We get this with transactional stock reservation, idempotent checkout, and webhook de-duplication.
2. **A clear role boundary.** Every endpoint declares its role through a FastAPI dependency, and vendor data is always scoped to the vendor in the token.
3. **Demo-ready within 3 to 4 days.** Razorpay test mode is primary and a mock gateway is the fallback. Seed data includes 3 vendors (2 approved, 1 pending), 12 products and comparator data.
4. **Room to grow.** Sub-orders, commission snapshots and an append-only ledger can later support real settlement without schema rewrites.

---

## 2.1 Roles and Permission Matrix

There are three authenticated roles: `customer`, `vendor` and `admin`. A guest (no token) can browse. Each user has exactly one role. A vendor account cannot check out as a customer. This keeps RBAC and the JWT claims simple; a vendor who wants to shop uses a separate customer account.

Two extra rules sit on top of the role:

- **Vendor approval gate.** A `vendor` whose `vendors.status` is not `approved` can only reach its own profile and onboarding-status endpoints. The dependency `require_approved_vendor` enforces this.
- **Ownership scoping.** Vendor queries always include `WHERE vendor_id = :current_vendor_id`, and customer queries always include `WHERE user_id = :current_user_id`. A request for another party's resource returns `404`, not `403`, so IDs cannot be enumerated.

| Capability | Guest | Customer | Vendor | Admin |
|---|:-:|:-:|:-:|:-:|
| Browse product listing, product details, categories | Yes | Yes | Yes | Yes |
| Search with category, price and in-stock filters | Yes | Yes | Yes | Yes |
| See comparator prices (Blinkit/Zepto) on product page | Yes | Yes | Yes | Yes |
| Register / log in / refresh / log out | Register, login | Yes | Yes | Login only (seeded) |
| Manage own addresses | - | Yes | - | - |
| Add to cart, update quantities, remove items | - | Yes | - | - |
| Checkout and pay | - | Yes | - | - |
| View own order history and order details | - | Yes | - | - |
| Cancel own order (before vendor accepts) | - | Yes | - | Yes (any order) |
| Submit vendor registration (business, GSTIN, bank) | Yes (creates vendor user) | - | Resubmit if rejected | - |
| Add / edit / delete own products | - | - | Yes (approved only) | Yes (any product: deactivate, delete) |
| Set own price and inventory | - | - | Yes (approved only) | View only |
| View orders containing own products (vendor sub-orders) | - | - | Yes | Yes (all) |
| Update sub-order status (accept, pack, ship, deliver, reject) | - | - | Yes (own) | Yes (override) |
| View own commission, ledger and payouts | - | - | Yes | Yes (all vendors) |
| View all vendors, approve / reject / suspend / reinstate | - | - | - | Yes |
| Manage categories and category commission % | - | - | - | Yes |
| Set vendor commission override | - | - | - | Yes |
| View all orders, trigger refunds | - | - | - | Yes |
| Run / inspect settlement batches, mark payouts paid | - | - | - | Yes |
| Trigger scrape runs, review product matches | - | - | - | Yes |
| View audit logs | - | - | - | Yes |

## 2.2 Use Cases per Role

The flowchart below groups the use cases by actor. Arrows from one use case to another show dependencies. For example, a vendor can only manage products after an admin approves the vendor, and checkout always comes from a validated cart.

```mermaid
flowchart LR
    GU(["Guest"])
    CU(["Customer"])
    VE(["Vendor"])
    AD(["Admin"])

    subgraph CUS["Customer use cases"]
        C1["Browse and search products"]
        C2["Filter by category, price, stock"]
        C3["View product details<br/>plus Blinkit and Zepto prices"]
        C4["Manage cart"]
        C5["Checkout and pay"]
        C6["View order history"]
        C7["Cancel order before acceptance"]
        C8["Manage addresses"]
    end

    subgraph VEN["Vendor use cases"]
        V1["Register as vendor"]
        V2["Track approval status"]
        V3["Add, edit, delete products"]
        V4["Set price and inventory"]
        V5["View customer sub-orders"]
        V6["Update sub-order status"]
        V7["View commission and payouts"]
    end

    subgraph ADM["Admin use cases"]
        A1["View all vendors"]
        A2["Approve or reject vendor"]
        A3["Suspend or reinstate vendor"]
        A4["Manage products and categories"]
        A5["Set commission rates"]
        A6["View all orders and refund"]
        A7["Run settlement batch"]
        A8["Review comparator matches"]
    end

    GU --> C1
    GU --> C3
    GU --> V1
    CU --> C1
    CU --> C2
    CU --> C3
    CU --> C4
    CU --> C5
    CU --> C6
    CU --> C7
    CU --> C8
    C4 --> C5

    VE --> V2
    VE --> V3
    VE --> V4
    VE --> V5
    VE --> V6
    VE --> V7
    V1 --> A2
    A2 -->|"approved"| V3

    AD --> A1
    AD --> A2
    AD --> A3
    AD --> A4
    AD --> A5
    AD --> A6
    AD --> A7
    AD --> A8
    C5 -->|"creates sub-orders"| V5
    V6 -->|"delivered sub-orders"| A7
```

---

## 2.3 Entity-Relationship Model

### 2.3.1 Mapping the brief's entities to tables

| Entity in brief | Table(s) in this design | Notes |
|---|---|---|
| Users | `users`, `refresh_tokens`, `addresses` | One role per user |
| Vendors | `vendors` | 1:1 with a `vendor` user, carries approval status |
| Products | `products` | Marketplace listing owned by a vendor |
| Categories | `categories` | Self-referencing tree, carries default commission % |
| Inventory | `inventory` | 1:1 with product, `stock` and `reserved` |
| Orders | `orders` (parent), `vendor_orders` (sub-orders) | Splitting by vendor (bonus) |
| Order_Items | `order_items` | Price and name snapshot at purchase |
| Payments | `payments`, `refunds`, `webhook_events` | Gateway-agnostic (Razorpay or mock) |
| Commissions | `commissions` | One row per order item, rate snapshot |
| Product_Prices | `product_prices` | Comparator time series (external platforms) |
| Platforms | `platforms` | Blinkit, Zepto, and others |
| (added) | `carts`, `cart_items`, `settlements`, `vendor_ledger_entries`, `audit_logs`, `platform_products`, `canonical_products`, `product_matches`, `scrape_runs` | Needed for cart, payouts, traceability and the comparator |

### 2.3.2 Full ER diagram

All primary keys are UUID v4 (`gen_random_uuid()`), except for high-volume append-only tables (`product_prices`, `audit_logs`), which use `bigint` identity keys. All money columns are `numeric(12,2)` in INR. The diagram shows only `numeric` because of Mermaid syntax limits. In Python, money is handled as `Decimal` and converted to paise only at the gateway boundary. Every table also has `created_at` and `updated_at` (`timestamptz`, default `now()`); some are left out of the diagram to save space.

```mermaid
erDiagram
    USERS {
        uuid id PK
        citext email UK
        text password_hash
        text full_name
        text phone
        text role "customer or vendor or admin"
        bool is_active
        timestamptz last_login_at
        timestamptz created_at
    }
    REFRESH_TOKENS {
        uuid id PK
        uuid user_id FK
        text token_hash UK
        uuid family_id "rotation family"
        timestamptz expires_at
        timestamptz used_at
        timestamptz revoked_at
        text user_agent
        inet ip
    }
    ADDRESSES {
        uuid id PK
        uuid user_id FK
        text label
        text line1
        text line2
        text city
        text state
        varchar pincode
        text phone
        bool is_default
    }
    VENDORS {
        uuid id PK
        uuid user_id FK "unique"
        text business_name
        text slug UK
        varchar gstin
        varchar pan
        jsonb pickup_address
        jsonb bank_details_masked
        text payout_account_ref "Razorpay linked account id"
        text status "pending approved rejected suspended"
        text status_reason
        numeric commission_pct_override "nullable"
        uuid reviewed_by FK
        timestamptz reviewed_at
        timestamptz created_at
    }
    CATEGORIES {
        uuid id PK
        uuid parent_id FK
        text name
        text slug UK
        numeric commission_pct
        bool is_active
        int sort_order
    }
    PRODUCTS {
        uuid id PK
        uuid vendor_id FK
        uuid category_id FK
        uuid canonical_product_id FK "nullable link to comparator"
        text sku
        text name
        text slug UK
        text brand
        text description
        text unit_label "for example 500 ml"
        numeric price
        numeric mrp
        numeric tax_pct
        jsonb images "Supabase Storage paths"
        text status "draft active inactive"
        timestamptz deleted_at
        timestamptz created_at
    }
    INVENTORY {
        uuid id PK
        uuid product_id FK "unique"
        int stock
        int reserved
        int low_stock_threshold
        timestamptz updated_at
    }
    CARTS {
        uuid id PK
        uuid user_id FK "unique"
        timestamptz updated_at
    }
    CART_ITEMS {
        uuid id PK
        uuid cart_id FK
        uuid product_id FK
        int quantity
        numeric price_at_add
        timestamptz added_at
    }
    ORDERS {
        uuid id PK
        text order_number UK
        uuid user_id FK
        uuid address_id FK
        jsonb shipping_address "snapshot"
        text status
        numeric items_total
        numeric delivery_fee
        numeric tax_total
        numeric grand_total
        text idempotency_key
        timestamptz reservation_expires_at
        timestamptz placed_at
        timestamptz paid_at
    }
    VENDOR_ORDERS {
        uuid id PK
        uuid order_id FK
        uuid vendor_id FK
        text sub_order_number UK
        text status
        numeric items_total
        numeric delivery_fee
        numeric grand_total
        uuid settlement_id FK "nullable until settled"
        text cancel_reason
        timestamptz accepted_at
        timestamptz shipped_at
        timestamptz delivered_at
        timestamptz cancelled_at
    }
    ORDER_ITEMS {
        uuid id PK
        uuid order_id FK
        uuid vendor_order_id FK
        uuid product_id FK
        text product_name "snapshot"
        text sku "snapshot"
        numeric unit_price "snapshot"
        numeric mrp
        numeric tax_pct
        int quantity
        numeric line_total
    }
    PAYMENTS {
        uuid id PK
        uuid order_id FK
        text provider "razorpay or mock"
        text provider_order_id UK
        text provider_payment_id UK
        text status "created authorized captured failed refunded"
        numeric amount
        numeric gateway_fee
        numeric gateway_fee_tax
        text method
        text failure_reason
        timestamptz captured_at
    }
    REFUNDS {
        uuid id PK
        uuid payment_id FK
        uuid vendor_order_id FK
        text provider_refund_id UK
        numeric amount
        text status
        text reason
        uuid initiated_by FK
        timestamptz created_at
    }
    WEBHOOK_EVENTS {
        uuid id PK
        text provider
        text event_id UK
        text event_type
        jsonb payload
        timestamptz received_at
        timestamptz processed_at
    }
    COMMISSIONS {
        uuid id PK
        uuid order_item_id FK "unique"
        uuid vendor_order_id FK
        uuid vendor_id FK
        numeric base_amount
        numeric rate_pct "snapshot"
        text rate_source "vendor_override or category or default"
        numeric commission_amount
        numeric gst_amount
        text status "accrued reversed settled"
    }
    SETTLEMENTS {
        uuid id PK
        uuid vendor_id FK
        date period_start
        date period_end
        numeric gross_sales
        numeric commission_total
        numeric gst_total
        numeric gateway_fees
        numeric refunds_total
        numeric net_payout
        text status "pending processing paid failed on_hold"
        text provider_transfer_id UK
        int attempts
        timestamptz paid_at
    }
    VENDOR_LEDGER_ENTRIES {
        uuid id PK
        uuid vendor_id FK
        uuid vendor_order_id FK
        uuid settlement_id FK
        text entry_type
        numeric amount "signed"
        text memo
        timestamptz created_at
    }
    AUDIT_LOGS {
        bigint id PK
        uuid actor_user_id FK
        text actor_role
        text action
        text entity_type
        uuid entity_id
        jsonb before_state
        jsonb after_state
        inet ip
        text request_id
        timestamptz created_at
    }
    PLATFORMS {
        uuid id PK
        text code UK "blinkit zepto instamart"
        text name
        text base_url
        bool is_active
    }
    CANONICAL_PRODUCTS {
        uuid id PK
        uuid category_id FK
        text name
        text brand
        numeric pack_size
        text pack_unit
        text gtin UK "nullable barcode"
        text normalized_key
    }
    PLATFORM_PRODUCTS {
        uuid id PK
        uuid platform_id FK
        text external_id
        text title
        text url
        text image_url
        text pack_text
        timestamptz first_seen_at
        timestamptz last_seen_at
    }
    PRODUCT_MATCHES {
        uuid id PK
        uuid canonical_product_id FK
        uuid platform_product_id FK "unique"
        numeric confidence
        text method "exact fuzzy manual"
        text status "auto pending confirmed rejected"
        uuid reviewed_by FK
    }
    SCRAPE_RUNS {
        uuid id PK
        uuid platform_id FK
        varchar pincode
        text status "running success partial failed"
        int items_found
        int items_failed
        jsonb error_summary
        timestamptz started_at
        timestamptz finished_at
    }
    PRODUCT_PRICES {
        bigint id PK
        uuid platform_product_id FK
        uuid scrape_run_id FK
        varchar pincode
        numeric price
        numeric mrp
        numeric discount_pct
        bool in_stock
        int eta_minutes
        timestamptz scraped_at
    }

    USERS ||--o{ REFRESH_TOKENS : "has"
    USERS ||--o{ ADDRESSES : "saves"
    USERS ||--o| VENDORS : "operates"
    USERS ||--o| CARTS : "owns"
    USERS ||--o{ ORDERS : "places"
    USERS ||--o{ AUDIT_LOGS : "performs"
    VENDORS ||--o{ PRODUCTS : "lists"
    VENDORS ||--o{ VENDOR_ORDERS : "fulfils"
    VENDORS ||--o{ SETTLEMENTS : "receives"
    VENDORS ||--o{ VENDOR_LEDGER_ENTRIES : "accrues"
    CATEGORIES ||--o{ CATEGORIES : "parent of"
    CATEGORIES ||--o{ PRODUCTS : "classifies"
    CATEGORIES ||--o{ CANONICAL_PRODUCTS : "classifies"
    PRODUCTS ||--|| INVENTORY : "stocked as"
    PRODUCTS ||--o{ CART_ITEMS : "added as"
    PRODUCTS ||--o{ ORDER_ITEMS : "sold as"
    CARTS ||--o{ CART_ITEMS : "contains"
    ADDRESSES ||--o{ ORDERS : "ships to"
    ORDERS ||--|{ VENDOR_ORDERS : "split into"
    ORDERS ||--|{ ORDER_ITEMS : "contains"
    VENDOR_ORDERS ||--|{ ORDER_ITEMS : "groups"
    ORDERS ||--o{ PAYMENTS : "paid by"
    PAYMENTS ||--o{ REFUNDS : "refunded via"
    VENDOR_ORDERS ||--o{ REFUNDS : "scopes"
    ORDER_ITEMS ||--o| COMMISSIONS : "earns"
    VENDOR_ORDERS ||--o{ COMMISSIONS : "aggregates"
    SETTLEMENTS ||--o{ VENDOR_ORDERS : "settles"
    SETTLEMENTS ||--o{ VENDOR_LEDGER_ENTRIES : "pays out"
    VENDOR_ORDERS ||--o{ VENDOR_LEDGER_ENTRIES : "posts"
    CANONICAL_PRODUCTS ||--o{ PRODUCTS : "links marketplace listing"
    CANONICAL_PRODUCTS ||--o{ PRODUCT_MATCHES : "matched by"
    PLATFORM_PRODUCTS ||--o| PRODUCT_MATCHES : "mapped by"
    PLATFORMS ||--o{ PLATFORM_PRODUCTS : "lists"
    PLATFORMS ||--o{ SCRAPE_RUNS : "scraped in"
    PLATFORM_PRODUCTS ||--o{ PRODUCT_PRICES : "priced at"
    SCRAPE_RUNS ||--o{ PRODUCT_PRICES : "captures"
```

How to read the diagram: the left half is identity and the marketplace (users, vendors, catalog, cart, orders, money), and the right half is the comparator. They connect at one point, the nullable `products.canonical_product_id`. The comparator columns follow the scraping pipeline section; if the two disagree, that section is authoritative for comparator column details, and this section is authoritative for everything else.

### 2.3.3 Entities, constraints and indexes

Status columns are `text` with `CHECK (status IN (...))` instead of native PG enums. This makes Alembic migrations easier when we add a state. Soft delete (`deleted_at`) is used only on `products`, because order items must keep pointing at historical products.

| Entity | Purpose | Key constraints | Indexes |
|---|---|---|---|
| `users` | Login identity and role | `UNIQUE(email)` (citext, so case-insensitive); `CHECK(role IN ('customer','vendor','admin'))` | PK; unique on email |
| `refresh_tokens` | Opaque refresh tokens, stored as SHA-256 hash, rotated on every use | `UNIQUE(token_hash)`; FK `user_id ON DELETE CASCADE` | `(user_id)`, `(family_id)`; partial `(expires_at) WHERE revoked_at IS NULL` for cleanup |
| `addresses` | Customer delivery addresses | `CHECK(pincode ~ '^[1-9][0-9]{5}$')`; partial `UNIQUE(user_id) WHERE is_default` | `(user_id)` |
| `vendors` | Vendor business profile and approval state | `UNIQUE(user_id)`, `UNIQUE(slug)`, `UNIQUE(gstin)` where not null; `CHECK(status IN ('pending','approved','rejected','suspended'))`; `CHECK(commission_pct_override BETWEEN 0 AND 100)` | `(status, created_at DESC)` for the admin queue |
| `categories` | Category tree, default commission | `UNIQUE(slug)`; `UNIQUE(parent_id, name)`; `CHECK(commission_pct BETWEEN 0 AND 100)`; `CHECK(id <> parent_id)` | `(parent_id)` |
| `products` | Vendor's marketplace listing | `UNIQUE(vendor_id, sku)`; `UNIQUE(slug)`; `CHECK(price > 0)`; `CHECK(mrp >= price)`; `CHECK(tax_pct IN (0,5,12,18,28))` | GIN `gin_trgm_ops` on `name` (and `brand`); partial `(category_id, price) WHERE status='active' AND deleted_at IS NULL`; `(vendor_id, created_at DESC)`; `(canonical_product_id)` |
| `inventory` | Stock per product | `UNIQUE(product_id)`; `CHECK(stock >= 0)`; `CHECK(reserved >= 0 AND reserved <= stock)` | Partial `(product_id) WHERE stock - reserved <= low_stock_threshold` for low-stock alerts |
| `carts` / `cart_items` | Server-side cart (works across web and mobile) | `UNIQUE(carts.user_id)`; `UNIQUE(cart_id, product_id)`; `CHECK(quantity BETWEEN 1 AND 99)` | `(cart_id)` |
| `orders` | Customer-facing parent order | `UNIQUE(order_number)`; `UNIQUE(user_id, idempotency_key)`; `CHECK(grand_total >= 0)` | `(user_id, placed_at DESC)`; `(status, placed_at DESC)`; partial `(reservation_expires_at) WHERE status='placed'` for the expiry sweeper |
| `vendor_orders` | Per-vendor sub-order, unit of fulfilment and settlement | `UNIQUE(order_id, vendor_id)`; `UNIQUE(sub_order_number)` | `(vendor_id, status, created_at DESC)`; partial `(vendor_id, delivered_at) WHERE status='delivered' AND settlement_id IS NULL` for the settlement batch |
| `order_items` | Immutable line snapshot | `CHECK(quantity > 0)`; `CHECK(line_total = unit_price * quantity)` | `(order_id)`, `(vendor_order_id)`, `(product_id)` |
| `payments` | One row per gateway order attempt | `UNIQUE(provider, provider_order_id)`; `UNIQUE(provider, provider_payment_id)`; `CHECK(amount > 0)` | `(order_id)`; `(status, created_at)` |
| `refunds` | Full or partial refunds, scoped to a sub-order | `UNIQUE(provider_refund_id)`; `CHECK(amount > 0)` | `(payment_id)`, `(vendor_order_id)` |
| `webhook_events` | De-duplicates gateway webhooks | `UNIQUE(provider, event_id)` | `(received_at)` |
| `commissions` | Commission accrued per line, with the rate frozen at purchase | `UNIQUE(order_item_id)`; `CHECK(rate_pct BETWEEN 0 AND 100)` | `(vendor_id, status)`; `(vendor_order_id)` |
| `settlements` | One payout batch per vendor per cycle | `UNIQUE(vendor_id, period_start, period_end)`; `CHECK(net_payout >= 0)` | `(status, created_at)`; `(vendor_id, created_at DESC)` |
| `vendor_ledger_entries` | Append-only vendor money ledger | `CHECK(entry_type IN ('sale_credit','commission_debit','commission_gst_debit','gateway_fee_debit','refund_debit','commission_reversal_credit','payout_debit','adjustment'))`; no UPDATE/DELETE (revoked at DB role level) | `(vendor_id, created_at)`; `(settlement_id)` |
| `audit_logs` | Who changed what (approvals, status changes, price changes, refunds) | Append-only | `(entity_type, entity_id, created_at DESC)`; `(actor_user_id, created_at DESC)` |
| `platforms` | Comparator platforms | `UNIQUE(code)` | PK |
| `canonical_products` | Platform-neutral product identity (brand + name + pack) | `UNIQUE(gtin)` where not null; `UNIQUE(normalized_key)` | GIN trigram on `name` |
| `platform_products` | A listing on Blinkit or Zepto | `UNIQUE(platform_id, external_id)` | GIN trigram on `title` |
| `product_matches` | Platform listing to canonical product mapping | `UNIQUE(platform_product_id)`; `CHECK(confidence BETWEEN 0 AND 1)` | `(canonical_product_id, status)` |
| `scrape_runs` | One scrape execution | `CHECK(status IN (...))` | `(platform_id, started_at DESC)` |
| `product_prices` | Time series of observed prices | `CHECK(price >= 0)`; `CHECK(discount_pct BETWEEN 0 AND 100)`; `CHECK(eta_minutes >= 0)` | `(platform_product_id, scraped_at DESC)`; `(pincode, scraped_at DESC)`; BRIN on `scraped_at` once the table grows; monthly partitioning is optional later |

Illustrative DDL for the most important constraints:

```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS citext;

ALTER TABLE products ADD CONSTRAINT uq_products_vendor_sku UNIQUE (vendor_id, sku);
ALTER TABLE products ADD CONSTRAINT ck_products_price CHECK (price > 0 AND mrp >= price);
ALTER TABLE inventory ADD CONSTRAINT ck_inventory_stock
  CHECK (stock >= 0 AND reserved >= 0 AND reserved <= stock);

CREATE INDEX ix_products_name_trgm ON products USING gin (name gin_trgm_ops);
CREATE INDEX ix_products_active_cat ON products (category_id, price)
  WHERE status = 'active' AND deleted_at IS NULL;
CREATE INDEX ix_prices_pp_time ON product_prices (platform_product_id, scraped_at DESC);
CREATE INDEX ix_vo_settle_due ON vendor_orders (vendor_id, delivered_at)
  WHERE status = 'delivered' AND settlement_id IS NULL;
```

---

## 2.4 Two Kinds of "Price"

The platform has two price concepts. They must not be mixed up, because only one of them can ever be charged to a customer.

| | Marketplace vendor price | Comparator platform price |
|---|---|---|
| Where stored | `products.price`, `products.mrp` (current value only); stock in `inventory` | `product_prices` (append-only time series per `platform_product`, per `pincode`) |
| Who sets it | The vendor, through the vendor dashboard | Nobody on our side; the scraper observes it on Blinkit, Zepto and others |
| Used for | Cart, checkout, order totals, commission | Display, comparison, price history charts, "cheapest platform" badges |
| Authority | Charged to the customer, so it is re-read from the DB at checkout and snapshotted into `order_items.unit_price` | Informational only, never charged; it shows freshness (`scraped_at`) and can be stale |
| Changes | Updating overwrites the row and writes an `audit_logs` entry (old and new price) | Every scrape inserts a new row; old rows are never updated |

**How they connect.** `canonical_products` is the platform-neutral identity of a product, for example "Amul Taaza Toned Milk, 500 ml". The comparator links each Blinkit or Zepto listing to a canonical product through `product_matches`, using exact GTIN, fuzzy trigram plus pack-size matching, or manual admin review. A marketplace product can optionally point at the same canonical product through `products.canonical_product_id`. The vendor sets this link when creating a product (typeahead over `canonical_products.name` with pg_trgm), or an admin sets it later.

With the link in place, the product detail page can show "Sold here by FreshMart at ₹33. Also on Blinkit ₹34 and Zepto ₹32 (pincode 560001, 12 min ago)". This connects Task 1 and Task 2 in a visible way. The latest price per platform comes from a lateral join; if read volume grows, it can be wrapped in a materialized view `latest_platform_prices` that is refreshed after each scrape run:

```sql
SELECT pl.code, pr.price, pr.mrp, pr.discount_pct, pr.in_stock, pr.eta_minutes, pr.scraped_at
FROM product_matches m
JOIN platform_products pp ON pp.id = m.platform_product_id
JOIN platforms pl ON pl.id = pp.platform_id AND pl.is_active
JOIN LATERAL (
  SELECT * FROM product_prices x
  WHERE x.platform_product_id = pp.id AND x.pincode = :pincode
  ORDER BY x.scraped_at DESC LIMIT 1
) pr ON true
WHERE m.canonical_product_id = :canonical_id
  AND m.status IN ('auto', 'confirmed');
```

---

## 2.5 REST API Design

### 2.5.1 Conventions

- **Base path and versioning.** Everything lives under `/api/v1`. A breaking change would move to `/api/v2`, with v1 kept for one release. OpenAPI docs are at `/api/v1/docs`.
- **Format.** JSON in both directions, `snake_case` fields, ISO 8601 UTC timestamps, money as decimal strings (`"259.00"`) to avoid float rounding, and IDs as UUID strings.
- **Auth header.** `Authorization: Bearer <access_jwt>`. The refresh token is only in an httpOnly cookie scoped to `Path=/api/v1/auth`. Next.js rewrites `/api/*` to FastAPI, so the cookie is first-party. The Expo app sends `X-Client: mobile`; for that client, the refresh token is returned in the body and stored in SecureStore.
- **Pagination.** `?page=1&page_size=20`, with `page_size` capped at 100. Offset pagination is enough for marketplace lists. Comparator price history uses time-window parameters (`from`, `to`) instead of pages.
- **Filtering.** Explicit whitelisted query params: `q`, `category` (slug, includes descendants), `vendor`, `min_price`, `max_price`, `in_stock=true`, `status`, `from`, `to`. Unknown params are ignored, and invalid values return `422`.
- **Sorting.** `?sort=price` for ascending and `?sort=-price` for descending. Each endpoint has a whitelist (`price`, `created_at`, `name`, `relevance`); `relevance` is the default when `q` is present.
- **List response shape:**

```json
{
  "data": [{ "id": "6f1c...", "name": "Aashirvaad Atta 5kg", "price": "260.00" }],
  "meta": { "page": 1, "page_size": 20, "total": 134, "total_pages": 7, "sort": "-created_at" }
}
```

- **Error envelope.** Every non-2xx response, including validation errors (FastAPI's default 422 body is reshaped), looks like this:

```json
{
  "error": {
    "code": "OUT_OF_STOCK",
    "message": "Some items are not available in the requested quantity.",
    "details": [
      { "field": "items[1].quantity", "product_id": "9b2e...", "requested": 5, "available": 2 }
    ],
    "request_id": "req_01J9ZK3M8Q"
  }
}
```

### 2.5.2 HTTP status usage

| Status | When |
|---|---|
| 200 OK | Successful read or update that returns a body |
| 201 Created | Resource created (register, product, checkout); includes a `Location` header |
| 204 No Content | Delete, logout |
| 400 Bad Request | Well-formed but semantically invalid request (for example, checkout with an empty cart) |
| 401 Unauthorized | Missing, invalid or expired access token (`TOKEN_EXPIRED` tells the client to refresh) |
| 403 Forbidden | Authenticated, but the role is not allowed, or the vendor is not approved (`VENDOR_NOT_APPROVED`) |
| 404 Not Found | Resource does not exist or is not owned by the caller |
| 409 Conflict | Duplicate SKU or email, out of stock, invalid state transition (`INVALID_TRANSITION`), idempotent request still in progress |
| 422 Unprocessable Entity | Pydantic validation failure, or an idempotency key reused with a different body |
| 429 Too Many Requests | Rate limit (login: 5 per minute per IP; checkout: 10 per minute per user), backed by Redis |
| 500 Internal Server Error | Unhandled error; logged with `request_id`, no internals in the message |
| 502 / 503 | Payment gateway or dependency failure / maintenance |

### 2.5.3 Idempotency

- **Checkout and payment initiation** (`POST /checkout`, `POST /orders/{id}/pay`) require an `Idempotency-Key` header (UUID v4). The client generates one per checkout attempt and reuses it on retries.
- The server runs `SET NX idem:{user_id}:{key}` in Redis with a 24 h TTL, storing `{request_hash, state, response}`:
  - New key: process the request, then store the response.
  - Same key and hash, state `done`: replay the stored response with the same status code.
  - Same key, state `processing`: return `409 IDEMPOTENCY_IN_PROGRESS`.
  - Same key, different body hash: return `422 IDEMPOTENCY_KEY_REUSED`.
- The database is a backstop: `UNIQUE(user_id, idempotency_key)` on `orders` means that even if Redis is flushed, a duplicate insert fails, and the service returns the existing order.
- Webhooks are idempotent through `UNIQUE(provider, event_id)` on `webhook_events`. Payment capture handling is a no-op if the payment is already `captured`.
- Refund calls pass our `refunds.id` as the gateway receipt or idempotency reference.

### 2.5.4 Resource table

The Role column uses these values: `public` (no auth), `any` (any authenticated user), `customer`, `vendor` (approved unless noted), `admin`, and `signature` (no JWT, but HMAC-verified).

**Auth and account**

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/api/v1/auth/register` | public | Customer sign-up |
| POST | `/api/v1/auth/register-vendor` | public | Creates a `vendor` user plus a `vendors` row in `pending` |
| POST | `/api/v1/auth/login` | public | Returns access JWT and sets the refresh cookie |
| POST | `/api/v1/auth/refresh` | cookie | Rotates the refresh token and returns a new access JWT |
| POST | `/api/v1/auth/logout` | any | Revokes the refresh token family and clears the cookie |
| GET | `/api/v1/auth/me` | any | Current user, role, vendor status |
| GET / POST | `/api/v1/me/addresses` | customer | List or create addresses |
| PATCH / DELETE | `/api/v1/me/addresses/{id}` | customer | Update or delete an address |

**Catalog (storefront)**

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/api/v1/categories` | public | Category tree |
| GET | `/api/v1/products` | public | Listing with `q`, `category`, `vendor`, `min_price`, `max_price`, `in_stock`, `sort`, pagination |
| GET | `/api/v1/products/{slug}` | public | Details, vendor, availability, `comparator` block when linked |
| GET | `/api/v1/vendors/{slug}` | public | Public vendor storefront and its products |

**Cart**

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/api/v1/cart` | customer | Cart with lines grouped by vendor and live price or stock warnings |
| POST | `/api/v1/cart/items` | customer | Add a product (merges quantity if already present) |
| PATCH | `/api/v1/cart/items/{item_id}` | customer | Change quantity |
| DELETE | `/api/v1/cart/items/{item_id}` | customer | Remove a line |
| DELETE | `/api/v1/cart` | customer | Clear the cart |

**Checkout and orders**

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/api/v1/checkout/preview` | customer | Validates the cart and returns totals split by vendor (no reservation) |
| POST | `/api/v1/checkout` | customer | Requires `Idempotency-Key`. Reserves stock, creates order, sub-orders and payment, returns gateway payload |
| GET | `/api/v1/orders` | customer | Own order history (`status`, `from`, `to`, pagination) |
| GET | `/api/v1/orders/{id}` | customer | Order with sub-orders, items, payment, timeline |
| POST | `/api/v1/orders/{id}/cancel` | customer | Cancels sub-orders still in `placed` or `paid` and triggers a refund |
| POST | `/api/v1/orders/{id}/pay` | customer | Requires `Idempotency-Key`. Retries payment for a `placed` order whose reservation is still valid |

**Payments and webhooks**

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/api/v1/payments/razorpay/verify` | customer | Verifies the checkout signature and marks the order captured (idempotent) |
| POST | `/api/v1/payments/mock/{payment_id}/simulate` | customer (dev only) | Mock gateway: `{"outcome": "success" or "failure"}`, runs the same capture handler |
| POST | `/api/v1/webhooks/razorpay` | signature | `payment.captured`, `payment.failed`, `refund.processed`, `transfer.processed` |

**Vendor**

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/api/v1/vendor/me` | vendor (any status) | Profile and approval status or reason |
| PATCH | `/api/v1/vendor/me` | vendor (any status) | Edit profile; a `rejected` vendor resubmits and moves back to `pending` |
| GET | `/api/v1/vendor/dashboard` | vendor | KPIs: orders by status, revenue, low-stock count, next payout |
| GET / POST | `/api/v1/vendor/products` | vendor | List own products or create one (with initial stock) |
| GET / PATCH / DELETE | `/api/v1/vendor/products/{id}` | vendor | Read, edit (including price) or soft-delete own product |
| PUT | `/api/v1/vendor/products/{id}/inventory` | vendor | Set `stock` (absolute) or `{"adjust": -3}`; cannot go below `reserved` |
| POST | `/api/v1/vendor/products/{id}/images` | vendor | Returns a Supabase Storage signed upload URL |
| GET | `/api/v1/vendor/orders` | vendor | Own sub-orders (`status`, date filters) with customer name and shipping address |
| GET | `/api/v1/vendor/orders/{id}` | vendor | Sub-order details |
| PATCH | `/api/v1/vendor/orders/{id}/status` | vendor | `{"status": "accepted" or "packed" or "shipped" or "delivered" or "cancelled", "reason": ...}`, validated by the state machine |
| GET | `/api/v1/vendor/ledger` | vendor | Ledger entries and running balance |
| GET | `/api/v1/vendor/settlements` | vendor | Payout history |

**Admin**

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/api/v1/admin/vendors` | admin | All vendors, filter by `status` |
| GET | `/api/v1/admin/vendors/{id}` | admin | Vendor details, documents, stats |
| POST | `/api/v1/admin/vendors/{id}/approve` | admin | `pending` to `approved` |
| POST | `/api/v1/admin/vendors/{id}/reject` | admin | `pending` to `rejected` (reason required) |
| POST | `/api/v1/admin/vendors/{id}/suspend` | admin | `approved` to `suspended`; hides products |
| POST | `/api/v1/admin/vendors/{id}/reinstate` | admin | `suspended` to `approved` |
| PATCH | `/api/v1/admin/vendors/{id}/commission` | admin | Set or clear `commission_pct_override` |
| GET | `/api/v1/admin/products` | admin | All products, any vendor or status |
| PATCH / DELETE | `/api/v1/admin/products/{id}` | admin | Deactivate, edit category, soft-delete |
| GET / POST | `/api/v1/admin/categories` | admin | List or create categories (with `commission_pct`) |
| PATCH / DELETE | `/api/v1/admin/categories/{id}` | admin | Edit or delete a category (409 if products are attached) |
| GET | `/api/v1/admin/orders` | admin | All orders, filter by `status`, `vendor`, date |
| GET | `/api/v1/admin/orders/{id}` | admin | Full order including payments and commissions |
| PATCH | `/api/v1/admin/vendor-orders/{id}/status` | admin | Override a sub-order status |
| POST | `/api/v1/admin/orders/{id}/refund` | admin | Full or per-sub-order refund |
| GET | `/api/v1/admin/commissions` | admin | Commission report by vendor and period |
| GET | `/api/v1/admin/settlements` | admin | Settlement batches |
| POST | `/api/v1/admin/settlements/run` | admin | Trigger the settlement batch now (also runs on schedule) |
| POST | `/api/v1/admin/settlements/{id}/mark-paid` | admin | Manual payout confirmation (mock mode) |
| GET | `/api/v1/admin/audit-logs` | admin | Filter by `entity_type`, `entity_id`, `actor` |

**Comparator (read APIs here; ingestion is in the scraping section)**

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/api/v1/comparator/platforms` | public | Active platforms |
| GET | `/api/v1/comparator/search` | public | `q`, `pincode`: canonical products with latest price per platform and cheapest flag |
| GET | `/api/v1/comparator/products/{canonical_id}` | public | Side-by-side latest prices, ETA, stock per platform |
| GET | `/api/v1/comparator/products/{canonical_id}/history` | public | Time series (`platform`, `from`, `to`, `pincode`) |
| POST | `/api/v1/comparator/basket` | public | Cheapest platform for a list of `{canonical_id, qty}` |
| POST / GET | `/api/v1/admin/scrape-runs` | admin | Trigger a scrape or list runs |
| GET / PATCH | `/api/v1/admin/product-matches` | admin | Review pending matches (confirm or reject) |

Operational: `GET /api/v1/healthz` (liveness) and `GET /api/v1/readyz` (DB and Redis checks).

---

## 2.6 Authentication, Token Refresh and RBAC

Passwords are hashed with **argon2id** (`argon2-cffi`). bcrypt is acceptable if argon2 is unavailable on the host. The access token is a JWT (HS256, 15 min) with the claims `sub`, `role`, `vid` (vendor id, when applicable), `jti`, `iat` and `exp`. The refresh token is an opaque 256-bit random string, valid for 7 days. Only its SHA-256 hash is stored, together with a `family_id`.

Each refresh rotates the token: the old token is marked `used_at` and a new one is issued in the same family. If a used or revoked token is presented again, the whole family is revoked. This reuse detection is a standard defence against stolen refresh tokens.

The vendor's approval `status` is deliberately not in the JWT. `require_approved_vendor` reads it from the DB, cached in Redis for 60 s and invalidated on status change, so a suspension takes effect within seconds instead of after 15 minutes.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant W as Next.js Web
    participant A as FastAPI Auth Router
    participant S as AuthService
    participant DB as PostgreSQL

    U->>W: Submit registration form
    W->>A: POST /api/v1/auth/register
    A->>A: Pydantic validation of email and password policy
    A->>S: register(payload)
    S->>DB: SELECT users by email
    alt email already registered
        S-->>A: raise ConflictError
        A-->>W: 409 EMAIL_TAKEN
    else new email
        S->>DB: INSERT users with argon2id hash and role customer
        A-->>W: 201 Created
    end

    U->>W: Submit login form
    W->>A: POST /api/v1/auth/login
    A->>S: authenticate(email, password)
    S->>DB: SELECT user and verify argon2id hash
    S->>DB: INSERT refresh_tokens with token hash, family_id, expiry 7 days
    S-->>A: access JWT 15 min and raw refresh token
    A-->>W: 200 access_token in body and Set-Cookie refresh httpOnly Secure SameSite Lax

    W->>A: GET /api/v1/vendor/products with Bearer token
    A->>A: get_current_user decodes and verifies JWT
    A->>A: require_roles vendor
    alt role not permitted
        A-->>W: 403 FORBIDDEN
    else vendor role
        A->>DB: require_approved_vendor checks vendors.status
        A-->>W: 200 products scoped to vendor_id
    end

    Note over W,A: Access token expires after 15 minutes
    W->>A: Any protected call
    A-->>W: 401 TOKEN_EXPIRED
    W->>A: POST /api/v1/auth/refresh with cookie
    A->>S: rotate(refresh_token)
    S->>DB: SELECT refresh_tokens by hash FOR UPDATE
    alt token used, revoked or expired
        S->>DB: UPDATE all tokens in family SET revoked_at
        A-->>W: 401 REFRESH_INVALID and clear cookie
        W->>U: Redirect to login
    else token valid
        S->>DB: Mark old token used and INSERT new token in same family
        A-->>W: 200 new access token and rotated cookie
        W->>A: Retry original request
    end
```

The RBAC dependencies are small and composable:

```python
def require_roles(*roles: Role):
    async def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise ForbiddenError("ROLE_NOT_ALLOWED")
        return user
    return checker

async def require_approved_vendor(
    user: CurrentUser = Depends(require_roles(Role.VENDOR)),
    vendors: VendorRepo = Depends(get_vendor_repo),
) -> VendorContext:
    vendor = await vendors.get_status_cached(user.vendor_id)
    if vendor.status != VendorStatus.APPROVED:
        raise ForbiddenError("VENDOR_NOT_APPROVED")
    return VendorContext(user=user, vendor_id=vendor.id)

router = APIRouter(prefix="/vendor", dependencies=[Depends(require_approved_vendor)])
```

On the web, Next.js `middleware.ts` gives a fast first check: it reads the role from a non-sensitive `role` cookie set at login and redirects `/vendor/*` and `/admin/*`. This is only for UX. The API is the real enforcement point.

---

## 2.7 Vendor Registration and Admin Approval

A vendor signs up through the public `register-vendor` endpoint. This creates both the `users` row (role `vendor`) and the `vendors` row (status `pending`) in one transaction. The vendor can log in immediately, but sees only an onboarding-status page until an admin acts.

Approval and rejection are written to `audit_logs` and trigger an email through Celery. When Razorpay Route is enabled, approval also creates a linked account for payouts. If that call fails, the vendor is still approved and `payout_account_ref` stays null; settlements for that vendor go `on_hold` until an admin fixes it.

```mermaid
sequenceDiagram
    autonumber
    actor V as Vendor
    participant W as Next.js Web
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Q as Celery Worker
    participant RZ as Razorpay Route
    actor AD as Admin

    V->>W: Fill business form (name, GSTIN, PAN, bank, pickup address)
    W->>API: POST /api/v1/auth/register-vendor
    API->>API: Validate GSTIN and PAN format, IFSC pattern
    API->>DB: BEGIN, INSERT users role vendor, INSERT vendors status pending, COMMIT
    API->>DB: INSERT audit_logs vendor.registered
    API->>Q: enqueue notify_admins_new_vendor
    API-->>W: 201 Created with vendor status pending
    Q-->>AD: Email new vendor awaiting review

    AD->>W: Open admin vendors queue
    W->>API: GET /api/v1/admin/vendors?status=pending
    API-->>W: 200 list of pending vendors

    alt admin approves
        W->>API: POST /api/v1/admin/vendors/{id}/approve
        API->>DB: UPDATE vendors SET status approved, reviewed_by, reviewed_at
        API->>DB: INSERT audit_logs vendor.approved
        API->>Q: enqueue create_payout_account and email_vendor_approved
        Q->>RZ: Create linked account (test mode)
        RZ-->>Q: account id
        Q->>DB: UPDATE vendors SET payout_account_ref
        Q-->>V: Email your store is live
    else admin rejects
        W->>API: POST /api/v1/admin/vendors/{id}/reject with reason
        API->>DB: UPDATE vendors SET status rejected, status_reason
        API->>DB: INSERT audit_logs vendor.rejected
        API->>Q: enqueue email_vendor_rejected
        Q-->>V: Email with rejection reason
        V->>W: Edit details and resubmit
        W->>API: PATCH /api/v1/vendor/me
        API->>DB: UPDATE vendors SET status pending
    end
```

Vendor status lifecycle:

```mermaid
stateDiagram-v2
    [*] --> pending : vendor submits registration
    pending --> approved : admin approves
    pending --> rejected : admin rejects with reason
    rejected --> pending : vendor edits and resubmits
    approved --> suspended : admin suspends
    suspended --> approved : admin reinstates
    rejected --> [*] : abandoned
```

What each status means for the rest of the system:

| Status | Can log in | Vendor APIs | Products visible in storefront | New orders | Settlements |
|---|---|---|---|---|---|
| pending | Yes | Profile and status only | No | No | No |
| approved | Yes | Full | Yes (active products) | Yes | Yes |
| rejected | Yes | Profile edit and resubmit | No | No | No |
| suspended | Yes | Read-only (orders, ledger) | No (filtered out of listing) | No; in-flight sub-orders still fulfilled or admin-cancelled | Held (`on_hold`) |

---

## 2.8 Checkout End-to-End

Checkout has three goals: never oversell, never charge twice, and never trust the client's prices.

1. **Validate.** Load cart lines joined with products and vendors. Reject lines whose product is not `active`, whose vendor is not `approved`, or whose price changed since it was added to the cart (return `409 PRICE_CHANGED` with the new prices so the UI can re-confirm).
2. **Reserve stock in one transaction.** Lock the relevant `inventory` rows with `SELECT ... FOR UPDATE`, ordered by `product_id` so that concurrent checkouts lock rows in the same order and cannot deadlock. If any line has `stock - reserved < qty`, roll back and return `409 OUT_OF_STOCK`. Otherwise increment `reserved`.
3. **Create the order and split it.** In the same transaction, insert `orders` (status `placed`, `reservation_expires_at = now() + 15 min`), one `vendor_orders` row per distinct vendor, `order_items` with name and price snapshots, and a `payments` row (`created`).
4. **Create the gateway order.** After the commit, call Razorpay Orders API (amount in paise, `receipt = order_number`) or the mock gateway. This happens after the commit so that no row lock is held during a network call.
5. **Mark paid.** Both the Razorpay `payment.captured` webhook and the client-side `verify` call run the same idempotent `PaymentService.mark_captured`. Whichever arrives first wins and the other is a no-op. This matters in local development, where webhooks need a tunnel.
6. **Commit stock, accrue commission, notify.** Convert reservations into real stock decrements, write one `commissions` row per order item plus the ledger entries, clear the purchased lines from the cart, and enqueue notifications.

Failure paths:

- **`payment.failed` or reservation expiry.** A Celery beat task `release_expired_reservations` runs every minute. It sets `reserved = reserved - qty`, moves the order and its sub-orders to `cancelled`, and marks the payment `failed`.
- **A captured payment arrives after expiry.** The capture handler tries to re-reserve stock. If that succeeds, the order proceeds. If not, the order is cancelled and an automatic full refund is issued.

```mermaid
sequenceDiagram
    autonumber
    actor C as Customer
    participant W as Next.js Checkout
    participant API as FastAPI CheckoutService
    participant R as Redis
    participant DB as PostgreSQL
    participant RZ as Razorpay or Mock Gateway
    participant WH as Webhook Router
    participant Q as Celery Worker
    actor V as Vendors

    C->>W: Click Place order
    W->>API: POST /api/v1/checkout with Idempotency-Key and address_id
    API->>R: SET NX idem key with request hash
    alt key already done
        R-->>API: stored response
        API-->>W: replay stored 201 response
    else first attempt
        API->>DB: BEGIN
        API->>DB: SELECT cart_items JOIN products JOIN vendors
        API->>API: Recompute totals from DB prices and ignore client totals
        API->>DB: SELECT inventory WHERE product_id IN cart ORDER BY product_id FOR UPDATE
        alt any line has stock minus reserved below quantity
            API->>DB: ROLLBACK
            API-->>W: 409 OUT_OF_STOCK with offending lines
        else all lines available
            API->>DB: UPDATE inventory SET reserved = reserved + qty
            API->>DB: INSERT orders status placed, expiry in 15 min
            API->>DB: INSERT vendor_orders, one per vendor
            API->>DB: INSERT order_items with price snapshots
            API->>DB: INSERT payments status created
            API->>DB: COMMIT
            API->>RZ: Create gateway order, amount in paise, receipt order_number
            RZ-->>API: provider_order_id
            API->>DB: UPDATE payments SET provider_order_id
            API->>R: Store response under idem key for 24h
            API-->>W: 201 order_id, provider_order_id, key_id, amount
        end
    end

    W->>RZ: Open Razorpay Checkout widget
    C->>RZ: Pay with test card or UPI
    RZ-->>W: payment_id and signature
    W->>API: POST /api/v1/payments/razorpay/verify
    API->>API: Verify HMAC SHA256 of order_id and payment_id
    API->>API: mark_captured (idempotent, same as webhook path)
    API-->>W: 200 show order success page

    RZ->>WH: POST /api/v1/webhooks/razorpay payment.captured
    WH->>WH: Verify X-Razorpay-Signature over raw body
    WH->>DB: INSERT webhook_events ON CONFLICT DO NOTHING
    alt duplicate event or payment already captured
        WH-->>RZ: 200 already processed
    else new capture
        WH->>DB: BEGIN
        WH->>DB: UPDATE payments captured, orders paid, vendor_orders paid
        WH->>DB: UPDATE inventory SET stock = stock - qty, reserved = reserved - qty
        WH->>DB: INSERT commissions per order item
        WH->>DB: INSERT vendor_ledger_entries sale, commission, GST, fee share
        WH->>DB: DELETE purchased cart_items
        WH->>DB: COMMIT
        WH->>Q: enqueue notify_vendors and send_order_confirmation
        WH-->>RZ: 200 OK
        Q-->>V: Email and dashboard alert per sub-order
        Q-->>C: Order confirmation email
    end
```

The core of the reservation step, as an illustration:

```python
async with session.begin():
    rows = (await session.execute(
        select(Inventory)
        .where(Inventory.product_id.in_(qty_by_product))
        .order_by(Inventory.product_id)
        .with_for_update()
    )).scalars().all()
    short = [r for r in rows if r.stock - r.reserved < qty_by_product[r.product_id]]
    if short:
        raise OutOfStockError(details=[...])   # transaction rolls back
    for r in rows:
        r.reserved += qty_by_product[r.product_id]
    order = await order_service.create_split_order(session, user, cart_lines, address, idem_key)
```

Webhook signature verification uses `hmac.compare_digest(hmac.new(secret, raw_body, sha256).hexdigest(), header)` on the **raw** request bytes, read before any JSON parsing.

---

## 2.9 Order and Sub-Order Lifecycle

There are two levels of status. The **vendor order** (sub-order) is the operational unit: each vendor accepts, packs and ships independently. The **parent order** is what the customer sees, and its status is derived from its sub-orders by `OrderService.recompute_parent_status()` after every sub-order transition. All transitions go through one transition table in code (`ALLOWED[(from, to)] -> roles`). Any other transition returns `409 INVALID_TRANSITION`, and every transition writes an `audit_logs` row.

Vendor order (sub-order) lifecycle:

```mermaid
stateDiagram-v2
    [*] --> placed : customer checks out
    placed --> paid : system on payment captured
    placed --> cancelled : system on payment failure or expiry
    paid --> accepted : vendor accepts
    paid --> cancelled : vendor rejects or customer cancels or admin
    accepted --> packed : vendor packs
    accepted --> cancelled : vendor or admin cancels
    packed --> shipped : vendor hands over
    packed --> cancelled : admin cancels
    shipped --> delivered : vendor or admin confirms delivery
    cancelled --> refunded : system refunds captured amount
    delivered --> refunded : admin approves return
    cancelled --> [*]
    delivered --> [*]
    refunded --> [*]
```

Parent order lifecycle (derived from sub-orders):

```mermaid
stateDiagram-v2
    [*] --> placed : checkout created
    placed --> paid : payment captured
    placed --> cancelled : payment failed or reservation expired or customer cancels
    paid --> processing : first sub-order accepted
    paid --> cancelled : every sub-order cancelled
    processing --> delivered : every non-cancelled sub-order delivered
    processing --> cancelled : every sub-order cancelled
    cancelled --> refunded : refunds for all captured amounts processed
    delivered --> refunded : full return refunded
    delivered --> [*]
    cancelled --> [*]
    refunded --> [*]
```

Who can trigger each sub-order transition:

| From | To | Customer | Vendor (owner) | Admin | System |
|---|---|:-:|:-:|:-:|:-:|
| placed | paid | - | - | - | Yes (capture handler) |
| placed | cancelled | Yes | - | Yes | Yes (failure or expiry) |
| paid | accepted | - | Yes | Yes | - |
| paid | cancelled | Yes | Yes (reject, reason required) | Yes | - |
| accepted | packed | - | Yes | Yes | - |
| accepted | cancelled | - | Yes (reason required) | Yes | - |
| packed | shipped | - | Yes | Yes | - |
| packed | cancelled | - | - | Yes | - |
| shipped | delivered | - | Yes (no courier integration in scope) | Yes | - |
| cancelled | refunded | - | - | Yes (manual) | Yes (auto when captured) |
| delivered | refunded | - | - | Yes (return approved) | - |

Side effects attached to transitions:

- Cancelling before `paid` releases reservations.
- Cancelling after `paid` restocks inventory (`stock += qty`), reverses the commission (`commissions.status = reversed`, plus a `commission_reversal_credit` ledger entry), and creates a `refunds` row.
- Reaching `delivered` sets `delivered_at`, which starts the T+7 settlement clock.

A partial refund (one sub-order out of two) leaves the parent in `processing` or `delivered`, and the refunded amount is shown in the order details.

---

## 2.10 Commission and Settlement

### 2.10.1 Commission rules

The rate is resolved per **order item** at payment time and frozen in `commissions.rate_pct`, so later rate changes never alter historical orders.

1. If `vendors.commission_pct_override` is not null, use it (negotiated rate for that vendor).
2. Otherwise use `categories.commission_pct` of the product's category. If that is null, walk up `parent_id` to the nearest ancestor with a rate.
3. Otherwise use the platform default from settings (10%).

Commission is charged on the item value including GST, which is a simplification. **GST at 18% is added on the commission**, because the platform's service to the vendor is taxable. Both amounts are deducted from the vendor's payout.

The gateway fee (assumed 2% plus 18% GST on the fee) is passed through to vendors pro rata to their share of the order. A setting `GATEWAY_FEE_BEARER = vendor | platform` allows switching. Rounding is per line with `ROUND_HALF_UP` to paise; the last vendor gets the rounding remainder of the fee split so totals always reconcile.

Out of scope and mentioned only as future work: TCS under GST for e-commerce operators (1%), TDS under section 194-O, shipping-fee commission, and delivery fees (assumed ₹0 here).

### 2.10.2 Worked example (2 vendors, one customer order)

Category rates: Staples 8%, Edible Oils 6%, Dairy 10%, Instant Food 12%. Vendor B has a negotiated override of 7%. Marketplace prices are the vendors' own prices; they intentionally differ slightly from the Blinkit and Zepto comparator prices.

| Vendor | Item | Category | Qty x Price | Line total | Rate | Commission |
|---|---|---|---|---|---|---|
| A: FreshMart | Aashirvaad Atta 5kg | Staples | 2 x ₹260.00 | ₹520.00 | 8% | ₹41.60 |
| A: FreshMart | Tata Salt 1kg | Staples | 4 x ₹27.00 | ₹108.00 | 8% | ₹8.64 |
| A: FreshMart | Fortune Sunflower Oil 1L | Edible Oils | 1 x ₹146.00 | ₹146.00 | 6% | ₹8.76 |
| B: DailyNeeds | Amul Taaza Milk 500ml | Dairy | 6 x ₹33.00 | ₹198.00 | 7% (override) | ₹13.86 |
| B: DailyNeeds | Maggi Noodles 70g | Instant Food | 12 x ₹14.00 | ₹168.00 | 7% (override) | ₹11.76 |

Order total paid by the customer: **₹1,140.00** (A ₹774.00 + B ₹366.00). Gateway fee: 2% x ₹1,140 = ₹22.80, plus 18% GST = ₹4.10, so **₹26.90** in total. This is split pro rata: A gets 774/1140 x 26.90 = ₹18.26, and B gets the remainder, ₹8.64.

| | Vendor A | Vendor B | Total |
|---|---:|---:|---:|
| Gross sales | ₹774.00 | ₹366.00 | ₹1,140.00 |
| Commission | -₹59.00 | -₹25.62 | -₹84.62 |
| GST on commission (18%) | -₹10.62 | -₹4.61 | -₹15.23 |
| Gateway fee share (incl. GST) | -₹18.26 | -₹8.64 | -₹26.90 |
| **Net payout** | **₹686.12** | **₹327.13** | **₹1,013.25** |

Reconciliation: ₹1,013.25 (vendor payouts) + ₹84.62 (platform revenue) + ₹15.23 (GST payable to government) + ₹26.90 (gateway) = ₹1,140.00.

### 2.10.3 Money flow

The customer pays the gateway. The gateway keeps its fee and settles the rest into the platform's nodal or escrow balance (with Razorpay Route this is the platform's Razorpay balance). After the return window, the settlement batch transfers each vendor's net to its linked account. The platform keeps the commission, and holds the GST on commission until it is remitted.

```mermaid
flowchart LR
    CUST["Customer pays ₹1,140.00"] --> GW["Razorpay gateway (test mode)"]
    GW -->|"fee ₹26.90"| FEE["Gateway fee and GST on fee"]
    GW -->|"settles ₹1,113.10 T+2"| NODAL["Platform nodal / escrow balance"]
    NODAL -->|"T+7 Route transfer ₹686.12"| VA["Vendor A bank: FreshMart"]
    NODAL -->|"T+7 Route transfer ₹327.13"| VB["Vendor B bank: DailyNeeds"]
    NODAL -->|"commission ₹84.62"| REV["Platform revenue"]
    NODAL -->|"GST on commission ₹15.23"| GST["GST payable"]
    NODAL -.->|"refunds if returned"| CUST
```

### 2.10.4 Settlement cycle and ledger

**Ledger approach.** `vendor_ledger_entries` is append-only. A vendor's balance is always `SUM(amount)` of their entries, and nothing is ever updated in place. Corrections are new `adjustment` entries. When the payment is captured, each sub-order posts entries. For Vendor A, these are:

| entry_type | amount |
|---|---:|
| sale_credit | +774.00 |
| commission_debit | -59.00 |
| commission_gst_debit | -10.62 |
| gateway_fee_debit | -18.26 |

A cancellation or refund posts `refund_debit` and `commission_reversal_credit` (plus the GST reversal), so the balance stays correct without editing history. A payout posts `payout_debit` for the transferred amount, which brings the settled portion back to zero.

**Settlement batch (T+7).** A Celery beat schedule runs `settlement.run_daily` at 02:00 IST. A sub-order becomes eligible 7 days after `delivered_at`, which covers the return window. Admins can also trigger the batch from the dashboard for the demo. A `settle_immediately` flag in dev settings allows T+0.

```mermaid
flowchart TD
    START["Celery beat 02:00 IST<br/>settlement.run_daily"] --> LOCK["Acquire Redis lock settlement:run"]
    LOCK --> SEL["Select vendor_orders<br/>status delivered, delivered_at older than 7 days,<br/>settlement_id null"]
    SEL --> GRP["Group by vendor"]
    GRP --> CHK{"Vendor approved and<br/>payout account present?"}
    CHK -->|"no"| HOLD["Create settlement on_hold<br/>notify admin"]
    CHK -->|"yes"| CALC["Sum ledger entries of those sub-orders<br/>gross, commission, GST, fees, refunds"]
    CALC --> NET{"Net payout above zero?"}
    NET -->|"no"| CARRY["Carry forward, no transfer"]
    NET -->|"yes"| CREATE["INSERT settlements status processing<br/>link vendor_orders.settlement_id"]
    CREATE --> XFER["Gateway transfer<br/>Razorpay Route or mock"]
    XFER --> OK{"Transfer succeeded?"}
    OK -->|"yes"| PAID["settlements paid<br/>ledger payout_debit<br/>commissions settled<br/>email vendor statement"]
    OK -->|"no"| RETRY["settlements failed, attempts plus 1<br/>retry with backoff up to 3 times"]
    RETRY --> XFER
```

Safety properties:

- The batch is idempotent: `UNIQUE(vendor_id, period_start, period_end)` on `settlements`, and sub-orders are claimed by setting `settlement_id` inside the same transaction.
- The Redis lock prevents two workers from running the batch at once.
- Transfers use `settlements.id` as the idempotency reference, so a retry cannot pay twice.
- The `transfer.processed` webhook confirms asynchronous Route transfers.

---

## 2.11 Backend Layering and Project Structure

Requests pass through thin layers, each with one job:

- **Routers** handle HTTP only: parsing, status codes, response models.
- **Dependencies** handle cross-cutting checks: DB session, current user, role, vendor approval, pagination params.
- **Services** hold business rules and own transaction boundaries.
- **Repositories** hold SQLAlchemy queries, always scoped by owner where relevant.
- **Adapters** wrap external systems: payment gateway, storage, email.

Services never import FastAPI, so the same services can be called from Celery tasks and seed scripts.

```mermaid
flowchart TD
    REQ["HTTP request"] --> MW["Middleware<br/>request_id, CORS, structured logging, rate limit"]
    MW --> RT["Router<br/>app/api/v1/routes"]
    RT --> DEP["Dependencies<br/>get_db, get_current_user, require_roles, require_approved_vendor, pagination"]
    RT --> VAL["Pydantic v2 schemas<br/>request validation and response models"]
    DEP --> SVC["Service layer<br/>business rules, state machines, transactions"]
    VAL --> SVC
    SVC --> REPO["Repository layer<br/>SQLAlchemy 2.0 async"]
    REPO --> DB[("PostgreSQL 16 on Supabase")]
    SVC --> PAY["Payment adapter<br/>RazorpayGateway or MockGateway"]
    SVC --> STO["Storage adapter<br/>Supabase Storage signed URLs"]
    SVC --> TASKS["Celery tasks via Upstash Redis<br/>emails, reservations sweeper, settlement"]
    SVC -.->|"raises AppError"| EH["Exception handlers<br/>error envelope and status mapping"]
    RT -.->|"RequestValidationError"| EH
    EH --> RESP["JSON response with request_id"]
```

**Validation.** Pydantic v2 models use strict types. Examples:

- `EmailStr`
- `constr(pattern=...)` for pincode, GSTIN (`^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$`), PAN and IFSC
- `condecimal(gt=0, max_digits=12, decimal_places=2)` for prices
- `conint(ge=1, le=99)` for quantities
- `model_validator`s for cross-field rules such as `mrp >= price`

Response models never include `password_hash` or token hashes. The database CHECK constraints repeat the critical rules as a last line of defence.

**Error handling.** Domain errors subclass `AppError(code, message, http_status, details)`. Examples are `NotFoundError`, `ForbiddenError`, `ConflictError`, `OutOfStockError`, `InvalidTransitionError` and `PaymentGatewayError`. Exception handlers turn them into the standard envelope:

- `RequestValidationError` becomes `422 VALIDATION_ERROR` with field paths.
- `IntegrityError` from unique violations becomes `409` with a friendly code.
- Any other exception becomes `500 INTERNAL_ERROR`; the stack trace is logged, never returned.

```python
@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.http_status,
        content={"error": {"code": exc.code, "message": exc.message,
                           "details": exc.details, "request_id": request.state.request_id}},
    )
```

**Logging and observability.**

- `structlog` writes JSON logs with `request_id`, `user_id`, `role`, `path`, `status` and `latency_ms`. The request id is also returned as the `X-Request-ID` header.
- Payment and webhook logs include provider ids, never card data or secrets.
- Sentry (free tier) is optional.
- Business events (vendor approved, order status change, price change, refund, settlement) go to `audit_logs`, not just to logs.

**Proposed folder tree for `/apps/api`:**

```text
apps/api/
  pyproject.toml
  alembic.ini
  Dockerfile
  .env.example
  alembic/
    env.py
    versions/
  app/
    main.py                     # app factory, middleware, routers, exception handlers
    core/
      config.py                 # pydantic-settings: DB URL, JWT secrets, Razorpay keys, fee settings
      db.py                     # async engine, session factory
      security.py               # argon2 hashing, JWT encode/decode, refresh token hashing
      errors.py                 # AppError hierarchy and handlers
      logging.py                # structlog setup, request_id middleware
      redis.py                  # client, idempotency helper, locks, rate limiter
    api/
      deps.py                   # get_db, get_current_user, require_roles, require_approved_vendor, Pagination
      v1/
        router.py
        routes/
          auth.py  me.py  catalog.py  cart.py  checkout.py  orders.py
          payments.py  webhooks.py  vendor.py  admin.py  comparator.py  health.py
    models/                     # SQLAlchemy 2.0 declarative models
      user.py  vendor.py  catalog.py  inventory.py  cart.py  order.py
      payment.py  commission.py  settlement.py  audit.py  comparator.py
    schemas/                    # Pydantic v2 request and response models
      common.py  auth.py  catalog.py  cart.py  order.py  vendor.py  admin.py  comparator.py
    repositories/
      base.py  users.py  vendors.py  products.py  inventory.py  orders.py
      payments.py  ledger.py  comparator.py
    services/
      auth_service.py  vendor_service.py  catalog_service.py  cart_service.py
      checkout_service.py  order_service.py  order_state.py
      commission_service.py  settlement_service.py  audit_service.py  comparator_service.py
      payments/
        gateway.py              # PaymentGateway Protocol
        razorpay_gateway.py
        mock_gateway.py
    workers/
      celery_app.py             # broker and beat schedule
      tasks/
        notifications.py  reservations.py  settlement.py
    seed/
      __main__.py               # python -m app.seed
      data/
        users.json  categories.json  vendors.json  products.json  comparator.json
  tests/
    conftest.py                 # test DB via testcontainers or a Supabase branch
    test_auth.py  test_rbac.py  test_checkout_concurrency.py
    test_order_state.py  test_commission.py  test_webhooks.py
```

Tests worth writing first:

- An RBAC matrix test (parametrized over endpoint and role).
- A concurrency test that fires 10 parallel checkouts for the last 3 units and asserts that exactly 3 succeed.
- A commission test that reproduces the ₹1,140 worked example exactly.
- A webhook test that sends the same event twice and asserts it is processed once.

---

## 2.12 Seed Data Plan

`python -m app.seed` is idempotent. It upserts on natural keys (`email`, `slug`, `(vendor_id, sku)`, `platforms.code`), so it can be re-run safely on Supabase. Images are placeholders uploaded once to a public `product-images` bucket. All seeded passwords come from `.env` (`SEED_PASSWORD`) and are documented in the README for reviewers.

**Users and vendors**

| Email | Role | Vendor | Vendor status | Commission override |
|---|---|---|---|---|
| admin@bpower.test | admin | - | - | - |
| freshmart@bpower.test | vendor | FreshMart Grocers | approved | none (category rates) |
| dailyneeds@bpower.test | vendor | DailyNeeds Store | approved | 7% |
| greenbasket@bpower.test | vendor | GreenBasket Organics | pending (to demo approval) | - |
| asha@bpower.test | customer | - | - | - |
| rahul@bpower.test | customer | - | - | - |

**Categories** (commission %): Grocery (root, 8), with children Staples (8), Edible Oils (6), Dairy (10), Instant Food (12), Beverages (10), and Personal Care (root, 12).

**Marketplace products** (12 in total, above the minimum of 5). The rows marked "Linked" point to a canonical product and therefore show comparator prices.

| Vendor | Product | Category | Price / MRP | Stock | Canonical link |
|---|---|---|---|---|---|
| FreshMart | Aashirvaad Whole Wheat Atta 5kg | Staples | ₹260 / ₹285 | 40 | Linked |
| FreshMart | Tata Salt 1kg | Staples | ₹27 / ₹30 | 120 | Linked |
| FreshMart | Fortune Sunflower Oil 1L | Edible Oils | ₹146 / ₹175 | 35 | Linked |
| FreshMart | India Gate Basmati Rice 1kg | Staples | ₹139 / ₹160 | 25 | - |
| FreshMart | Toor Dal 1kg | Staples | ₹165 / ₹180 | 3 (low-stock demo) | - |
| FreshMart | Brooke Bond Red Label Tea 250g | Beverages | ₹140 / ₹150 | 30 | - |
| DailyNeeds | Amul Taaza Toned Milk 500ml | Dairy | ₹33 / ₹34 | 60 | Linked |
| DailyNeeds | Maggi 2-Minute Noodles 70g | Instant Food | ₹14 / ₹15 | 200 | Linked |
| DailyNeeds | Amul Butter 100g | Dairy | ₹58 / ₹60 | 45 | - |
| DailyNeeds | Mother Dairy Curd 400g | Dairy | ₹45 / ₹50 | 0 (out-of-stock demo) | - |
| DailyNeeds | Dove Soap 100g | Personal Care | ₹52 / ₹60 | 80 | - |
| DailyNeeds | Colgate Strong Teeth 200g | Personal Care | ₹105 / ₹120 | 50 | - |

**Demo orders.** Seed two historical orders for `asha`:

- One that spans both vendors (status `delivered`, `delivered_at` = now minus 8 days), so the settlement batch has something to pay out immediately.
- One in `paid`, so the vendor dashboard has a sub-order to accept and ship.

**Comparator seed.** Platforms `blinkit` and `zepto` are active, and `instamart` is seeded as inactive. There is one canonical product per sample item, each with one `platform_products` row per platform and `product_matches` rows set to `confirmed` with method `manual`. A seed `scrape_runs` row (status `success`, pincode `560001`) owns the latest snapshots:

| Canonical product | Blinkit price | Zepto price | Cheapest |
|---|---:|---:|---|
| Amul Taaza Toned Milk 500ml | ₹34 | ₹32 | Zepto |
| Tata Salt 1kg | ₹28 | ₹26 | Zepto |
| Aashirvaad Whole Wheat Atta 5kg | ₹265 | ₹259 | Zepto |
| Fortune Sunflower Oil 1L | ₹145 | ₹149 | Blinkit |
| Maggi 2-Minute Noodles 70g | ₹14 | ₹15 | Blinkit |

Snapshot fields:

- `mrp` is copied from the marketplace MRP above, and `discount_pct = round((mrp - price) / mrp * 100, 2)`.
- `in_stock = true`.
- `eta_minutes` is 10 to 15 for Blinkit and 8 to 12 for Zepto.

So that the price-history chart is not empty, the seeder also generates 7 days of **synthetic** daily snapshots per listing (plus or minus 3% jitter around the sample price, flagged in `scrape_runs.error_summary` as `{"synthetic": true}`). The final snapshot always equals the sample values above.

---

## 2.13 Frontend Page Map (Marketplace)

The Next.js App Router uses three route groups that share one design system (shadcn/ui), each with its own layout:

- `(shop)` for guests and customers
- `(vendor)` for the vendor dashboard
- `(admin)` for the admin console

Server data is fetched with TanStack Query hooks generated from the OpenAPI schema (`openapi-typescript`). `middleware.ts` guards `/vendor/*`, `/admin/*`, `/checkout`, `/orders/*` and `/account/*` by the role cookie, and the API enforces the same rules again. The comparator pages (`/compare/*`) are specified in the comparator section and are linked from product pages.

```mermaid
flowchart LR
    subgraph SHOP["Storefront - route group (shop)"]
        HOME["/ home: categories, deals"]
        PL["/products: search, category, price, stock filters"]
        CAT["/categories/[slug]"]
        PD["/products/[slug]: details plus Blinkit and Zepto prices"]
        VS["/stores/[vendorSlug]"]
        CART["/cart: grouped by vendor"]
        CO["/checkout: address, review, pay"]
        OK["/checkout/success/[orderId]"]
        OH["/orders: order history"]
        OD["/orders/[id]: sub-order timeline"]
        ADDR["/account/addresses"]
        LOGIN["/login"]
        REG["/register"]
        VREG["/sell: vendor registration"]
        CMP["/compare/[canonicalId]"]
    end

    subgraph VEND["Vendor dashboard - route group (vendor)"]
        VST["/vendor/status: pending or rejected"]
        VD["/vendor: KPIs"]
        VP["/vendor/products"]
        VPN["/vendor/products/new"]
        VPE["/vendor/products/[id]/edit: price, stock, images"]
        VO["/vendor/orders"]
        VOD["/vendor/orders/[id]: accept, pack, ship"]
        VPAY["/vendor/payouts: ledger and settlements"]
        VPR["/vendor/profile"]
    end

    subgraph ADMN["Admin console - route group (admin)"]
        AD0["/admin: overview"]
        AV["/admin/vendors: filter by status"]
        AVD["/admin/vendors/[id]: approve, reject, suspend"]
        AP["/admin/products"]
        AC["/admin/categories: commission %"]
        AO["/admin/orders"]
        AOD["/admin/orders/[id]: override, refund"]
        AS["/admin/settlements: run batch"]
        AM["/admin/matches: comparator review"]
        AL["/admin/audit-logs"]
    end

    HOME --> PL
    HOME --> CAT
    CAT --> PD
    PL --> PD
    PD --> VS
    PD --> CMP
    PD --> CART
    CART --> CO
    CO --> OK
    OK --> OD
    OH --> OD
    CO --> ADDR
    CART -->|"not logged in"| LOGIN
    LOGIN --> REG
    VREG --> VST
    VST -->|"approved"| VD
    VD --> VP
    VP --> VPN
    VP --> VPE
    VD --> VO
    VO --> VOD
    VD --> VPAY
    VD --> VPR
    AD0 --> AV
    AV --> AVD
    AD0 --> AP
    AD0 --> AC
    AD0 --> AO
    AO --> AOD
    AD0 --> AS
    AD0 --> AM
    AD0 --> AL
```

Key UI behaviours tied to the backend design:

- **Cart is grouped by vendor.** This shows the split that checkout will create, with per-vendor subtotals.
- **Checkout handles stock and price conflicts.** On `409 OUT_OF_STOCK` or `PRICE_CHANGED`, it shows inline line-level messages from `error.details` and offers "update cart".
- **The pay button cannot double-submit.** It generates the `Idempotency-Key` once per attempt and keeps it in component state across retries.
- **Vendor order pages show only valid next actions.** The buttons come from the server, via an `allowed_transitions` field in the sub-order response.
- **Product detail pages show both prices.** A comparator card appears only when `canonical_product_id` is set, with a freshness label ("updated 12 min ago") and a clear note that Blinkit and Zepto prices are informational.
