import { readFileSync, rmSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const OUT = resolve(import.meta.dirname, "dist-page");
const MADE = "<!-- Drawn with three.js, React (MIT), postprocessing (Zlib), n8ao (CC0-1.0); letters: IBM Plex Sans (OFL-1.1); part shapes: KiCad libraries (CC-BY-SA 4.0 with KiCad's design exception). -->";

/** Everything the page needs goes into the page, at ``to``: it is sent to people and opened without HS and without a network. */
const oneFile = (to) => ({
  name: "hs-one-file",
  closeBundle() {
    let html = readFileSync(resolve(OUT, "board-page.html"), "utf8");
    html = html.replace(/<link rel="stylesheet"[^>]*href="\.\/([^"]+)"[^>]*>/g, (_, f) => `<style>${readFileSync(resolve(OUT, f), "utf8").replace(/<\/style/gi, "<\\/style")}</style>`);
    let code = "";
    html = html.replace(/<script type="module"[^>]*src="\.\/([^"]+)"[^>]*><\/script>/g, (_, f) => { code += readFileSync(resolve(OUT, f), "utf8").replace(/<\/script/gi, "<\\/script").replace(/<!--/g, "<\\!--"); return ""; });
    html = html.replace("</body>", () => `<script type="module">${code}</script></body>`); // after the board, which it reads as it starts
    if (!code || /(?:src|href)="\.?\//.test(html.replace(code, ""))) throw new Error("The board page still asks for other files.");
    writeFileSync(to, html.replace("<head>", () => `<head>\n    ${MADE}`));
    rmSync(OUT, { recursive: true, force: true });
  },
});

/** The build of the empty page that a board is put into; the stand-alone page carries one of its own. */
export const page = (to) => ({
  root: import.meta.dirname,
  base: "./",
  plugins: [react(), oneFile(to)],
  build: { outDir: OUT, emptyOutDir: true, cssCodeSplit: false, assetsInlineLimit: 100_000_000, chunkSizeWarningLimit: 10_000, modulePreload: false,
    rollupOptions: { input: resolve(import.meta.dirname, "board-page.html"), output: { inlineDynamicImports: true } } },
});

export default defineConfig(page(resolve(import.meta.dirname, "dist/board-page.html")));
