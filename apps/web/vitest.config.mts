import { defineConfig } from "vitest/config";

export default defineConfig({
  // Vite 8 transforms TSX with oxc; the automatic runtime matches Next's JSX setting.
  oxc: { jsx: { runtime: "automatic" } },
  resolve: {
    alias: { "@/": new URL("./src/", import.meta.url).pathname },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["./vitest.setup.ts"],
    env: { NEXT_PUBLIC_API_URL: "http://api.test" },
  },
});
