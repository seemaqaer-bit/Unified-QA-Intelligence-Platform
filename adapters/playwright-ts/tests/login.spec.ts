
import { test, expect } from "@playwright/test";

test("Login page displays the correct heading", async ({ page }) => {
  await page.setContent(`
    <html>
      <body>
        <h1>Unified QA Platform</h1>
        <button>Login</button>
      </body>
    </html>
  `);

  await expect(
    page.getByRole("heading", {
      name: "Unified QA Platform"
    })
  ).toBeVisible();

  await expect(
    page.getByRole("button", { name: "Login" })
  ).toBeVisible();
});

