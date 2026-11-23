import { defineConfig } from "@playwright/test";

const PORT = Number(process.env.SMOKE_PORT ?? 3100);
// A port nothing listens on: the API is "down" by construction.
const DEAD_API = "http://127.0.0.1:59999";

export default defineConfig({
  testDir: "./tests",
  outputDir: "./test-results/artifacts",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: { baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1440, height: 900 } },
  webServer: {
    command: `npx next dev -p ${PORT}`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: { NEXT_PUBLIC_API_BASE_URL: DEAD_API, NEXT_DIST_DIR: process.env.NEXT_DIST_DIR ?? ".next-test" },
  },
});
