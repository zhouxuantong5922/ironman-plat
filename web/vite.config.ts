import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      cn: new URL("./src/lib/utils.ts", import.meta.url).pathname,
      "#components": new URL("./src/components", import.meta.url).pathname,
      "#hooks": new URL("./src/hooks", import.meta.url).pathname,
      "#lib": new URL("./src/lib", import.meta.url).pathname,
    },
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/oidc": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
