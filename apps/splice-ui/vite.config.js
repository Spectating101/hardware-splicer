import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) return undefined;
          if (id.includes("/react-dom/") || id.includes("/react/") || id.includes("/scheduler/")) return "vendor-react";
          if (id.includes("/three/")) return "vendor-three";
          if (id.includes("/postprocessing/") || id.includes("/n8ao/")) return "vendor-postfx";
          if (id.includes("/@xyflow/")) return "vendor-flow";
          return undefined;
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    testTimeout: 20000, // whole pages are walked through; a busy machine takes its time
    include: ["src/**/*.{test,spec}.{js,jsx}"],
    setupFiles: ["./src/test/setup.js"],
  },
  server: {
    port: 5178,
    strictPort: true,
    fs: { allow: [".", "../../docs"] }, // the Help page shows docs/HOW_TO_USE.md
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8787",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
        // the engine takes requests from its own page only: this dev page speaks for it, any other page is passed on as what it is
        configure: (proxy) => proxy.on("proxyReq", (ask, from) => {
          if (/^http:\/\/(127\.0\.0\.1|localhost):5178$/.test(from.headers.origin ?? "")) ask.setHeader("origin", "http://127.0.0.1:8787");
        }),
      },
    },
  },
});
