import { defineConfig } from "vite";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig({
  envDir: false,
  plugins: [tailwindcss()],
  optimizeDeps: { entries: ["index.html"] },
  server: {
    watch: { ignored: ["**/.venv/**","**/artifacts/**","**/private/**","**/dist/**","**/.git/**"] },
    strictPort: true,
    proxy: { "/v1": "http://127.0.0.1:8002" },
    fs: {
      deny: [
        "**/.env*",
        "**/private/**",
        "**/artifacts/**",
        "**/.git/**",
        "**/*.pem",
        "**/*.key",
      ],
    },
  },
});
