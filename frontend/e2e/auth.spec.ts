import { test, expect, DEMO, uniqueEmail, registerCustomer, loginAs, apiLogin } from "./helpers";

test.describe("Register", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/register");
  });

  test("short password and missing name show validation", async ({ page }) => {
    await page.getByLabel("Email").fill(uniqueEmail());
    await page.getByLabel("Password").fill("short");
    await page.getByRole("button", { name: "Sign up" }).click();
    await expect(page.getByText("Password must be at least 8 characters")).toBeVisible();
    await expect(page.getByText("Name is required")).toBeVisible();
    await expect(page).toHaveURL(/\/register$/);
  });

  test("bad email shows an error", async ({ page }) => {
    await page.getByLabel("Full name").fill("Bad Email");
    await page.getByLabel("Email").fill("not-an-email");
    await page.getByLabel("Password").fill("Passw0rd!");
    await page.getByRole("button", { name: "Sign up" }).click();
    await expect(page.getByText(/valid email|should match pattern/i)).toBeVisible();
    await expect(page).toHaveURL(/\/register$/);
  });

  test("duplicate email shows the API message", async ({ page }) => {
    await page.getByLabel("Full name").fill("Dup");
    await page.getByLabel("Email").fill(DEMO.customer.email);
    await page.getByLabel("Password").fill("Passw0rd!");
    await page.getByRole("button", { name: "Sign up" }).click();
    await expect(page.locator("main [role=alert]")).toHaveText("An account with this email already exists");
  });

  test("successful registration logs in", async ({ page }) => {
    await page.getByLabel("Full name").fill("New Person");
    await page.getByLabel("Email").fill(uniqueEmail());
    await page.getByLabel("Password").fill("Passw0rd!");
    await page.getByRole("button", { name: "Sign up" }).click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("button", { name: "Logout" })).toBeVisible();
  });
});

test.describe("Login and logout", () => {
  test("wrong password shows an error", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(DEMO.customer.email);
    await page.getByLabel("Password").fill("WrongPass1");
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.locator("main [role=alert]")).toHaveText("Wrong email or password");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("demo fill + login as customer, then logout", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: "Customer", exact: true }).click();
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("button", { name: "Logout" })).toBeVisible();
    await page.getByRole("button", { name: "Logout" }).click();
    await expect(page.getByRole("link", { name: "Login" })).toBeVisible();
    expect(await page.evaluate(() => localStorage.getItem("qc_token"))).toBeNull();
    await page.goto("/orders");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("vendor and admin land on their dashboards", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(DEMO.freshmart.email);
    await page.getByLabel("Password").fill(DEMO.freshmart.password);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/vendor$/);
    await page.getByRole("button", { name: "Logout" }).click();
    await page.goto("/login");
    await page.getByLabel("Email").fill(DEMO.admin.email);
    await page.getByLabel("Password").fill(DEMO.admin.password);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/admin$/);
  });

  test("session persists across reload", async ({ page, request }) => {
    const s = await registerCustomer(request, "Persist Me");
    await loginAs(page, s, "/orders");
    await expect(page.getByRole("heading", { name: "My orders" })).toBeVisible();
    await page.reload();
    await expect(page).toHaveURL(/\/orders$/);
    await expect(page.getByRole("heading", { name: "My orders" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Logout" })).toBeVisible();
  });
});

test.describe("Route protection", () => {
  for (const path of ["/cart", "/checkout", "/orders", "/orders/1", "/vendor", "/admin"]) {
    test(`${path} redirects to login when logged out`, async ({ page }) => {
      await page.goto(path);
      await expect(page).toHaveURL(/\/login$/);
    });
  }

  for (const path of ["/admin", "/vendor"]) {
    test(`customer visiting ${path} is blocked`, async ({ page, request }) => {
      const s = await apiLogin(request, DEMO.customer.email, DEMO.customer.password);
      await loginAs(page, s, path);
      await expect(page).toHaveURL(/\/$/);
      await expect(page.getByRole("heading", { name: /Admin|Vendor dashboard/ })).toHaveCount(0);
    });
  }

  test("vendor visiting /admin and /cart is blocked", async ({ page, request }) => {
    const s = await apiLogin(request, DEMO.freshmart.email, DEMO.freshmart.password);
    await loginAs(page, s, "/admin");
    await expect(page).toHaveURL(/\/$/);
    await page.goto("/cart");
    await expect(page).toHaveURL(/\/$/);
  });
});
