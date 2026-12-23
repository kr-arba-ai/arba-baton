import { defineConfig } from "@playwright/test";

const port = 18479;
const address = `http://127.0.0.1:${port}`;

/** 빌드한 화면(`npm run build`)과 데모 모델로 켠 진짜 서버를 브라우저로 눌러 본다. */
export default defineConfig({
  testDir: "e2e",
  workers: 1, // 승인함과 설정은 서버에 하나뿐이라 시험끼리 섞이면 안 된다
  timeout: 60_000,
  expect: { timeout: 15_000 },
  forbidOnly: Boolean(process.env.CI),
  use: {
    baseURL: address,
    channel: process.platform === "win32" ? "msedge" : undefined, // Windows에 늘 있는 브라우저라 따로 내려받지 않는다
    locale: "ko-KR",
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `uv run python -m tests.e2e_server ${port}`,
    cwd: "../server",
    url: `${address}/api/health`,
    timeout: 90_000,
  },
});
