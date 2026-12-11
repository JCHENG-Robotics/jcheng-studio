import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => ({
  base: "./",
  plugins: [react()],
  build: {
    outDir: "dist/qc-preview",
    emptyOutDir: mode !== "capture",
    rollupOptions: { input: mode === "capture" ? "capture-preview.html" : "qc-preview.html" },
  },
}));
