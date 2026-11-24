const { test, expect } = require('@playwright/test');

test('verify Autonomous Testing Studio page heading', async ({ page }) => {
  await page.setContent(`
    <!DOCTYPE html>
    <html>
      <body>
        <main>
          <h1>Autonomous Testing Studio</h1>
          <p>JavaScript Playwright Test Runner</p>
        </main>
      </body>
    </html>
  `);

  await expect(
    page.getByRole('heading', { name: 'Autonomous Testing Studio' })
  ).toBeVisible();

  await expect(
    page.getByText('JavaScript Playwright Test Runner')
  ).toBeVisible();
});
