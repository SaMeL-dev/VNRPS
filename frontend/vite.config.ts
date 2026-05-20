import { defineConfig } from "vite";
import { tanstackRouterGenerator } from "@tanstack/router-vite-plugin";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [
    // tanstackRouterGenerator는 react 플러그인보다 먼저 등록해야 함 (공식 문서)
    tanstackRouterGenerator({
      routesDirectory: "./src/routes",
      generatedRouteTree: "./src/routeTree.gen.ts",
    }),
    react(),
  ],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
