import { defineConfig } from '@playwright/test';

const baseURL = 'http://127.0.0.1:5681';

export default defineConfig({
  testMatch: 'capability-map.spec.mjs',
  use: { baseURL, browserName: 'chromium' },
  webServer: { command: 'node serve.mjs', url: baseURL + '/health' },
});
