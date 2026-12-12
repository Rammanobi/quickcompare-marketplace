import { Page } from "@playwright/test";
import {
  test,
  expect,
  registerCustomer,
  registerVendor,
  createProduct,
  addToCart,
  checkout,
  loginAs,
  Session,
  VendorSession,
  Product,
} from "./helpers";

const cartCount = (page: Page) => page.getByRole("navigation").getByTestId("cart-count");
const itemRow = (page: Page, name: string) => page.locator("li", { hasText: name });

test.describe("Cart and checkout", () => {
  let customer: Session;
  let vA: VendorSession;
  let vB: VendorSession;
  let pA: Product;
  let pB: Product;

  test.beforeEach(async ({ request }) => {
    customer = await registerCustomer(request);
    vA = await registerVendor(request);
    vB = await registerVendor(request);
    pA = await createProduct(request, vA, { price: "30.00", mrp: "35.00", stock: 10 });
    pB = await createProduct(request, vB, { price: "45.00", mrp: "50.00", stock: 10 });
  });

  test("add from 2 vendors via the UI, grouped by Sold by, header count updates", async ({ page }) => {
    await loginAs(page, customer, `/shop/${pA.slug}`);
    await page.getByRole("button", { name: "Add to cart" }).click();
    await expect(page.getByText(`${pA.name} added to cart`)).toBeVisible();
    await expect(cartCount(page)).toHaveText("1");
    await page.goto(`/shop/${pB.slug}`);
    await page.getByRole("button", { name: "Increase quantity" }).click();
    await page.getByRole("button", { name: "Add to cart" }).click();
    await expect(cartCount(page)).toHaveText("3");

    await page.getByRole("navigation").getByRole("link", { name: /Cart/ }).click();
    await expect(page.getByRole("heading", { name: "Your cart" })).toBeVisible();
    const groupA = page.locator("div.rounded-xl", { has: page.getByText(`Sold by ${vA.business}`, { exact: true }) });
    const groupB = page.locator("div.rounded-xl", { has: page.getByText(`Sold by ${vB.business}`, { exact: true }) });
    await expect(groupA).toContainText(pA.name);
    await expect(groupB).toContainText(pB.name);
    await expect(groupA).not.toContainText(pB.name);
    await expect(page.getByText("Items (3)")).toBeVisible();
    await expect(page.getByText("₹120").first()).toBeVisible();
  });

  test("qty update, qty lower bound, remove and empty state", async ({ page, request }) => {
    await addToCart(request, customer, pA.id, 1);
    await addToCart(request, customer, pB.id, 1);
    await loginAs(page, customer, "/cart");
    const row = itemRow(page, pA.name);
    await expect(row.getByRole("button", { name: "Decrease quantity" })).toBeDisabled();
    await row.getByRole("button", { name: "Increase quantity" }).click();
    await expect(row.locator("span.w-8")).toHaveText("2");
    await expect(row).toContainText("₹60");
    await expect(cartCount(page)).toHaveText("3");
    await row.getByRole("button", { name: "Decrease quantity" }).click();
    await expect(row.locator("span.w-8")).toHaveText("1");
    await expect(cartCount(page)).toHaveText("2");

    await itemRow(page, pB.name).getByRole("button", { name: "Remove" }).click();
    await expect(itemRow(page, pB.name)).toHaveCount(0);
    await expect(cartCount(page)).toHaveText("1");
    await itemRow(page, pA.name).getByRole("button", { name: "Remove" }).click();
    await expect(page.getByText("Your cart is empty")).toBeVisible();
    await expect(cartCount(page)).toHaveCount(0);
  });

  test("qty upper bound: 50 is the max", async ({ page, request }) => {
    const big = await createProduct(request, vA, { stock: 100 });
    await addToCart(request, customer, big.id, 49);
    await loginAs(page, customer, "/cart");
    const row = itemRow(page, big.name);
    await row.getByRole("button", { name: "Increase quantity" }).click();
    await expect(row.locator("span.w-8")).toHaveText("50");
    await expect(row.getByRole("button", { name: "Increase quantity" })).toBeDisabled();
  });

  test("checkout: empty address shows validation; success shows 2 vendor sub-orders; history lists it", async ({ page, request }) => {
    await addToCart(request, customer, pA.id, 1);
    await addToCart(request, customer, pB.id, 2);
    await loginAs(page, customer, "/cart");
    await page.getByRole("link", { name: "Proceed to checkout" }).click();
    await expect(page.getByRole("heading", { name: "Checkout" })).toBeVisible();

    await page.getByRole("button", { name: "Place order" }).click();
    await expect(page.getByText("Shipping address is required")).toBeVisible();
    await page.getByLabel("Shipping address").fill("short");
    await expect(page.getByText("at least 10 characters")).toBeVisible();
    await page.getByRole("button", { name: "Place order" }).click();
    await expect(page).toHaveURL(/\/checkout$/);

    await page.getByLabel("Shipping address").fill("42 MG Road, Bengaluru 560001");
    await page.getByRole("button", { name: "Place order" }).click();
    await expect(page).toHaveURL(/\/orders\/\d+$/);
    const orderId = page.url().split("/").pop();
    await expect(page.getByRole("heading", { name: `Order #${orderId}` })).toBeVisible();
    await expect(page.getByRole("heading", { name: /^Sold by / })).toHaveCount(2);
    await expect(page.getByRole("heading", { name: `Sold by ${vA.business}` })).toBeVisible();
    await expect(page.getByRole("heading", { name: `Sold by ${vB.business}` })).toBeVisible();
    await expect(page.getByText("42 MG Road, Bengaluru 560001")).toBeVisible();
    await expect(page.getByText("Grand total")).toBeVisible();
    await expect(cartCount(page)).toHaveCount(0);

    await page.getByRole("link", { name: "← All orders" }).click();
    await expect(page.getByRole("heading", { name: "My orders" })).toBeVisible();
    await expect(page.getByText(`Order #${orderId}`, { exact: true })).toBeVisible();
    await expect(page.locator("a", { hasText: `Order #${orderId}` })).toContainText("2 vendors");
  });

  test("checkout with an empty cart shows an empty state", async ({ page }) => {
    await loginAs(page, customer, "/checkout");
    await expect(page.getByText("Your cart is empty")).toBeVisible();
  });

  test("out of stock at checkout: another buyer takes the last unit; friendly error, cart kept", async ({ page, request }) => {
    const scarce = await createProduct(request, vA, { stock: 1 });
    await addToCart(request, customer, scarce.id, 1);
    await loginAs(page, customer, "/checkout");
    await expect(page.getByText(`${scarce.name} × 1`)).toBeVisible();

    const other = await registerCustomer(request, "Faster Buyer");
    await addToCart(request, other, scarce.id, 1);
    await checkout(request, other);

    await page.getByLabel("Shipping address").fill("1 Residency Road, Bengaluru 560025");
    await page.getByRole("button", { name: "Place order" }).click();
    const err = page.locator("main [role=alert]");
    await expect(err).toBeVisible();
    await expect(err).toContainText(/stock|left|available/i);
    await expect(err).toContainText("Please adjust the quantity");
    await expect(page).toHaveURL(/\/checkout$/);
    await page.getByRole("link", { name: "Review cart →" }).click();
    await expect(itemRow(page, scarce.name)).toBeVisible();
    await expect(cartCount(page)).toHaveText("1");
  });

  test("out of stock at checkout: qty 2 of a stock-1 product", async ({ page, request }) => {
    const scarce = await createProduct(request, vB, { stock: 1 });
    const res = await request.post("http://localhost:8000/api/v1/cart/items", {
      headers: { Authorization: `Bearer ${customer.token}` },
      data: { product_id: scarce.id, qty: 2 },
    });
    if (!res.ok()) {
      // The API rejects over-stock adds up front; the UI then surfaces that message instead.
      expect(res.status()).toBe(409);
      return;
    }
    await loginAs(page, customer, "/checkout");
    await page.getByLabel("Shipping address").fill("1 Residency Road, Bengaluru 560025");
    await page.getByRole("button", { name: "Place order" }).click();
    await expect(page.locator("main [role=alert]")).toContainText(/stock|left/i);
    await page.goto("/cart");
    await expect(itemRow(page, scarce.name)).toBeVisible();
  });

  test("unknown order id shows an error, not a crash", async ({ page }) => {
    await loginAs(page, customer, "/orders/99999999");
    await expect(page.locator("main [role=alert]")).toContainText(/not found/i);
  });

  test("new customer has an empty order history", async ({ page }) => {
    await loginAs(page, customer, "/orders");
    await expect(page.getByText("No orders yet")).toBeVisible();
  });
});
