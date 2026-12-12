import { Page } from "@playwright/test";
import {
  test,
  expect,
  API,
  DEMO,
  uid,
  apiLogin,
  registerVendor,
  registerCustomer,
  createProduct,
  addToCart,
  checkout,
  loginAs,
  adminApproveVendor,
  authHeader,
} from "./helpers";

const row = (page: Page, name: string) => page.locator("tbody tr", { hasText: name });
const dialog = (page: Page) => page.getByRole("dialog");

test.describe("Vendor onboarding", () => {
  test("register as vendor -> pending notice; dashboard blocks product management; approval unlocks tabs", async ({ page, request }) => {
    const id = uid();
    const email = `vend+${id}@test.local`;
    const business = `E2E Pending ${id}`;
    await page.goto("/vendor/register");
    await page.getByRole("button", { name: "Register as vendor" }).click();
    await expect(page.getByText("Business name is required")).toBeVisible();
    await page.getByLabel("Your name").fill("Pending Vendor");
    await page.getByLabel("Business name").fill(business);
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill("Vendor@123");
    await page.getByRole("button", { name: "Register as vendor" }).click();
    await expect(page.getByRole("heading", { name: "Pending approval" })).toBeVisible();

    await page.getByRole("link", { name: "Go to vendor dashboard" }).click();
    await expect(page).toHaveURL(/\/vendor$/);
    await expect(page.getByText("pending approval by an admin")).toBeVisible();
    await expect(page.getByRole("tab")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "+ New product" })).toHaveCount(0);

    // API also blocks product management while pending
    const s = await apiLogin(request, email, "Vendor@123");
    const res = await request.get(`${API}/vendor/products`, { headers: authHeader(s.token) });
    expect(res.status()).toBe(403);

    const me = await (await request.get(`${API}/vendor/me`, { headers: authHeader(s.token) })).json();
    await adminApproveVendor(request, me.id);
    await page.reload();
    await expect(page.getByRole("heading", { name: "Vendor dashboard" })).toBeVisible();
    for (const t of ["Overview", "Products", "Orders"]) await expect(page.getByRole("tab", { name: t })).toBeVisible();
    await expect(page.getByText("Gross sales")).toBeVisible();
  });

  test("seeded pending vendor sees the pending notice", async ({ page, request }) => {
    const s = await apiLogin(request, DEMO.greenbasket.email, DEMO.greenbasket.password);
    await loginAs(page, s, "/vendor");
    await expect(page.getByText("pending approval by an admin")).toBeVisible();
  });
});

test.describe("Vendor products", () => {
  test("create with validation, inline stock, edit, toggle active, delete with confirm", async ({ page, request }) => {
    const v = await registerVendor(request);
    await loginAs(page, v, "/vendor");
    await page.getByRole("tab", { name: "Products" }).click();
    await expect(page.getByText("No products yet")).toBeVisible();

    await page.getByRole("button", { name: "+ New product" }).click();
    const d = dialog(page);
    await expect(d).toBeVisible();
    await d.getByRole("button", { name: "Create product" }).click();
    await expect(d.getByText("Name is required")).toBeVisible();
    await expect(d.getByText("Choose a category")).toBeVisible();
    await expect(d.getByText("Enter a price above 0")).toBeVisible();
    await expect(d.getByText("Enter an MRP above 0")).toBeVisible();

    const name = `E2E Ghee ${uid()}`;
    await d.getByLabel("Name *").fill(name);
    await d.getByLabel("Category *").selectOption({ index: 1 });
    await d.getByLabel("Price (₹) *").fill("120");
    await d.getByLabel("MRP (₹) *").fill("100");
    await d.getByLabel("Stock *").fill("8");
    await d.getByRole("button", { name: "Create product" }).click();
    await expect(d.getByText("Price cannot be higher than MRP")).toBeVisible();

    await d.getByLabel("Stock *").fill("-1");
    await d.getByLabel("MRP (₹) *").fill("150");
    await d.getByRole("button", { name: "Create product" }).click();
    await expect(d.getByText("Stock must be a whole number, 0 or more")).toBeVisible();
    await d.getByLabel("Stock *").fill("8");
    await d.getByRole("button", { name: "Create product" }).click();
    await expect(d).toHaveCount(0);
    await expect(page.getByText("Product saved")).toBeVisible();
    const r = row(page, name);
    await expect(r).toContainText("₹120");

    // inline stock update
    const stock = r.getByRole("spinbutton", { name: `Stock for ${name}` });
    await expect(stock).toHaveValue("8");
    await stock.fill("3");
    await r.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Stock updated")).toBeVisible();
    await expect(r.getByText("Low")).toBeVisible();
    await expect(r.getByRole("button", { name: "Save" })).toHaveCount(0);

    // edit
    await r.getByRole("button", { name: "Edit" }).click();
    await expect(dialog(page).getByLabel("Name *")).toHaveValue(name);
    await expect(dialog(page).getByLabel("Stock *")).toHaveCount(0);
    await dialog(page).getByLabel("Price (₹) *").fill("110");
    await dialog(page).getByRole("button", { name: "Save changes" }).click();
    await expect(dialog(page)).toHaveCount(0);
    await expect(r).toContainText("₹110");

    // product visible in shop, then toggle inactive -> hidden
    const prod = (await (await request.get(`${API}/vendor/products?q=${encodeURIComponent(name)}`, { headers: authHeader(v.token) })).json()).items[0];
    expect((await request.get(`${API}/products/${prod.slug}`)).status()).toBe(200);
    const toggle = r.getByRole("switch", { name: `Active: ${name}` });
    await expect(toggle).toBeChecked();
    await toggle.locator("xpath=..").click();
    await expect(toggle).not.toBeChecked();
    await expect.poll(async () => (await request.get(`${API}/products/${prod.slug}`)).status()).toBe(404);
    await toggle.locator("xpath=..").click();
    await expect(toggle).toBeChecked();

    // delete: cancel first, then confirm
    await r.getByRole("button", { name: "Delete" }).click();
    await expect(dialog(page)).toContainText(name);
    await dialog(page).getByRole("button", { name: "Cancel" }).click();
    await expect(r).toBeVisible();
    await r.getByRole("button", { name: "Delete" }).click();
    await dialog(page).getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText("Product deleted")).toBeVisible();
    await expect(row(page, name)).toHaveCount(0);
  });
});

test.describe("Vendor orders", () => {
  test("only valid next statuses; accepted -> shipped -> delivered reflects for customer; other vendor can't see it", async ({ page, request }) => {
    const v = await registerVendor(request);
    const other = await registerVendor(request);
    const p = await createProduct(request, v, { stock: 5 });
    const c = await registerCustomer(request);
    await addToCart(request, c, p.id, 2);
    const order = await checkout(request, c);
    const vo = order.vendor_orders[0];

    await loginAs(page, v, "/vendor");
    await page.getByRole("tab", { name: "Orders" }).click();
    const sel = page.getByRole("combobox", { name: `Update status of order ${order.id}` });
    const card = page.locator("div.rounded-xl", { hasText: `Order #${order.id}` });
    await expect(card).toContainText("pending");
    await expect(card).toContainText(`${p.name} × 2`);

    const options = async () => (await sel.locator("option").allInnerTexts()).filter((o) => o !== "Update status…");
    expect(await options()).toEqual(["accepted", "cancelled"]);
    await sel.selectOption("accepted");
    await expect(page.getByText(`Order #${order.id} marked accepted`)).toBeVisible();
    await expect.poll(options).toEqual(["shipped", "cancelled"]);
    await sel.selectOption("shipped");
    await expect.poll(options).toEqual(["delivered"]);

    // customer sees shipped / partially shipped
    const page2 = await page.context().browser()!.newPage();
    await loginAs(page2, c, `/orders/${order.id}`);
    await expect(page2.getByRole("heading", { name: `Order #${order.id}` })).toBeVisible();
    await expect(page2.locator("div.rounded-xl", { hasText: `Sold by ${v.business}` }).getByText("shipped", { exact: true }).first()).toBeVisible();

    await sel.selectOption("delivered");
    await expect(card.getByText("No further actions")).toBeVisible();
    await expect(card.getByText("delivered", { exact: true })).toBeVisible();

    await page2.reload();
    await expect(page2.locator("div.rounded-xl", { hasText: `Sold by ${v.business}` }).getByText("delivered", { exact: true }).first()).toBeVisible();
    await expect(page2.getByText("completed", { exact: true }).first()).toBeVisible();
    await page2.close();

    // invalid transition via API is refused
    const bad = await request.patch(`${API}/vendor/orders/${vo.id}/status`, { headers: authHeader(v.token), data: { status: "pending" } });
    expect([409, 422]).toContain(bad.status());

    // other vendor cannot see or touch it
    const res = await request.patch(`${API}/vendor/orders/${vo.id}/status`, { headers: authHeader(other.token), data: { status: "cancelled" } });
    expect(res.status()).toBe(404);
    await page.getByRole("button", { name: "Logout" }).click();
    await loginAs(page, other, "/vendor");
    await page.getByRole("tab", { name: "Orders" }).click();
    await expect(page.getByText("No orders", { exact: true })).toBeVisible();
    await expect(page.getByText(new RegExp(`Order #${order.id}(?!\\d)`))).toHaveCount(0);
  });

  test("status filter and overview summary", async ({ page, request }) => {
    const v = await registerVendor(request);
    const p = await createProduct(request, v, { stock: 5, price: "100.00", mrp: "120.00" });
    const c = await registerCustomer(request);
    await addToCart(request, c, p.id, 1);
    const order = await checkout(request, c);
    await loginAs(page, v, "/vendor");
    const tile = (label: string) => page.locator("div.rounded-xl", { has: page.locator("p", { hasText: new RegExp(`^${label}$`) }) });
    await expect(tile("Orders")).toContainText("1");
    await expect(tile("Gross sales")).toContainText("₹100");
    await expect(tile("Products")).toContainText("1");
    await page.getByRole("tab", { name: "Orders" }).click();
    await expect(page.getByText(`Order #${order.id}`)).toBeVisible();
    await page.getByRole("combobox", { name: "Filter by status" }).selectOption("delivered");
    await expect(page.getByText("No orders", { exact: true })).toBeVisible();
    await page.getByRole("combobox", { name: "Filter by status" }).selectOption("pending");
    await expect(page.getByText(`Order #${order.id}`)).toBeVisible();
  });
});
