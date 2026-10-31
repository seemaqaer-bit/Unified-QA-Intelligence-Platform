
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  retries: 1,
  reporter: [
    ["list"],
    ["./reporters/api-reporter.ts"]
  ],
  use: {
    headless: true
  }
});
