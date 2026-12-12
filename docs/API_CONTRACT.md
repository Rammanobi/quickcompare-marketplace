# API contract (v1)

Base URL: `http://localhost:8000/api/v1`. JSON in and out. Money is serialised as a **string with 2 decimals** (`"34.00"`). Timestamps are ISO-8601 with timezone.

Auth: `Authorization: Bearer <access_token>` from `POST /auth/login`. Roles: `customer`, `vendor`, `admin`.

Every error has this shape:

```json
{"error": {"code": "OUT_OF_STOCK", "message": "Only 2 left of Tata Salt 1kg", "details": {...}}}
```

Status codes: 400 bad request, 401 not logged in or token invalid, 403 wrong role or vendor not approved, 404 not found, 409 conflict (stock, duplicate, bad state transition), 422 validation (`details` = list of `{field, message}`).

List responses are paginated: `{"items": [...], "total": 42, "page": 1, "page_size": 20}`. Query params: `page` (default 1) and `page_size` (default 20, max 100).

## Shared shapes

```
UserOut      {id, email, full_name, role}
VendorOut    {id, business_name, slug, status, phone, gstin, commission_rate|null, rejection_reason|null, created_at, email}
CategoryOut  {id, name, slug, parent_id|null, commission_rate}
ProductOut   {id, name, slug, description|null, brand|null, unit_label|null, image_url|null,
              price, mrp, discount_pct (int), stock (int), in_stock (bool), is_active,
              category: {id, name, slug}, vendor: {id, business_name, slug}}
CartOut      {id, items: [{id, product: ProductOut, qty, line_total}], items_total, item_count}
OrderItemOut {id, product_id, product_name, unit_price, qty, line_total}
VendorOrderOut {id, vendor: {id, business_name}, status, subtotal, commission_total,
               gst_on_commission, payout_amount, settlement_status, items: [OrderItemOut]}
OrderOut     {id, status, items_total, grand_total, shipping_address, created_at,
              payment: {provider, status, amount, provider_ref} | null,
              vendor_orders: [VendorOrderOut]}
```

## Auth (`/auth`)

| Method | Path | Who | Body / query | Returns |
|---|---|---|---|---|
| POST | /auth/register | public | `{email, password (min 8), full_name}` | 201 `{access_token, token_type:"bearer", user: UserOut}` |
| POST | /auth/register-vendor | public | `{email, password, full_name, business_name, phone?, gstin?}` | 201 same as above (user.role = vendor, vendor status = pending) |
| POST | /auth/login | public | `{email, password}` | 200 same as above; 401 `INVALID_CREDENTIALS` |
| GET | /auth/me | any logged in | | `UserOut` + `vendor: VendorOut|null` |

## Catalog (public)

| Method | Path | Query | Returns |
|---|---|---|---|
| GET | /categories | | `[CategoryOut]` |
| GET | /products | `q, category (slug), vendor (slug), min_price, max_price, in_stock (bool), sort = relevance\|price_asc\|price_desc\|newest\|discount, page, page_size` | paginated `ProductOut` (only active, non-deleted, approved-vendor products) |
| GET | /products/{slug} | | `ProductOut` |

## Cart (`/cart`, customer)

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | /cart | | `CartOut` (created empty if missing) |
| POST | /cart/items | `{product_id, qty (1-50)}`, adds to the qty if already in the cart | `CartOut` |
| PATCH | /cart/items/{item_id} | `{qty (1-50)}` | `CartOut` |
| DELETE | /cart/items/{item_id} | | `CartOut` |

## Checkout and orders (customer)

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | /checkout | `{shipping_address (min 10 chars), payment_method: "mock"}` | 201 `OrderOut`. 400 `CART_EMPTY`; 409 `OUT_OF_STOCK` / `PRODUCT_UNAVAILABLE` |
| GET | /orders | page | paginated `OrderOut`, newest first |
| GET | /orders/{id} | | `OrderOut` (404 if not yours) |

Checkout, in one transaction:
1. Lock the inventory rows (`FOR UPDATE`, ordered by product_id).
2. Check stock, then decrement it.
3. Create the order, one vendor_order per vendor, and the order_items (with snapshots).
4. Create a mock payment with status captured.
5. Create commissions per item. The rate is the vendor override if set, else the category rate, else the default.
6. Compute each vendor_order's `commission_total`, `gst_on_commission` (18% of commission_total, rounded once per vendor order) and `payout_amount` (subtotal − commission − GST).
7. Empty the cart.

## Vendor (`/vendor`, role vendor)

| Method | Path | Who | Body | Returns |
|---|---|---|---|---|
| GET | /vendor/me | any vendor (pending ok) | | `VendorOut` |
| GET | /vendor/products | approved | `q, page` | paginated `ProductOut` (own products, including inactive; not deleted) |
| POST | /vendor/products | approved | `{name, category_id, price, mrp, stock, description?, brand?, unit_label?, image_url?}` | 201 `ProductOut` |
| PATCH | /vendor/products/{id} | approved, owner | any of the above except stock, plus `is_active` | `ProductOut` |
| DELETE | /vendor/products/{id} | approved, owner | | 204 (soft delete) |
| PUT | /vendor/products/{id}/inventory | approved, owner | `{stock (>=0)}` | `ProductOut` |
| GET | /vendor/orders | approved | `status?, page` | paginated `VendorOrderOut` + `order_id, created_at, shipping_address, customer_name` |
| PATCH | /vendor/orders/{vendor_order_id}/status | approved, owner | `{status}` | `VendorOrderOut`. 409 `INVALID_TRANSITION` |
| GET | /vendor/summary | approved | | `{gross_sales, commission, gst_on_commission, payout_due, payout_settled, orders_count, products_count, low_stock_count}` |

Another vendor's product or order returns **404** (we don't reveal that it exists).

Allowed transitions: pending→accepted | cancelled; accepted→shipped | cancelled; shipped→delivered. The parent order status is derived: all delivered → completed; all cancelled → cancelled; any shipped or delivered → partially_shipped; otherwise placed. Cancelling a sub-order restores its stock.

## Admin (`/admin`, role admin)

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | /admin/vendors | `status?, page` | paginated `VendorOut` |
| POST | /admin/vendors/{id}/approve | | `VendorOut` |
| POST | /admin/vendors/{id}/reject | `{reason (min 3)}` | `VendorOut` |
| GET | /admin/categories | | `[CategoryOut]` |
| POST | /admin/categories | `{name, parent_id?, commission_rate}` | 201 `CategoryOut` |
| PATCH | /admin/categories/{id} | `{name?, commission_rate?}` | `CategoryOut` |
| DELETE | /admin/categories/{id} | | 204; 409 `CATEGORY_IN_USE` if it has products |
| GET | /admin/products | `q, vendor_id?, page` | paginated `ProductOut` (all, including inactive) |
| PATCH | /admin/products/{id} | `{is_active}` | `ProductOut` |
| DELETE | /admin/products/{id} | | 204 (soft delete) |
| GET | /admin/orders | `status?, page` | paginated `OrderOut` + `customer_email` |
| GET | /admin/settlements | | `[{vendor: {id, business_name}, orders, gross_sales, commission, gst_on_commission, payout_due, payout_settled}]` (only delivered sub-orders are due) |
| POST | /admin/settlements/{vendor_id}/mark-paid | | `{settled_count, amount}`: marks delivered, unsettled sub-orders as settled |
| GET | /admin/scrape-runs | `page` | paginated `{id, platform, mode, status, units_total, units_failed, items_seen, stop_reason, started_at, finished_at}` |
| POST | /admin/scrape-runs | | 202 `{started: true}`: runs one refresh cycle now |

## Compare (`/compare`, public)

| Method | Path | Query | Returns |
|---|---|---|---|
| GET | /compare/platforms | | `[{code, name, is_active}]` |
| GET | /compare/pincodes | | `{default: "560001", pincodes: ["560001","560103"]}` |
| GET | /compare/search | `q (required, min 2), pincode (default from settings), sort = price\|unit_price\|savings, in_stock_only (bool), platforms (comma codes)` | `{query, pincode, data_freshness, results: [CompareResult]}` |
| GET | /compare/products/{canonical_id} | `pincode` | `CompareResult` + `history: [{platform, price, scraped_at}]` (last 24 h) |

```
CompareResult {
  canonical_product_id, name, brand, quantity ("500 ml"), image_url,
  lowest_price, lowest_platform, savings (max - min among in-stock offers), savings_pct,
  offers: [{
     platform: {code, name}, title, price, mrp, discount_pct, in_stock, eta_minutes,
     unit_price ("₹6.40 / 100 ml"), last_updated, is_stale, is_lowest
  }]
}
```

Offers are sorted by price ascending, out-of-stock last. `is_lowest` is true only for the cheapest **in-stock** offer. `is_stale` is true when `last_updated` is older than `PRICE_STALE_AFTER_MINUTES` (30). The `sort` param orders the `results` list: `price` = lowest_price, `savings` = savings desc, `unit_price` = lowest unit price.

## Health

`GET /healthz` returns `{status}`. `GET /readyz` returns `{status, data_freshness: {last_scraped_at, age_minutes, is_stale}}`.

## Demo accounts (seed)

| Role | Email | Password |
|---|---|---|
| admin | admin@demo.local | Admin@123 |
| vendor (approved) | freshmart@demo.local | Vendor@123 |
| vendor (approved) | dailyneeds@demo.local | Vendor@123 |
| vendor (pending) | greenbasket@demo.local | Vendor@123 |
| customer | customer@demo.local | Customer@123 |
