import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [vue()],
  server: { fs: { allow: [".."] }, proxy: { "/api": "http://localhost:8000" } },
  test: { environment: "jsdom", globals: true },
});
