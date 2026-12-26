// HS's own rules, in the Python they are written in, inside the browser. The board that is read never leaves it.
let ready = null;
const from = (file) => new URL(file, self.location.origin + self.location.pathname.replace(/assets\/[^/]*$/, "")).href;

async function start() {
  const { loadPyodide } = await import(/* @vite-ignore */ from("pyodide/pyodide.mjs"));
  const [py, rules] = await Promise.all([loadPyodide({ indexURL: from("pyodide/") }), fetch(from("rules.json")).then((r) => r.json())]);
  py.FS.mkdirTree("/hs/hardware_splicer/netlist");
  for (const [name, text] of Object.entries(rules)) { const at = `/hs/hardware_splicer/${name}`; py.FS.mkdirTree(at.slice(0, at.lastIndexOf("/"))); py.FS.writeFile(at, text); }
  py.runPython("import sys; sys.path.insert(0, '/hs')\nimport json\nfrom pathlib import Path\nfrom hardware_splicer import board_page");
  return py;
}

self.onmessage = async ({ data }) => {
  try {
    ready ??= start();
    const py = await ready;
    if (!data) { self.postMessage({ ready: true }); return; }
    const name = data.name.replace(/[^\w. -]+/g, "_");
    py.FS.mkdirTree("/board"); py.FS.writeFile(`/board/${name}`, data.text);
    py.globals.set("asked", `/board/${name}`);
    const said = py.runPython("json.dumps(board_page.told(Path(asked)))");
    py.FS.unlink(`/board/${name}`);
    self.postMessage({ board: JSON.parse(said) });
  } catch (err) {
    self.postMessage({ failed: String(err?.message ?? err).trim().split("\n").at(-1).replace(/^\w+(\.\w+)*(Error|NoPage): /, "") });
  }
};
