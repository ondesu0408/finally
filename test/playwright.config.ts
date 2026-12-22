import { defineConfig, devices } from '@playwright/test';

const baseURL = 'http://localhost:8000';

export default defineConfig({
  testDir: './tests',
  // All tests share one container and one database.
  workers: 1,
  fullyParallel: false,
  retries: 0,
  forbidOnly: !!process.env.CI,
  reporter: [['list']],
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1600, height: 1000 } },
    },
  ],
  webServer: {
    command: 'docker run --rm --name finally-e2e -p 8000:8000 -e LLM_MOCK=true finally',
    url: `${baseURL}/api/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    // docker forwards SIGTERM to the container; SIGKILL would leave it running.
    gracefulShutdown: { signal: 'SIGTERM', timeout: 15_000 },
  },
});
