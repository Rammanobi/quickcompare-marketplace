import { Page } from "@playwright/test";
import { test, expect, DEMO, apiLogin, registerCustomer, registerVendor, createProduct, addToCart, checkout, loginAs } from "./helpers";

const fail500 = (page: Page, pattern: string | RegExp) =>
  page.route(pattern, (route) =>
    route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ error: { code: "INTERNAL", message: "Simulated server error", details: null } }),
    }),
  );
const errorBox = (page: Page) => page.locator("main [role=alert]");

test.describe("No uncaught errors on any page", () => {
  test("public pages", async ({ page, request }) => {
    const v = await registerVendor(request);
    const p = await createProduct(request, v);
    for (const path of ["/", "/shop", `/shop/${p.slug}`, "/shop/missing-e2e", "/login", "/register", "/vendor/register"]) {
      await page.goto(path);
      await expect(page.locator("main")).not.toBeEmpty();
      await page.waitForLoadState("networkidle");
    }
  });

  test("customer pages", async ({ page, request }) => {
    const c = await registerCustomer(request);
    const v = await registerVendor(request);
    const p = await createProduct(request, v);
    await addToCart(request, c, p.id, 1);
    const o = await checkout(request, c);
    await addToCart(request, c, p.id, 1);
    for (const path of ["/cart", "/checkout", "/orders", `/orders/${o.id}`]) {
      await loginAs(page, c, path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForLoadState("networkidle");
    }
  });

  test("vendor and admin pages, every tab", async ({ page, request }) => {
    const v = await apiLogin(request, DEMO.freshmart.email, DEMO.freshmart.password);
    await loginAs(page, v, "/vendor");
    for (const t of ["Overview", "Products", "Orders"]) {
      await page.getByRole("tab", { name: t }).click();
      await page.waitForLoadState("networkidle");
    }
    const a = await apiLogin(request, DEMO.admin.email, DEMO.admin.password);
    await loginAs(page, a, "/admin");
    for (const t of ["Vendors", "Categories", "Products", "Orders", "Settlements", "Data health"]) {
      await page.getByRole("tab", { name: t }).click();
      await page.waitForLoadState("networkidle");
    }
  });
});

test.describe("API 500 does not crash pages", () => {
  test("compare: search fails -> error with retry", async ({ page }) => {
    await fail500(page, "**/api/v1/compare/search**");
    await page.goto("/");
    await expect(errorBox(page)).toContainText("Simulated server error");
    await page.unroute("**/api/v1/compare/search**");
    await errorBox(page).getByRole("button", { name: "Retry" }).click();
    await expect(page.getByText(/products? for “milk”/)).toBeVisible();
  });

  test("compare: pincode/platform metadata fails -> search still works", async ({ page }) => {
    await fail500(page, /\/compare\/(pincodes|platforms)$/);
    await page.goto("/");
    await expect(page.getByText(/products? for “milk”/)).toBeVisible();
  });

  test("shop listing fails -> error with retry", async ({ page }) => {
    await fail500(page, /\/api\/v1\/products\?/);
    await page.goto("/shop");
    await expect(errorBox(page)).toContainText("Simulated server error");
    await page.unroute(/\/api\/v1\/products\?/);
    await errorBox(page).getByRole("button", { name: "Retry" }).click();
    await expect(page.getByText(/^\d+ products?$/)).toBeVisible();
  });

  test("product detail fails -> error", async ({ page }) => {
    await fail500(page, /\/api\/v1\/products\/[^?]+$/);
    await page.goto("/shop/anything");
    await expect(errorBox(page)).toContainText("Simulated server error");
  });

  test("cart fails -> error with retry, not an endless spinner", async ({ page, request }) => {
    const c = await registerCustomer(request);
    await fail500(page, /\/api\/v1\/cart$/);
    await loginAs(page, c, "/cart");
    await expect(errorBox(page)).toContainText("Simulated server error");
    await page.unroute(/\/api\/v1\/cart$/);
    await errorBox(page).getByRole("button", { name: "Retry" }).click();
    await expect(page.getByText("Your cart is empty")).toBeVisible();
  });

  test("checkout POST fails -> error shown, cart kept", async ({ page, request }) => {
    const c = await registerCustomer(request);
    const v = await registerVendor(request);
    const p = await createProduct(request, v);
    await addToCart(request, c, p.id, 1);
    await fail500(page, /\/api\/v1\/checkout$/);
    await loginAs(page, c, "/checkout");
    await page.getByLabel("Shipping address").fill("10 Brigade Road, Bengaluru");
    await page.getByRole("button", { name: "Place order" }).click();
    await expect(errorBox(page)).toContainText("Simulated server error");
    await expect(page.getByText(`${p.name} × 1`)).toBeVisible();
  });

  test("orders list and detail fail -> error", async ({ page, request }) => {
    const c = await registerCustomer(request);
    await fail500(page, /\/api\/v1\/orders/);
    await loginAs(page, c, "/orders");
    await expect(errorBox(page)).toContainText("Simulated server error");
    await page.goto("/orders/1");
    await expect(errorBox(page)).toContainText("Simulated server error");
  });

  test("vendor dashboard: vendor/me fails -> error", async ({ page, request }) => {
    const v = await apiLogin(request, DEMO.freshmart.email, DEMO.freshmart.password);
    await fail500(page, /\/api\/v1\/vendor\/me$/);
    await loginAs(page, v, "/vendor");
    await expect(errorBox(page)).toContainText("Simulated server error");
  });

  test("vendor tabs: summary/products/orders fail -> errors", async ({ page, request }) => {
    const v = await apiLogin(request, DEMO.freshmart.email, DEMO.freshmart.password);
    await fail500(page, /\/api\/v1\/vendor\/(summary|products|orders)/);
    await loginAs(page, v, "/vendor");
    await expect(errorBox(page)).toContainText("Simulated server error");
    for (const t of ["Products", "Orders"]) {
      await page.getByRole("tab", { name: t }).click();
      await expect(errorBox(page)).toContainText("Simulated server error");
    }
  });

  test("admin tabs fail -> errors", async ({ page, request }) => {
    const a = await apiLogin(request, DEMO.admin.email, DEMO.admin.password);
    await fail500(page, /\/api\/v1\/admin\//);
    await loginAs(page, a, "/admin");
    for (const t of ["Vendors", "Categories", "Products", "Orders", "Settlements", "Data health"]) {
      await page.getByRole("tab", { name: t }).click();
      await expect(errorBox(page)).toContainText("Simulated server error");
    }
  });

  test("network failure on login shows a friendly message", async ({ page }) => {
    await page.route(/\/api\/v1\/auth\/login$/, (r) => r.abort("connectionrefused"));
    await page.goto("/login");
    await page.getByLabel("Email").fill(DEMO.customer.email);
    await page.getByLabel("Password").fill(DEMO.customer.password);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(errorBox(page)).toContainText("Could not reach the server");
  });
});
