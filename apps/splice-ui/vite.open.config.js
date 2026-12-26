import { cpSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { licences, pyodideNote } from "./licences.js";

const here = import.meta.dirname; const OUT = resolve(here, "dist-open"); const RULES = resolve(here, "../../src/hardware_splicer");
/** HS's own files that a browser needs to read a board; tests/test_board_page.py runs them alone, so none is missing. */
export const FILES = readFileSync(resolve(here, "open-board.rules.txt"), "utf8").trim().split("\n");

/** A folder for any plain web server: the page, the rules, and Python for the browser (Pyodide, MPL-2.0, unpacked at HS_PYODIDE). */
const site = () => ({
  name: "hs-open-board",
  closeBundle() {
    writeFileSync(resolve(OUT, "rules.json"), JSON.stringify(Object.fromEntries(FILES.map((f) => [f, readFileSync(resolve(RULES, f), "utf8")]))));
    const py = process.env.HS_PYODIDE; if (!py) throw new Error("Say where Pyodide is unpacked: HS_PYODIDE=.../package");
    mkdirSync(resolve(OUT, "pyodide"), { recursive: true });
    for (const f of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) try { cpSync(resolve(py, f), resolve(OUT, "pyodide", f)); } catch { /* one of the two names of the same file */ }
  },
});

export default defineConfig({ base: "./", publicDir: false, plugins: [react(), site(), licences(process.env.HS_PYODIDE ? pyodideNote(process.env.HS_PYODIDE) : "")], worker: { format: "es" },
  build: { outDir: OUT, emptyOutDir: true, chunkSizeWarningLimit: 2000, rollupOptions: { input: resolve(here, "open-board.html") } } });
