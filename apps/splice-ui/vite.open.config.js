import { execFileSync } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { build, defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { licences, pyodideNote } from "./licences.js";
import { page } from "./vite.page.config.js";

const here = import.meta.dirname; const OUT = resolve(here, "dist-open"); const HS = resolve(here, "../.."); const RULES = resolve(HS, "src/hardware_splicer");
/** HS's own files that a browser needs to read a board; tests/test_board_page.py runs them alone, so none is missing. */
export const FILES = readFileSync(resolve(here, "open-board.rules.txt"), "utf8").trim().split("\n");
/** The board that the page shows before somebody brings one: HS's own. */
const EXAMPLE = [resolve(HS, "projects/hs-bus-a/kicad/hs_bus_a.kicad_pcb"), "Servo motor controller"];

const place = (name, usual, hint) => { const at = process.env[name] || usual; if (!at || !existsSync(at)) throw new Error(`Say where ${hint}: ${name}=...`); return at; };
/** Python for the browser, unpacked (https://github.com/pyodide/pyodide/releases, the npm package). */
const pyodide = () => place("HS_PYODIDE", "", "Pyodide is unpacked");
/** The published shapes as small files: python -m hardware_splicer.shape_files --common */
const shapes = () => place("HS_BOARD_SHAPES", process.env.HARDWARE_SPLICER_TOOLS_DIR ? join(process.env.HARDWARE_SPLICER_TOOLS_DIR, "board-shapes") : join(homedir(), ".cache/hardware-splicer/board-shapes"), "the shapes of the parts lie");

function credits(py) {
  const of = (name) => { const at = resolve(here, "node_modules", name); const { version } = JSON.parse(readFileSync(join(at, "package.json"), "utf8")); return [`${name} ${version}`, readFileSync(["LICENSE", "LICENSE.md"].map((f) => join(at, f)).find(existsSync), "utf8").trim()]; };
  const parts = [
    ["Hardware Splicer, MIT", readFileSync(resolve(HS, "LICENSE"), "utf8").trim()],
    ["The shapes of the parts (the folder shapes, and in every page that is saved)", readFileSync(join(shapes(), "CREDITS.txt"), "utf8").trim()],
    [`Pyodide ${JSON.parse(readFileSync(join(py, "package.json"), "utf8")).version}, MPL-2.0 (the folder pyodide, unchanged)`, "Source: https://github.com/pyodide/pyodide\nLicence: https://www.mozilla.org/MPL/2.0/\nIt carries CPython and its library, PSF-2.0: https://docs.python.org/3/license.html"],
    ...["three", "react", "react-dom", "scheduler", "postprocessing", "n8ao", "@fontsource/ibm-plex-sans"].map(of)];
  return `What this page is made of, and the licence of each.\n\n${parts.map(([name, text]) => `${"=".repeat(78)}\n${name}\n${"=".repeat(78)}\n${text}\n`).join("\n")}`;
}

/** A folder for any plain web server: the page, HS's rules with a Python that runs them in the browser, the shapes, an example, and the empty page that a board is saved into. */
const site = () => ({
  name: "hs-open-board",
  async writeBundle() {
    renameSync(resolve(OUT, "open-board.html"), resolve(OUT, "index.html"));
    writeFileSync(resolve(OUT, "rules.json"), JSON.stringify(Object.fromEntries(FILES.map((f) => [f, readFileSync(resolve(RULES, f), "utf8")]))));
    const py = pyodide(); mkdirSync(resolve(OUT, "pyodide"), { recursive: true });
    for (const f of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) if (existsSync(join(py, f))) copyFileSync(join(py, f), resolve(OUT, "pyodide", f)); // the third or the second, by its version
    cpSync(shapes(), resolve(OUT, "shapes"), { recursive: true });
    writeFileSync(resolve(OUT, "CREDITS.txt"), credits(py));
    // HS wrote this board without the names of its pins; with KiCad here they come from its schematic, as KiCad writes them into a board that is drawn with it
    execFileSync(process.env.HS_PYTHON || "python3", ["-m", "hardware_splicer.board_page", EXAMPLE[0], "--title", EXAMPLE[1], "--data", resolve(OUT, "example.json")], { env: { ...process.env, PYTHONPATH: resolve(HS, "src") }, stdio: ["ignore", "ignore", "inherit"] });
    if (JSON.parse(readFileSync(resolve(OUT, "example.json"), "utf8")).circuit.from !== "schematic") console.warn("The example is told without its schematic, which says less: KiCad was not found (tools.env).");
    await build({ configFile: false, logLevel: "warn", ...page(resolve(OUT, "board-page.html")) });
  },
});

export default defineConfig({ base: "./", publicDir: false, plugins: [react(), site(), licences(process.env.HS_PYODIDE ? pyodideNote(process.env.HS_PYODIDE) : "")], worker: { format: "es" },
  build: { outDir: OUT, emptyOutDir: true, chunkSizeWarningLimit: 2000, rollupOptions: { input: resolve(here, "open-board.html") } } });
