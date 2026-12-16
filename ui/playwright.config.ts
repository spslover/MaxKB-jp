import { defineConfig } from '@playwright/test'

const baseURL = process.env.E2E_BASE_URL || 'http://127.0.0.1:3000'

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 30_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL,
    trace: 'retain-on-failure',
  },
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: 'npm run dev',
        // Vite's dev fallback only rewrites HTML-accepting requests; use the real entry for health checks.
        url: `${baseURL}/admin.html`,
        reuseExistingServer: !process.env.CI,
        timeout: 120_000,
      },
})
