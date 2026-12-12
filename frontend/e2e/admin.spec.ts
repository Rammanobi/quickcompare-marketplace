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
  setSubOrderStatus,
  loginAs,
  adminToken,
  authHeader,
  Session,
} from "./helpers";

const row = (page: Page, text: string) => page.locator("tbody tr", { hasText: text });
const dialog = (page: Page) => page.getByRole("dialog");

let admin: Session;
test.beforeEach(async ({ request }) => {
  admin = await apiLogin(request, DEMO.admin.email, DEMO.admin.password);
});

async function openTab(page: Page, name: string) {
  await loginAs(page, admin, "/admin");
  await expect(page.getByRole("heading", { name: "Admin" })).toBeVisible();
  await page.getByRole("tab", { name }).click();
  await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
}

test.describe("Admin vendors", () => {
  test("filter pending; reject with empty reason is blocked, with a reason works; approve", async ({ page, request }) => {
    const toReject = await registerVendor(request, false);
    const toApprove = await registerVendor(request, false);
    await openTab(page, "Vendors");
    await page.getByRole("combobox", { name: "Filter by status" }).selectOption("pending");
    await expect(row(page, toReject.business)).toBeVisible();
    await expect(row(page, toApprove.business)).toBeVisible();
    const statuses = await page.locator("tbody tr td:nth-child(5)").allInnerTexts();
    for (const s of statuses) expect(s.trim()).toBe("pending");

    await row(page, toReject.business).getByRole("button", { name: "Reject" }).click();
    const d = dialog(page);
    await expect(d).toBeVisible();
    const confirm = d.getByRole("button", { name: "Reject vendor" });
    await expect(confirm).toBeDisabled();
    await d.getByLabel("Reason (shown to the vendor)").fill("  ");
    await expect(confirm).toBeDisabled();
    await d.getByLabel("Reason (shown to the vendor)").fill("ab");
    await expect(d.getByText("At least 3 characters")).toBeVisible();
    await expect(confirm).toBeDisabled();
    await d.getByLabel("Reason (shown to the vendor)").fill("GSTIN missing");
    await confirm.click();
    await expect(page.getByText(`${toReject.business} rejected`)).toBeVisible();
    await expect(row(page, toReject.business)).toHaveCount(0);

    await row(page, toApprove.business).getByRole("button", { name: "Approve" }).click();
    await expect(page.getByText(`${toApprove.business} approved`)).toBeVisible();
    await expect(row(page, toApprove.business)).toHaveCount(0);

    await page.getByRole("combobox", { name: "Filter by status" }).selectOption("rejected");
    await expect(row(page, toReject.business)).toContainText("GSTIN missing");

    // rejected vendor sees the reason
    await loginAs(page, toReject, "/vendor");
    await expect(page.getByText("Your vendor application was rejected.")).toBeVisible();
    await expect(page.getByText("GSTIN missing")).toBeVisible();
  });
});

test.describe("Admin categories", () => {
  test("create, invalid commission, edit, delete; delete-in-use shows API error", async ({ page }) => {
    const name = `E2E Cat ${uid()}`;
    await openTab(page, "Categories");
    await page.getByRole("button", { name: "+ New category" }).click();
    const d = dialog(page);
    await d.getByRole("button", { name: "Save" }).click();
    await expect(d.getByText("Name is required")).toBeVisible();
    await d.getByLabel("Name").fill(name);
    await d.getByLabel("Commission rate (%)").fill("-5");
    await d.getByRole("button", { name: "Save" }).click();
    await expect(d.getByText(/commission rate between 0 and 50/)).toBeVisible();
    await d.getByLabel("Commission rate (%)").fill("75");
    await d.getByRole("button", { name: "Save" }).click();
    await expect(d.getByText(/commission rate between 0 and 50/)).toBeVisible();
    await d.getByLabel("Commission rate (%)").fill("7.5");
    await d.getByRole("button", { name: "Save" }).click();
    await expect(d).toHaveCount(0);
    await expect(page.getByText("Category saved")).toBeVisible();
    await expect(row(page, name)).toContainText("7.50");

    await row(page, name).getByRole("button", { name: "Edit" }).click();
    await expect(dialog(page).getByLabel("Name")).toHaveValue(name);
    await dialog(page).getByLabel("Commission rate (%)").fill("12");
    await dialog(page).getByRole("button", { name: "Save" }).click();
    await expect(row(page, name)).toContainText("12.00");

    await row(page, name).getByRole("button", { name: "Delete" }).click();
    await dialog(page).getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText("Category deleted")).toBeVisible();
    await expect(row(page, name)).toHaveCount(0);

    // in use (seeded Staples has products)
    await row(page, "staples").getByRole("button", { name: "Delete" }).click();
    await dialog(page).getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText("Category still has products")).toBeVisible();
    await expect(row(page, "staples")).toBeVisible();
  });

  test("API rejects an out-of-range commission with a field error", async ({ request }) => {
    const res = await request.post(`${API}/admin/categories`, {
      headers: authHeader(admin.token),
      data: { name: `E2E Bad ${uid()}`, commission_rate: "150" },
    });
    expect(res.status()).toBe(422);
    const body = await res.json();
    expect(body.error.details[0].field).toBe("commission_rate");
  });
});

test.describe("Admin products", () => {
  test("deactivate -> disappears from /shop; reactivate -> back", async ({ page, request }) => {
    const v = await registerVendor(request);
    const name = `E2E Hide ${uid()}`;
    await createProduct(request, v, { name });

    await page.goto("/shop");
    await page.getByRole("searchbox", { name: "Search products" }).fill(name);
    await expect(page.getByRole("link", { name, exact: true }).last()).toBeVisible();

    await openTab(page, "Products");
    await page.getByRole("searchbox", { name: "Search products" }).fill(name);
    await expect(page.locator("tbody tr")).toHaveCount(1);
    const toggle = row(page, name).getByRole("switch", { name: `Active: ${name}` });
    await expect(toggle).toBeChecked();
    await toggle.locator("xpath=..").click();
    await expect(toggle).not.toBeChecked();

    await page.goto("/shop");
    await page.getByRole("searchbox", { name: "Search products" }).fill(name);
    await expect(page.getByText("No products found")).toBeVisible();

    const t = await adminToken(request);
    const list = await (await request.get(`${API}/admin/products?q=${encodeURIComponent(name)}`, { headers: authHeader(t) })).json();
    await request.patch(`${API}/admin/products/${list.items[0].id}`, { headers: authHeader(t), data: { is_active: true } });
    await page.reload();
    await page.getByRole("searchbox", { name: "Search products" }).fill(name);
    await expect(page.getByRole("link", { name, exact: true }).last()).toBeVisible();
  });
});

test.describe("Admin orders and settlements", () => {
  test("orders tab lists a new order; settlements: delivered -> payout due -> Mark paid -> 0", async ({ page, request }) => {
    const v = await registerVendor(request);
    const p = await createProduct(request, v, { price: "100.00", mrp: "120.00", stock: 10 });
    const c = await registerCustomer(request);
    await addToCart(request, c, p.id, 1);
    const order = await checkout(request, c);

    await openTab(page, "Orders");
    const card = page.locator("div.rounded-xl", { hasText: `Order #${order.id}` });
    await expect(card).toBeVisible();
    await expect(card).toContainText(c.email);
    await expect(card).toContainText(v.business);
    await expect(card).toContainText("placed");

    // not delivered yet: not due
    await page.getByRole("tab", { name: "Settlements" }).click();
    await expect(page.locator("table, main [role=alert], main p").first()).toBeVisible();
    await expect(row(page, v.business)).toHaveCount(0);

    const vo = order.vendor_orders[0].id;
    for (const s of ["accepted", "shipped", "delivered"]) await setSubOrderStatus(request, v, vo, s);

    await page.getByRole("tab", { name: "Orders" }).click();
    await page.getByRole("tab", { name: "Settlements" }).click();
    const r = row(page, v.business);
    await expect(r).toBeVisible();
    const due = r.locator("td").nth(5);
    await expect(due).not.toHaveText("₹0");
    const markPaid = r.getByRole("button", { name: "Mark paid" });
    await expect(markPaid).toBeEnabled();
    await markPaid.click();
    await expect(page.getByText(new RegExp(`Settled 1 order\\(s\\) for ${v.business}`))).toBeVisible();
    await expect(due).toHaveText("₹0");
    await expect(r.locator("td").nth(6)).not.toHaveText("₹0");
    await expect(markPaid).toBeDisabled();
  });
});

test.describe("Admin data health", () => {
  test("scrape runs are listed and Run refresh now works", async ({ page }) => {
    await openTab(page, "Data health");
    await expect(page.locator("tbody tr").first()).toBeVisible();
    for (const h of ["Platform", "Status", "Started"]) await expect(page.getByRole("columnheader", { name: h })).toBeVisible();
    const resp = page.waitForResponse((r) => r.url().endsWith("/admin/scrape-runs") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Run refresh now" }).click();
    expect((await resp).status()).toBe(202);
    await expect(page.getByText("Refresh started")).toBeVisible();
    await page.getByRole("button", { name: "Reload" }).click();
    await expect(page.locator("tbody tr").first()).toBeVisible();
  });
});
