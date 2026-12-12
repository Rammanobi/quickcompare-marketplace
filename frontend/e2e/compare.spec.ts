import { Locator, Page } from "@playwright/test";
import { test, expect } from "./helpers";

const search = (page: Page) => page.getByRole("searchbox", { name: "Search products" });
const cards = (page: Page) => page.locator("div.rounded-xl", { has: page.locator("table") });
const resultsLine = (page: Page) => page.getByText(/products? for “/);

async function waitResults(page: Page, q: string) {
  await expect(page.getByText(new RegExp(`products? for “${q}”`))).toBeVisible();
}

function priceOf(row: Locator) {
  return row.locator("td").nth(1).locator("span.font-semibold").innerText().then((t) => Number(t.replace(/[^\d.]/g, "")));
}

/** Every card: rows marked Lowest are in stock and cheapest among in-stock rows. */
async function assertLowestBadges(page: Page) {
  const n = await cards(page).count();
  expect(n).toBeGreaterThan(0);
  for (let i = 0; i < n; i++) {
    const rows = cards(page).nth(i).locator("tbody tr");
    const rc = await rows.count();
    const inStock: number[] = [];
    const lowest: { price: number; inStock: boolean }[] = [];
    for (let j = 0; j < rc; j++) {
      const row = rows.nth(j);
      const price = await priceOf(row);
      const stocked = (await row.getByText("In stock", { exact: true }).count()) > 0;
      if (stocked) inStock.push(price);
      if ((await row.getByText("Lowest", { exact: true }).count()) > 0) lowest.push({ price, inStock: stocked });
    }
    if (inStock.length) {
      expect(lowest.length).toBeGreaterThan(0);
      for (const l of lowest) {
        expect(l.inStock).toBe(true);
        expect(l.price).toBe(Math.min(...inStock));
      }
    } else {
      expect(lowest).toEqual([]);
    }
  }
}

test.describe("Compare page", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/");
    await waitResults(page, "milk");
  });

  for (const w of ["milk", "salt", "atta", "oil", "maggi"]) {
    test(`quick chip "${w}" shows results with a correct Lowest badge`, async ({ page }) => {
      await page.getByRole("button", { name: w, exact: true }).click();
      await waitResults(page, w);
      await expect(search(page)).toHaveValue(w);
      await assertLowestBadges(page);
    });

    test(`typing "${w}" shows results`, async ({ page }) => {
      await search(page).fill(w);
      await waitResults(page, w);
      expect(await cards(page).count()).toBeGreaterThan(0);
    });
  }

  test("pincode 560103: Blinkit milk is out of stock and never Lowest", async ({ page }) => {
    const before = await resultsLine(page).innerText();
    await page.getByRole("combobox", { name: "Pincode" }).selectOption("560103");
    await expect(resultsLine(page)).toContainText("560103");
    expect(await resultsLine(page).innerText()).not.toEqual(before);
    const blinkitRows = page.locator("tbody tr", { hasText: "Blinkit" });
    const n = await blinkitRows.count();
    expect(n).toBeGreaterThan(0);
    let outOfStock = 0;
    for (let i = 0; i < n; i++) {
      const row = blinkitRows.nth(i);
      if ((await row.getByText("Out of stock").count()) > 0) {
        outOfStock++;
        await expect(row.getByText("Lowest", { exact: true })).toHaveCount(0);
      }
    }
    expect(outOfStock).toBeGreaterThan(0);
    await assertLowestBadges(page);
  });

  test("Instamart bread is out of stock and not Lowest", async ({ page }) => {
    await search(page).fill("bread");
    await waitResults(page, "bread");
    const row = page.locator("tbody tr", { hasText: "Instamart" }).first();
    await expect(row.getByText("Out of stock")).toBeVisible();
    await expect(row.getByText("Lowest", { exact: true })).toHaveCount(0);
  });

  test("In stock only hides out-of-stock offers", async ({ page }) => {
    await page.getByRole("combobox", { name: "Pincode" }).selectOption("560103");
    await expect(resultsLine(page)).toContainText("560103");
    await expect(page.getByText("Out of stock").first()).toBeVisible();
    await page.getByText("In stock only").click();
    await expect(page.getByRole("switch", { name: "In stock only" })).toBeChecked();
    await waitResults(page, "milk");
    await expect(page.getByText("Out of stock")).toHaveCount(0);
  });

  test("platform chips filter offers", async ({ page }) => {
    const zepto = page.getByRole("button", { name: "Zepto", exact: true });
    await zepto.click();
    await expect(zepto).toHaveAttribute("aria-pressed", "true");
    await waitResults(page, "milk");
    const rows = page.locator("tbody tr");
    await expect(rows.first()).toBeVisible();
    await expect(page.locator("tbody tr", { hasText: "Blinkit" })).toHaveCount(0);
    await expect(page.locator("tbody tr", { hasText: "Instamart" })).toHaveCount(0);
    await zepto.click();
    await expect(zepto).toHaveAttribute("aria-pressed", "false");
    await expect(page.locator("tbody tr", { hasText: "Blinkit" }).first()).toBeVisible();
  });

  test("sort by price and by savings", async ({ page }) => {
    const sort = page.getByRole("combobox", { name: "Sort by" });
    await sort.selectOption("price");
    await waitResults(page, "milk");
    const lowest = async () => {
      const n = await cards(page).count();
      const out: number[] = [];
      for (let i = 0; i < n; i++) {
        const row = cards(page).nth(i).locator("tbody tr").first();
        out.push(await priceOf(row));
      }
      return out;
    };
    const p = await lowest();
    expect(p).toEqual([...p].sort((a, b) => a - b));

    const resp = page.waitForResponse((r) => r.url().includes("/compare/search") && r.url().includes("sort=savings"));
    await sort.selectOption("savings");
    const body = await (await resp).json();
    await waitResults(page, "milk");
    const savings = body.results.map((r: { savings: string | null }) => Number(r.savings ?? 0));
    expect(savings).toEqual([...savings].sort((a: number, b: number) => b - a));
    const names = await cards(page).locator("h3").allInnerTexts();
    expect(names).toEqual(body.results.map((r: { name: string }) => r.name));
  });

  test("empty query shows a helpful prompt", async ({ page }) => {
    await search(page).fill("");
    await expect(page.getByText("Search for a product")).toBeVisible();
    await expect(page.locator("main [role=alert]")).toHaveCount(0);
  });

  test("1-character query shows a helpful message and no error", async ({ page }) => {
    await search(page).fill("m");
    await expect(page.getByText("Type at least 2 characters", { exact: false })).toBeVisible();
    await expect(page.locator("main [role=alert]")).toHaveCount(0);
  });

  test("no-results query shows an empty state", async ({ page }) => {
    await search(page).fill("zzqxnotaproduct");
    await expect(page.getByText("No results for “zzqxnotaproduct”")).toBeVisible();
  });

  for (const q of ["%%", "'; drop table--", "50%", "🥛🥛"]) {
    test(`special characters ${JSON.stringify(q)} do not crash`, async ({ page }) => {
      await search(page).fill(q);
      await expect(page.getByText(/No results for|products? for “/)).toBeVisible();
      await expect(page.locator("main [role=alert]")).toHaveCount(0);
    });
  }

  test("single emoji counts as one character (helpful message, no API error)", async ({ page }) => {
    await search(page).fill("🥛");
    await expect(page.getByText("Type at least 2 characters", { exact: false })).toBeVisible();
    await expect(page.locator("main [role=alert]")).toHaveCount(0);
  });

  test("Updated N min ago is visible", async ({ page }) => {
    await expect(page.getByTestId("freshness")).toHaveText(/Updated (just now|\d+ (min|h|d) ago)/);
    await expect(page.locator("tbody tr").first()).toContainText(/just now|\d+ (min|h|d) ago/);
  });

  test("mobile 375px has no horizontal scroll", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.reload();
    await waitResults(page, "milk");
    const { sw, cw } = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));
    expect(sw).toBeLessThanOrEqual(cw);
  });
});
