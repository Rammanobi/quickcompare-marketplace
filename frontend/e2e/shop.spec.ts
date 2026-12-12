import { Page } from "@playwright/test";
import { test, expect, API, registerVendor, createProduct, categories } from "./helpers";

const cards = (page: Page) => page.locator("main .grid > div.rounded-xl");
const prices = async (page: Page) =>
  (await cards(page).locator("span.text-lg.font-bold").allInnerTexts()).map((t) => Number(t.replace(/[^\d.]/g, "")));
const totalLine = (page: Page) => page.getByText(/^\d+ products?$/);

test.describe("Shop listing", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/shop");
    await expect(totalLine(page)).toBeVisible();
  });

  test("lists products with vendor and price", async ({ page }) => {
    expect(await cards(page).count()).toBeGreaterThan(0);
    await expect(cards(page).first()).toContainText("Sold by");
    await expect(cards(page).first()).toContainText("₹");
  });

  test("search filters by name", async ({ page }) => {
    await page.getByRole("searchbox", { name: "Search products" }).fill("salt");
    await expect(async () => {
      const names = await cards(page).locator("a.font-medium").allInnerTexts();
      expect(names.length).toBeGreaterThan(0);
      for (const n of names) expect(n.toLowerCase()).toContain("salt");
    }).toPass();
  });

  test("search with no match shows empty state", async ({ page }) => {
    await page.getByRole("searchbox", { name: "Search products" }).fill("zzqx-nothing-here");
    await expect(page.getByText("No products found")).toBeVisible();
  });

  test("category filter", async ({ page, request }) => {
    const cats = await categories(request);
    const dairy = cats.find((c) => c.slug === "dairy") ?? cats[0];
    const resp = page.waitForResponse((r) => r.url().includes(`/products?`) && r.url().includes(`category=${dairy.slug}`));
    await page.getByRole("combobox", { name: "Category" }).selectOption(dairy.slug);
    const body = await (await resp).json();
    await expect(totalLine(page)).toHaveText(new RegExp(`^${body.total} products?$`));
    for (const p of body.items) expect(p.category.slug).toBe(dairy.slug);
  });

  test("price range filters and min > max shows a message", async ({ page }) => {
    await page.getByRole("spinbutton", { name: "Min price" }).fill("30");
    await page.getByRole("spinbutton", { name: "Max price" }).fill("100");
    await expect(async () => {
      const p = await prices(page);
      expect(p.length).toBeGreaterThan(0);
      for (const v of p) {
        expect(v).toBeGreaterThanOrEqual(30);
        expect(v).toBeLessThanOrEqual(100);
      }
    }).toPass();
    await page.getByRole("spinbutton", { name: "Min price" }).fill("500");
    await page.getByRole("spinbutton", { name: "Max price" }).fill("10");
    await expect(page.locator("main [role=alert]")).toHaveText(/Min price can't be more than max price/);
    await page.getByRole("spinbutton", { name: "Max price" }).fill("");
    await expect(page.locator("main [role=alert]")).toHaveCount(0);
  });

  test("in-stock toggle hides out-of-stock products", async ({ page, request }) => {
    const v = await registerVendor(request);
    const name = `E2E Zero Stock ${Date.now()}`;
    await createProduct(request, v, { name, stock: 0 });
    await page.getByRole("searchbox", { name: "Search products" }).fill(name);
    await expect(cards(page)).toHaveCount(1);
    await expect(cards(page).first().getByRole("button", { name: "Out of stock" })).toBeDisabled();
    await page.getByText("In stock only").click();
    await expect(page.getByText("No products found")).toBeVisible();
  });

  test("sort by price ascending and descending", async ({ page }) => {
    const sort = page.getByRole("combobox", { name: "Sort" });
    await sort.selectOption("price_asc");
    await expect(async () => {
      const p = await prices(page);
      expect(p.length).toBeGreaterThan(1);
      expect(p).toEqual([...p].sort((a, b) => a - b));
    }).toPass();
    await sort.selectOption("price_desc");
    await expect(async () => {
      const p = await prices(page);
      expect(p).toEqual([...p].sort((a, b) => b - a));
    }).toPass();
  });

  test("pagination moves between pages", async ({ page, request }) => {
    const r = await (await request.get(`${API}/products?page_size=12`)).json();
    if (r.total <= 12) {
      // make sure there are more than 12 products so pagination appears
      const v = await registerVendor(request);
      for (let i = 0; i < 13 - r.total; i++) await createProduct(request, v);
      await page.reload();
    }
    await expect(page.getByText(/Page 1 of \d+/)).toBeVisible();
    const first = await cards(page).locator("a.font-medium").allInnerTexts();
    await expect(page.getByRole("button", { name: "Previous", exact: true })).toBeDisabled();
    await page.getByRole("button", { name: "Next", exact: true }).click();
    await expect(page.getByText(/Page 2 of \d+/)).toBeVisible();
    const second = await cards(page).locator("a.font-medium").allInnerTexts();
    expect(second.length).toBeGreaterThan(0);
    expect(second).not.toEqual(first);
    await page.getByRole("button", { name: "Previous", exact: true }).click();
    await expect(page.getByText(/Page 1 of \d+/)).toBeVisible();
  });

  test("add to cart while logged out redirects to login", async ({ page }) => {
    await cards(page).getByRole("button", { name: "Add to cart" }).first().click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("heading", { name: "Log in" })).toBeVisible();
  });
});

test.describe("Product detail", () => {
  test("opens from the listing and shows details", async ({ page }) => {
    await page.goto("/shop");
    const link = cards(page).first().locator("a.font-medium");
    const name = await link.innerText();
    await link.click();
    await expect(page).toHaveURL(/\/shop\/[^/]+$/);
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    await expect(page.getByText("Sold by")).toBeVisible();
    await expect(page.getByRole("link", { name: "← Back to shop" })).toBeVisible();
  });

  test("quantity stepper respects bounds", async ({ page, request }) => {
    const v = await registerVendor(request);
    const p = await createProduct(request, v, { stock: 2 });
    await page.goto(`/shop/${p.slug}`);
    await expect(page.getByText("Only 2 left")).toBeVisible();
    const dec = page.getByRole("button", { name: "Decrease quantity" });
    const inc = page.getByRole("button", { name: "Increase quantity" });
    await expect(dec).toBeDisabled();
    await inc.click();
    await expect(inc).toBeDisabled();
  });

  test("logged-out add to cart from detail redirects to login", async ({ page, request }) => {
    const v = await registerVendor(request);
    const p = await createProduct(request, v);
    await page.goto(`/shop/${p.slug}`);
    await page.getByRole("button", { name: "Add to cart" }).click();
    await expect(page).toHaveURL(/\/login$/);
  });

  test("unknown slug shows not-found state", async ({ page }) => {
    await page.goto("/shop/this-product-does-not-exist-e2e");
    await expect(page.getByText("Product not found")).toBeVisible();
    await page.getByRole("link", { name: "Back to shop" }).click();
    await expect(page).toHaveURL(/\/shop$/);
  });
});
