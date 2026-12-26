import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  timeout: 150000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    channel: "chrome",
    headless: true,
    actionTimeout: 15000,
  },
  webServer: [
    {
      command: ".\\.venv\\Scripts\\python.exe -m scripts.frontend_test_server",
      cwd: "..",
      url: "http://127.0.0.1:8001/health",
      timeout: 120000,
    },
    {
      command: "npm run dev",
      url: "http://127.0.0.1:5173",
      timeout: 120000,
      env: { VITE_API_BASE_URL: "http://127.0.0.1:8001/api/v1" },
    },
  ],
});
