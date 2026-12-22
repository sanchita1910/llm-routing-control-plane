import { defineConfig } from '@playwright/test'

const publicMode = process.env.PUBLIC_E2E === '1'

export default defineConfig({
  testDir: './e2e',
  testMatch: publicMode ? 'public-demo.spec.ts' : 'release-review.spec.ts',
  timeout: 120_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:28000',
    browserName: 'chromium',
    headless: true,
    viewport: { width: 1440, height: 1050 },
    actionTimeout: 15_000,
  },
})
