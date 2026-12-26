/**
 * Where a person is in the product, and the address that brings them back there.
 *
 *   /                              start: the question, my projects, examples
 *   /?view=examples                every example
 *   /?view=new                     a new project, on the project screen
 *   /?view=help                    how to use HS
 *   /?build=ID[&panel=tests]       one project
 *   /?build=ID&doc=PATH            one of its documents, to read
 *   /?view=repair                  a thing that does not work, or that one wants to understand: photographs and words
 *   /?repair=ID                    that thing: what is in it, what to measure, which part
 *   /?map=ID                       a device from the inside: modules, needs, splices, open tests
 *   /?job=NAME | ?board= | ?heldout= | ?example=    one example, on the same page as a project
 *   ...&tool=check[&run=hs_x]      an expert tool, on that project's own files
 *   /?tool=check                   the same tool with no project open
 *
 * Addresses from when the workbench was a second app (?tab=jobs, ?tab=tour, ?mode=learn) still land on what they showed.
 */
export const PANELS = ["have", "joins", "overview", "parts", "worth", "checks", "tests", "buy", "steps", "sizes", "files", "compare", "circuit"];
export const TOOLS = ["list", "cad", "board", "check", "record", "all", "ask", "measures"];
export const HOME = { at: "home" };

const KINDS = ["job", "board", "heldout", "example"];
const OLD_TABS = {
  jobs: { at: "examples" }, preflight: { at: "tools", tool: "check" }, measures: { at: "tools", tool: "measures" }, result: { at: "tools", tool: "all" },
  tour: { at: "example", kind: "example", id: "servo-board" }, board: { at: "example", kind: "example", id: "servo-board", look: "layers" },
  machine: { at: "example", kind: "example", id: "robot-arm" },
};

export function readAddress(search = "") {
  const q = new URLSearchParams(search);
  const tool = TOOLS.includes(q.get("tool")) ? q.get("tool") : null;
  const inside = { ...(PANELS.includes(q.get("panel")) ? { panel: q.get("panel") } : {}), ...(tool ? { tool } : {}), ...(tool && q.get("run") ? { run: q.get("run") } : {}) };
  if (q.get("build")) return { at: "project", id: q.get("build"), ...inside, ...(q.get("doc") && !tool ? { doc: q.get("doc") } : {}) };
  // ?tab=jobs&heldout=X carried both; the archive is the more particular of the two
  const kind = q.get("heldout") ? "heldout" : KINDS.find((k) => q.get(k));
  if (kind) return { at: "example", kind, id: q.get(kind), ...(q.get("look") ? { look: q.get("look") } : {}), ...inside, ...(q.get("doc") && !tool ? { doc: q.get("doc") } : {}) };
  if (tool) return { at: "tools", ...inside };
  if (q.get("map")) return { at: "map", id: q.get("map") };
  if (q.get("repair")) return { at: "repair", id: q.get("repair") };
  if (["examples", "help", "new", "repair"].includes(q.get("view"))) return { at: q.get("view") };
  return OLD_TABS[q.get("tab")] ?? HOME;
}

export function addressOf(place, search = "") {
  const q = new URLSearchParams();
  const now = new URLSearchParams(search);
  for (const keep of ["snapshot", "static"]) if (now.has(keep)) q.set(keep, now.get(keep));
  if (["examples", "help", "new"].includes(place.at) || place.at === "repair" && !place.id) q.set("view", place.at);
  if (place.at === "repair" && place.id) q.set("repair", place.id);
  if (place.at === "map") q.set("map", place.id);
  if (place.at === "project") q.set("build", place.id);
  if (place.at === "example") { q.set(place.kind, place.id); if (place.look) q.set("look", place.look); }
  if (place.panel && place.panel !== "overview") q.set("panel", place.panel);
  if (place.doc) q.set("doc", place.doc);
  if (place.tool) q.set("tool", place.tool);
  if (place.tool && place.run) q.set("run", place.run);
  const text = q.toString();
  return text ? `/?${text}` : "/";
}
