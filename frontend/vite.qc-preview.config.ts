import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "./",
  plugins: [react()],
  build: {
    outDir: "dist/qc-preview",
    rollupOptions: { input: "qc-preview.html" },
  },
});
