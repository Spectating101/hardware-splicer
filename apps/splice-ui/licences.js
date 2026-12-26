import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

const RULE = `\n${"-".repeat(72)}\n`;
const text = (dir) => { const f = readdirSync(dir).find((n) => /^licen[cs]e(\.|$)/i.test(n)); return f ? readFileSync(join(dir, f), "utf8").trim() : null; };

/** The folder of the package that a module of the build came out of, or null for our own files. */
export function packageOf(id) {
  const file = id.replace(/^\0+/, "").split("?")[0]; const at = file.lastIndexOf("/node_modules/");
  if (at < 0) return null;
  const rest = file.slice(at + 14).split("/");
  return file.slice(0, at + 14) + rest.slice(0, rest[0].startsWith("@") ? 2 : 1).join("/");
}

/** What the libraries in a build ask to be handed on with it: each with its own licence, word for word. A library without one stops the build. */
export function licencesOf(ids) {
  const dirs = [...new Set(ids.map(packageOf))].filter((d) => d && existsSync(join(d, "package.json"))).sort();
  return dirs.map((dir) => {
    const { name, version } = JSON.parse(readFileSync(join(dir, "package.json"), "utf8")); const says = text(dir);
    if (!says) throw new Error(`${name} comes without its licence: it cannot be handed on like this.`);
    return `${name} ${version}\n\n${says}\n`;
  }).join(RULE);
}

const ROOT = resolve(import.meta.dirname, "../..");
/** Ours, and what we took over into our own files by hand. */
export const OWN = [`Hardware Splicer\n\n${text(ROOT)}\n`, `${text(join(ROOT, "third_party/teardown"))}\n`].join(RULE);

/** Writes LICENCES.txt beside a page and names it in the page's head. ``more``: what is laid there by other ways than the build. */
export const licences = (more = "") => ({
  name: "hs-licences",
  transformIndexHtml: () => [{ tag: "link", attrs: { rel: "license", href: "./LICENCES.txt" }, injectTo: "head" }],
  generateBundle() { this.emitFile({ type: "asset", fileName: "LICENCES.txt", source: [OWN, ...(more ? [more] : []), licencesOf([...this.getModuleIds()])].join(RULE) }); },
});

/** Pyodide's own files name no licence text; its licence asks that whoever gets it is told where the source is. */
export const pyodideNote = (dir) => {
  const { version } = JSON.parse(readFileSync(join(dir, "package.json"), "utf8")); const { python } = JSON.parse(readFileSync(join(dir, "pyodide-lock.json"), "utf8")).info;
  return `Pyodide ${version}, unchanged, in the folder pyodide\n\nMozilla Public License 2.0, https://www.mozilla.org/MPL/2.0/\nSource: https://github.com/pyodide/pyodide/tree/${version}\n\n`
    + `It holds Python ${python}, under the Python Software Foundation License: https://docs.python.org/3/license.html\nThe other libraries built into it are named in its source.\n`
    + `${RULE}3D shapes of parts, in the folder shapes where there is one\n\nMade from the KiCad libraries, CC-BY-SA 4.0 with KiCad's design exception: https://www.kicad.org/libraries/license/\nWho made them and what was changed stands in shapes/CREDITS.txt.\n`;
};
