import { defineConfig } from "vite";

const backendTarget = process.env.VITE_API_PROXY_TARGET || "http://127.0.0.1:5000";

export default defineConfig({
  root: "app/web",
  base: "/",
  build: {
    outDir: "dist",
    emptyOutDir: true,
    manifest: true,
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/admin/api": backendTarget,
      "/health": backendTarget,
      "/web": backendTarget,
    },
  },
});
