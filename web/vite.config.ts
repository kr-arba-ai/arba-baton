import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const server = process.env.BATON_URL ?? "http://127.0.0.1:18470";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": new URL("./src", import.meta.url).pathname.replace(/^\/(\w:)/, "$1") } },
  server: {
    port: 18471,
    proxy: {
      "/api": {
        target: server,
        changeOrigin: true,
        // 서버는 자기 화면에서 온 요청만 받는다. 개발 서버를 거친 요청도 같은 출처로 보이게 한다.
        configure: (proxy) =>
          proxy.on("proxyReq", (request) => request.hasHeader("origin") && request.setHeader("origin", server)),
      },
    },
  },
  build: {
    rolldownOptions: {
      input: ["index.html", "api-docs.html"],
      // React 컴파일러에게 하는 말("use no memo")이 빠진다는 경고. 컴파일러를 쓰지 않으므로 상관없다
      onLog: (level, log, show) => log.code !== "MODULE_LEVEL_DIRECTIVE" && show(level, log),
    },
    chunkSizeWarningLimit: 2000, // API 문서 화면(Swagger UI)이 1.8MB
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
