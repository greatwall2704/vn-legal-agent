import { defineConfig } from "@playwright/test";

// End-to-end tests run in the mcr.microsoft.com/playwright image (see docker-compose.yml, service e2e).
// The LLM provider is a fake one (LLM_PROVIDER=fake in api-e2e), so Gemini is never called and no real quota is used.
export default defineConfig({
  testDir: "./e2e",
  // Each question takes about 13–19 seconds of retrieval on CPU, and one test may ask several questions.
  timeout: 180_000,
  expect: { timeout: 10_000 },
  // Run sequentially so the tests do not compete for turns or mix up each other's history.
  workers: 1,
  retries: 0,
  reporter: "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:3000",
    trace: "retain-on-failure",
  },
});
