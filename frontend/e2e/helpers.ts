import { test as base, expect, APIRequestContext, Page } from "@playwright/test";

export const API = "http://localhost:8000/api/v1";

export const DEMO = {
  admin: { email: "admin@demo.local", password: "Admin@123" },
  customer: { email: "customer@demo.local", password: "Customer@123" },
  freshmart: { email: "freshmart@demo.local", password: "Vendor@123" },
  dailyneeds: { email: "dailyneeds@demo.local", password: "Vendor@123" },
  greenbasket: { email: "greenbasket@demo.local", password: "Vendor@123" },
};

let seq = 0;
export function uid(): string {
  seq += 1;
  return `${Date.now()}${seq}${Math.floor(Math.random() * 1000)}`;
}
export const uniqueEmail = (prefix = "e2e") => `${prefix}+${uid()}@test.local`;

export interface Session {
  token: string;
  user: { id: number; email: string; full_name: string; role: string };
  email: string;
  password: string;
}

async function ok<T>(res: import("@playwright/test").APIResponse, what: string): Promise<T> {
  if (!res.ok()) throw new Error(`${what} failed: ${res.status()} ${await res.text()}`);
  return (res.status() === 204 ? undefined : await res.json()) as T;
}
const auth = (t: string) => ({ Authorization: `Bearer ${t}` });

export async function apiLogin(request: APIRequestContext, email: string, password: string): Promise<Session> {
  const r = await ok<{ access_token: string; user: Session["user"] }>(
    await request.post(`${API}/auth/login`, { data: { email, password } }),
    "login",
  );
  return { token: r.access_token, user: r.user, email, password };
}

export async function registerCustomer(request: APIRequestContext, name = "E2E Customer"): Promise<Session> {
  const email = uniqueEmail("cust");
  const password = "Passw0rd!";
  const r = await ok<{ access_token: string; user: Session["user"] }>(
    await request.post(`${API}/auth/register`, { data: { email, password, full_name: name } }),
    "register",
  );
  return { token: r.access_token, user: r.user, email, password };
}

export interface VendorSession extends Session {
  vendorId: number;
  business: string;
}

export async function registerVendor(request: APIRequestContext, approve = true): Promise<VendorSession> {
  const id = uid();
  const email = `vend+${id}@test.local`;
  const password = "Vendor@123";
  const business = `E2E Shop ${id}`;
  const r = await ok<{ access_token: string; user: Session["user"] }>(
    await request.post(`${API}/auth/register-vendor`, {
      data: { email, password, full_name: "E2E Vendor", business_name: business },
    }),
    "register-vendor",
  );
  const me = await ok<{ id: number }>(await request.get(`${API}/vendor/me`, { headers: auth(r.access_token) }), "vendor/me");
  if (approve) await adminApproveVendor(request, me.id);
  return { token: r.access_token, user: r.user, email, password, vendorId: me.id, business };
}

export async function adminToken(request: APIRequestContext) {
  return (await apiLogin(request, DEMO.admin.email, DEMO.admin.password)).token;
}

export async function adminApproveVendor(request: APIRequestContext, vendorId: number) {
  const t = await adminToken(request);
  await ok(await request.post(`${API}/admin/vendors/${vendorId}/approve`, { headers: auth(t) }), "approve");
}
export async function adminRejectVendor(request: APIRequestContext, vendorId: number, reason = "e2e cleanup") {
  const t = await adminToken(request);
  await ok(await request.post(`${API}/admin/vendors/${vendorId}/reject`, { headers: auth(t), data: { reason } }), "reject");
}

export async function categories(request: APIRequestContext): Promise<{ id: number; name: string; slug: string }[]> {
  return ok(await request.get(`${API}/categories`), "categories");
}

export interface Product {
  id: number;
  name: string;
  slug: string;
  price: string;
  stock: number;
}

export async function createProduct(
  request: APIRequestContext,
  vendor: { token: string },
  over: Partial<{ name: string; price: string; mrp: string; stock: number; category_id: number }> = {},
): Promise<Product> {
  const cats = await categories(request);
  const body = {
    name: over.name ?? `E2E Product ${uid()}`,
    category_id: over.category_id ?? cats[0].id,
    price: over.price ?? "40.00",
    mrp: over.mrp ?? "50.00",
    stock: over.stock ?? 20,
    brand: "E2E",
    unit_label: "1 pc",
  };
  return ok(await request.post(`${API}/vendor/products`, { headers: auth(vendor.token), data: body }), "create product");
}

export async function addToCart(request: APIRequestContext, s: { token: string }, productId: number, qty = 1) {
  return ok<{ items: { id: number }[]; item_count: number }>(
    await request.post(`${API}/cart/items`, { headers: auth(s.token), data: { product_id: productId, qty } }),
    "add to cart",
  );
}

export async function checkout(request: APIRequestContext, s: { token: string }, address = "221B Baker Street, Bengaluru 560001") {
  return ok<{ id: number; vendor_orders: { id: number; vendor: { id: number } }[] }>(
    await request.post(`${API}/checkout`, { headers: auth(s.token), data: { shipping_address: address, payment_method: "mock" } }),
    "checkout",
  );
}

export async function setSubOrderStatus(request: APIRequestContext, vendor: { token: string }, voId: number, status: string) {
  return ok(
    await request.patch(`${API}/vendor/orders/${voId}/status`, { headers: auth(vendor.token), data: { status } }),
    `status ${status}`,
  );
}

export { auth as authHeader };

/** Logs a page in by writing the same localStorage keys the app's AuthProvider uses. */
export async function loginAs(page: Page, s: Session, path = "/") {
  await page.goto("/login");
  await page.evaluate(
    ({ token, user }) => {
      localStorage.setItem("qc_token", token);
      localStorage.setItem("qc_user", JSON.stringify(user));
    },
    { token: s.token, user: s.user },
  );
  await page.goto(path);
}

/** `test` whose page fails the test on any uncaught page error (window "pageerror"). */
export const test = base.extend({
  page: async ({ page }, provide, testInfo) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await provide(page);
    if (testInfo.status === testInfo.expectedStatus) {
      expect(errors, "uncaught page errors").toEqual([]);
    }
  },
});
export { expect };
