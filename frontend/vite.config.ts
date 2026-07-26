import path from "node:path"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"
import { defineConfig } from "vitest/config"

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  server: { proxy: { "/api": "http://localhost:8123" } },
  // The UTC-shift bug lib/dates.ts exists to prevent is invisible at UTC+0,
  // so its tests would be vacuous on a UTC CI runner. Pin a negative-offset
  // zone. Set here rather than in the test file: tsconfig.app.json has no
  // node types, so `process` is not available under src/.
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test-setup.ts",
    env: { TZ: "America/New_York" },
  },
})
