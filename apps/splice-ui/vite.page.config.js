import { readFileSync, rmSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const OUT = resolve(import.meta.dirname, "dist-page");
const TO = resolve(import.meta.dirname, "dist/board-page.html");

/** Everything the page needs goes into the page: it is sent to people and opened without HS and without a network. */
const oneFile = () => ({
  name: "hs-one-file",
  closeBundle() {
    let html = readFileSync(resolve(OUT, "board-page.html"), "utf8");
    html = html.replace(/<link rel="stylesheet"[^>]*href="\.\/([^"]+)"[^>]*>/g, (_, f) => `<style>${readFileSync(resolve(OUT, f), "utf8").replace(/<\/style/gi, "<\\/style")}</style>`);
    let code = "";
    html = html.replace(/<script type="module"[^>]*src="\.\/([^"]+)"[^>]*><\/script>/g, (_, f) => { code += readFileSync(resolve(OUT, f), "utf8").replace(/<\/script/gi, "<\\/script").replace(/<!--/g, "<\\!--"); return ""; });
    html = html.replace("</body>", () => `<script type="module">${code}</script></body>`); // after the board, which it reads as it starts
    if (!code || /(?:src|href)="\.?\//.test(html.replace(code, ""))) throw new Error("The board page still asks for other files.");
    writeFileSync(TO, html);
    rmSync(OUT, { recursive: true, force: true });
  },
});

export default defineConfig({
  base: "./",
  plugins: [react(), oneFile()],
  build: { outDir: OUT, emptyOutDir: true, cssCodeSplit: false, assetsInlineLimit: 100_000_000, chunkSizeWarningLimit: 10_000, modulePreload: false,
    rollupOptions: { input: resolve(import.meta.dirname, "board-page.html"), output: { inlineDynamicImports: true } } },
});
