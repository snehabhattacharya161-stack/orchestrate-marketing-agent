import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "/orchestrate-marketing-agent/",
  plugins: [react()],
  server: {
    port: 5173,
    host: "127.0.0.1"
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          "react-vendor": ["react", "react-dom", "react-router-dom"],
          "charts-vendor": ["recharts"],
          "icons-vendor": ["lucide-react"]
        }
      }
    }
  }
});
