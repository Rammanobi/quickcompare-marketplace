// Typed API client. One function per endpoint in docs/API_CONTRACT.md.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");
export const TOKEN_KEY = "qc_token";

export type Role = "customer" | "vendor" | "admin";
export type VendorStatus = "pending" | "approved" | "rejected" | string;

export interface FieldError {
  field: string;
  message: string;
}

export class ApiError extends Error {
  code: string;
  status: number;
  details: unknown;
  constructor(code: string, message: string, status = 0, details: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

// ---------- types ----------
export interface UserOut {
  id: number;
  email: string;
  full_name: string;
  role: Role;
}
export interface VendorOut {
  id: number;
  business_name: string;
  slug: string;
  status: VendorStatus;
  phone: string | null;
  gstin: string | null;
  commission_rate: string | null;
  rejection_reason: string | null;
  created_at: string;
  email: string;
}
export interface MeOut extends UserOut {
  vendor: VendorOut | null;
}
export interface AuthOut {
  access_token: string;
  token_type: string;
  user: UserOut;
}
export interface CategoryOut {
  id: number;
  name: string;
  slug: string;
  parent_id: number | null;
  commission_rate: string;
}
export interface ProductOut {
  id: number;
  name: string;
  slug: string;
  description: string | null;
  brand: string | null;
  unit_label: string | null;
  image_url: string | null;
  price: string;
  mrp: string;
  discount_pct: number;
  stock: number;
  in_stock: boolean;
  is_active: boolean;
  category: { id: number; name: string; slug: string };
  vendor: { id: number; business_name: string; slug: string };
}
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
export interface CartItem {
  id: number;
  product: ProductOut;
  qty: number;
  line_total: string;
}
export interface CartOut {
  id: number;
  items: CartItem[];
  items_total: string;
  item_count: number;
}
export interface OrderItemOut {
  id: number;
  product_id: number;
  product_name: string;
  unit_price: string;
  qty: number;
  line_total: string;
}
export type SubOrderStatus = "pending" | "accepted" | "shipped" | "delivered" | "cancelled";
export interface VendorOrderOut {
  id: number;
  vendor: { id: number; business_name: string };
  status: SubOrderStatus;
  subtotal: string;
  commission_total: string;
  gst_on_commission: string;
  payout_amount: string;
  settlement_status: string;
  items: OrderItemOut[];
}
export interface OrderOut {
  id: number;
  status: string;
  items_total: string;
  grand_total: string;
  shipping_address: string;
  created_at: string;
  payment: { provider: string; status: string; amount: string; provider_ref: string } | null;
  vendor_orders: VendorOrderOut[];
}
export interface VendorOrderListItem extends VendorOrderOut {
  order_id: number;
  created_at: string;
  shipping_address: string;
  customer_name: string;
}
export interface AdminOrder extends OrderOut {
  customer_email: string;
}
export interface VendorSummary {
  gross_sales: string;
  commission: string;
  gst_on_commission: string;
  payout_due: string;
  payout_settled: string;
  orders_count: number;
  products_count: number;
  low_stock_count: number;
}
export interface Settlement {
  vendor: { id: number; business_name: string };
  orders: number;
  gross_sales: string;
  commission: string;
  gst_on_commission: string;
  payout_due: string;
  payout_settled: string;
}
export interface ScrapeRun {
  id: number;
  platform: string;
  mode: string;
  status: string;
  units_total: number;
  units_failed: number;
  items_seen: number;
  stop_reason: string | null;
  started_at: string;
  finished_at: string | null;
}
export interface Platform {
  code: string;
  name: string;
  is_active: boolean;
}
export interface Offer {
  platform: { code: string; name: string };
  title: string;
  price: string;
  mrp: string | null;
  discount_pct: number | null;
  in_stock: boolean;
  eta_minutes: number | null;
  unit_price: string | null;
  last_updated: string;
  is_stale: boolean;
  is_lowest: boolean;
}
export interface CompareResult {
  canonical_product_id: number;
  name: string;
  brand: string | null;
  quantity: string | null;
  image_url: string | null;
  lowest_price: string | null;
  lowest_platform: string | null;
  savings: string | null;
  savings_pct: number | string | null;
  offers: Offer[];
}
export interface DataFreshness {
  last_scraped_at: string | null;
  age_minutes: number | null;
  is_stale: boolean;
}
export interface CompareSearchOut {
  query: string;
  pincode: string;
  data_freshness: DataFreshness | null;
  results: CompareResult[];
}
export interface ProductInput {
  name: string;
  category_id: number;
  price: string;
  mrp: string;
  stock?: number;
  description?: string | null;
  brand?: string | null;
  unit_label?: string | null;
  image_url?: string | null;
  is_active?: boolean;
}

// ---------- transport ----------
type Query = Record<string, string | number | boolean | null | undefined>;

function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

async function request<T>(
  method: string,
  path: string,
  opts: { query?: Query; body?: unknown } = {},
): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(opts.query ?? {})) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const url = `${API_URL}${path}${qs.toString() ? `?${qs}` : ""}`;
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new ApiError("NETWORK_ERROR", "Could not reach the server. Please check your connection and try again.");
  }
  if (res.status === 204) return undefined as T;
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON body */
  }
  if (!res.ok) {
    const env = (data as { error?: { code?: string; message?: string; details?: unknown } } | null)?.error;
    throw new ApiError(
      env?.code ?? "HTTP_ERROR",
      env?.message ?? `Request failed (${res.status})`,
      res.status,
      env?.details ?? null,
    );
  }
  return data as T;
}

const get = <T,>(p: string, query?: Query) => request<T>("GET", p, { query });
const post = <T,>(p: string, body?: unknown, query?: Query) => request<T>("POST", p, { body, query });
const patch = <T,>(p: string, body?: unknown) => request<T>("PATCH", p, { body });
const put = <T,>(p: string, body?: unknown) => request<T>("PUT", p, { body });
const del = <T,>(p: string) => request<T>("DELETE", p);

// ---------- endpoints ----------
export const api = {
  // auth
  register: (b: { email: string; password: string; full_name: string }) => post<AuthOut>("/auth/register", b),
  registerVendor: (b: {
    email: string;
    password: string;
    full_name: string;
    business_name: string;
    phone?: string;
    gstin?: string;
  }) => post<AuthOut>("/auth/register-vendor", b),
  login: (b: { email: string; password: string }) => post<AuthOut>("/auth/login", b),
  me: () => get<MeOut>("/auth/me"),

  // catalog
  categories: () => get<CategoryOut[]>("/categories"),
  products: (q: Query) => get<Page<ProductOut>>("/products", q),
  product: (slug: string) => get<ProductOut>(`/products/${encodeURIComponent(slug)}`),

  // cart
  cart: () => get<CartOut>("/cart"),
  addToCart: (product_id: number, qty: number) => post<CartOut>("/cart/items", { product_id, qty }),
  updateCartItem: (id: number, qty: number) => patch<CartOut>(`/cart/items/${id}`, { qty }),
  removeCartItem: (id: number) => del<CartOut>(`/cart/items/${id}`),

  // checkout / orders
  checkout: (shipping_address: string) =>
    post<OrderOut>("/checkout", { shipping_address, payment_method: "mock" }),
  orders: (page = 1) => get<Page<OrderOut>>("/orders", { page }),
  order: (id: number | string) => get<OrderOut>(`/orders/${id}`),

  // vendor
  vendorMe: () => get<VendorOut>("/vendor/me"),
  vendorProducts: (q: Query) => get<Page<ProductOut>>("/vendor/products", q),
  vendorCreateProduct: (b: ProductInput) => post<ProductOut>("/vendor/products", b),
  vendorUpdateProduct: (id: number, b: Partial<ProductInput>) => patch<ProductOut>(`/vendor/products/${id}`, b),
  vendorDeleteProduct: (id: number) => del<void>(`/vendor/products/${id}`),
  vendorSetStock: (id: number, stock: number) => put<ProductOut>(`/vendor/products/${id}/inventory`, { stock }),
  vendorOrders: (q: Query) => get<Page<VendorOrderListItem>>("/vendor/orders", q),
  vendorSetOrderStatus: (id: number, status: string) =>
    patch<VendorOrderOut>(`/vendor/orders/${id}/status`, { status }),
  vendorSummary: () => get<VendorSummary>("/vendor/summary"),

  // admin
  adminVendors: (q: Query) => get<Page<VendorOut>>("/admin/vendors", q),
  adminApproveVendor: (id: number) => post<VendorOut>(`/admin/vendors/${id}/approve`),
  adminRejectVendor: (id: number, reason: string) => post<VendorOut>(`/admin/vendors/${id}/reject`, { reason }),
  adminCategories: () => get<CategoryOut[]>("/admin/categories"),
  adminCreateCategory: (b: { name: string; parent_id?: number | null; commission_rate: string }) =>
    post<CategoryOut>("/admin/categories", b),
  adminUpdateCategory: (id: number, b: { name?: string; commission_rate?: string }) =>
    patch<CategoryOut>(`/admin/categories/${id}`, b),
  adminDeleteCategory: (id: number) => del<void>(`/admin/categories/${id}`),
  adminProducts: (q: Query) => get<Page<ProductOut>>("/admin/products", q),
  adminSetProductActive: (id: number, is_active: boolean) => patch<ProductOut>(`/admin/products/${id}`, { is_active }),
  adminDeleteProduct: (id: number) => del<void>(`/admin/products/${id}`),
  adminOrders: (q: Query) => get<Page<AdminOrder>>("/admin/orders", q),
  adminSettlements: () => get<Settlement[]>("/admin/settlements"),
  adminMarkPaid: (vendorId: number) =>
    post<{ settled_count: number; amount: string }>(`/admin/settlements/${vendorId}/mark-paid`),
  adminScrapeRuns: (q: Query) => get<Page<ScrapeRun>>("/admin/scrape-runs", q),
  adminRunScrape: () => post<{ started: boolean }>("/admin/scrape-runs"),

  // compare
  platforms: () => get<Platform[]>("/compare/platforms"),
  pincodes: () => get<{ default: string; pincodes: string[] }>("/compare/pincodes"),
  compareSearch: (q: Query) => get<CompareSearchOut>("/compare/search", q),
  compareProduct: (id: number, pincode?: string) =>
    get<CompareResult & { history: { platform: string; price: string; scraped_at: string }[] }>(
      `/compare/products/${id}`,
      { pincode },
    ),
};
