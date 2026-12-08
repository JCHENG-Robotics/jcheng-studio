import { readFileSync } from "node:fs";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
var packageJson = JSON.parse(readFileSync(new URL("./package.json", import.meta.url), "utf-8"));
export default defineConfig({
    plugins: [react()],
    define: {
        // The UI build identity is public (a version string), never a secret.
        __STUDIO_UI_VERSION__: JSON.stringify(packageJson.version),
    },
    server: {
        host: "127.0.0.1",
        port: 5173,
        proxy: {
            "/api": {
                target: "http://127.0.0.1:8000",
                changeOrigin: false,
                ws: true,
            },
        },
    },
});
