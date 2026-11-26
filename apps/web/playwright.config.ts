import { defineConfig, devices } from "@playwright/test";

/**
 * E2E tests run the real stack in isolation: the FastAPI backend and a Dramatiq worker on a
 * dedicated database (copilot_e2e, reset on every run) plus a Next.js dev server pointing at it.
 * Requires `docker compose up -d db redis` (Postgres :5434, Redis :6380) and `uv` for the backend.
 */
const API_PORT = Number(process.env.E2E_API_PORT ?? 8100);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3100);
const API_URL = `http://localhost:${API_PORT}`;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false, // tests share one backend database
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      name: "api",
      command: "./e2e/start-api.sh",
      url: `${API_URL}/ready`,
      env: { E2E_API_PORT: String(API_PORT), E2E_WEB_PORT: String(WEB_PORT) },
      timeout: 120_000,
      reuseExistingServer: false,
      stdout: "pipe",
    },
    {
      name: "worker",
      command: "./e2e/start-worker.sh",
      wait: { stderr: /Worker process is ready for action/ },
      env: { E2E_WEB_PORT: String(WEB_PORT) },
      timeout: 120_000,
      reuseExistingServer: false,
      gracefulShutdown: { signal: "SIGTERM", timeout: 5_000 },
    },
    {
      name: "web",
      command: `npx next dev --port ${WEB_PORT}`,
      url: `http://localhost:${WEB_PORT}`,
      env: { NEXT_PUBLIC_API_URL: API_URL },
      timeout: 180_000,
      reuseExistingServer: false,
    },
  ],
});
