// HS's own rules, in the Python they are written in, inside the browser. The board that is read never leaves it.
let ready = null;
const from = (file) => new URL(file, self.location.origin + self.location.pathname.replace(/assets\/[^/]*$/, "")).href;
const START = `
import sys; sys.path.insert(0, '/hs')
from functools import lru_cache
from pathlib import Path
from hardware_splicer import board_geometry, board_page
board_geometry.parse_sexp = lru_cache(maxsize=1)(board_geometry.parse_sexp)  # the circuit and the copper come out of one file: it is taken apart once

def ask(at):
    try:
        return board_page.answered(Path(at))
    finally:
        board_geometry.parse_sexp.cache_clear()
        Path(at).unlink()

ask`;

async function start() {
  const rules = fetch(from("rules.json")).then((r) => { if (!r.ok) throw new Error(`rules.json: ${r.status}`); return r.json(); });
  const { loadPyodide } = await import(/* @vite-ignore */ from("pyodide/pyodide.mjs"));
  const py = await loadPyodide({ indexURL: from("pyodide/") });
  for (const [name, text] of Object.entries(await rules)) { const at = `/hs/hardware_splicer/${name}`; py.FS.mkdirTree(at.slice(0, at.lastIndexOf("/"))); py.FS.writeFile(at, text); }
  py.FS.mkdirTree("/board");
  return { py, ask: py.runPython(START) };
}

/** null: get ready. {id, name, bytes}: read this board; the answer is {id, board} or {id, failed}. */
self.onmessage = async ({ data }) => {
  let at;
  try { at = await (ready ??= start()); } catch (err) {
    ready = null; console.warn("The reader did not start:", err);
    if (data) self.postMessage({ id: data.id, failed: "The part of this page that reads boards did not load. Check the connection and try again." });
    return;
  }
  self.postMessage({ ready: true });
  if (!data) return;
  try {
    const path = `/board/${data.name.replace(/[/\0]/g, "_")}`;
    at.py.FS.writeFile(path, new Uint8Array(data.bytes));
    const { why, ...said } = JSON.parse(at.ask(path));
    if (why) console.warn(why);
    self.postMessage({ id: data.id, ...said });
  } catch (err) { // out of memory, mostly: this Python is of no more use
    ready = null; console.warn(err);
    self.postMessage({ id: data.id, failed: "This board is too much for this browser." });
  }
};
