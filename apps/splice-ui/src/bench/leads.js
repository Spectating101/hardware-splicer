/**
 * The leads that can be drawn into the 3D view: only what HS knows is joined, each with the figures it knows. Inside an old device that is what the device's map says its
 * modules need from each other; between things it is the project's own joins. No lead is made up: a pair whose way through the device nobody has seen is dashed, and says so.
 * No React and no three.js here, so it can be tested.
 */
const volts = ({ v, limit_v: limit, a_peak: peak, a_max: most, a } = {}) => {
  const range = Array.isArray(v) ? `${v[0]} to ${limit ?? v[1]} V` : v != null ? `${v} V` : "";
  const amps = peak ?? most ?? (Array.isArray(a) ? a.at(-1) : a);
  return [range, amps != null ? `up to ${amps} A` : ""].filter(Boolean).join(", ");
};
const ABSENT = new Set(["out", "replaced"]);

const short = (name) => name.split(/:| \(| with /)[0];

/** Inside one old device: each module that stays, and the board it hangs on. ``facts``: what the model says of its bodies, ``runs`` among it: the cables it shows, from which module to which. */
function within(d, units, facts, map) {
  const out = [];
  const gone = new Set((d.modules ?? []).filter((m) => ABSENT.has(m.state)).map((m) => m.module));
  const of = (id) => units.filter((u) => facts[u]?.module === id);
  const met = new Set();
  const module = (id) => map.modules.find((m) => m.id === id);
  for (const via of units) for (const run of facts[via]?.runs ?? []) {
    if (gone.has(run.from) || gone.has(run.to) || !module(run.from) || !module(run.to)) continue;
    const need = (m, what) => (module(m).needs ?? []).find((n) => n.what === what);
    const fed = run.from === "battery" ? need(run.to, "power") : null; // what the board asks for at the battery's plug
    const charge = !fed && need(run.from, "power"); // what a socket takes in and passes on
    const kind = fed ? "power" : charge ? "charge" : need(run.from, "its own board") ? "data" : "signal";
    met.add(run.from);
    out.push({ key: `${via}:${run.is}`, units: [of(run.from)[0], of(run.to)[0]].map((u) => u ?? via), via, run: run.is, kind, state: "fits", flows: Boolean(fed || charge), label: volts((fed || charge)?.figures) || run.says || "data", name: fed ? "battery to main board" : charge ? "USB-C socket to main board" : `${short(module(run.from).name)} to main board` });
  }
  const board = units.find((u) => facts[u]?.module === "main_board" && facts[u]?.contact);
  if (board) for (const m of map.modules) {
    if (m.id === "main_board" || met.has(m.id) || gone.has(m.id)) continue;
    const need = (m.needs ?? []).find((n) => n.what === "its own board" || n.what === "signal");
    const unit = of(m.id).find((u) => facts[u].contact);
    if (need && unit) out.push({ key: `${unit}:board`, units: [unit, board], kind: "data", state: "not_known", label: facts[unit].way ?? null, name: `${short(m.name)} to main board` });
  }
  return out;
}

/** Wires that pass on the same thing one after another are one join; where they branch, or are only called the same, each stands for itself. */
function chains(list) {
  const left = [...list];
  const out = [];
  while (left.length) {
    const one = [left.shift()];
    const near = (l) => one.some((o) => [o.ends.a, o.ends.b].some((x) => x === l.ends.a || x === l.ends.b));
    for (let i = left.findIndex(near); i >= 0; i = left.findIndex(near)) one.push(...left.splice(i, 1));
    const [from, to] = [new Set(one.map((l) => l.ends.a)), new Set(one.map((l) => l.ends.b))];
    const [starts, stops] = [[...from].filter((x) => !to.has(x)), [...to].filter((x) => !from.has(x))];
    if (starts.length === 1 && stops.length === 1) out.push({ list: one, a: starts[0], b: stops[0] });
    else out.push(...one.map((l) => ({ list: [l], a: l.ends.a, b: l.ends.b })));
  }
  return out;
}

/** The design's own wires as joins, one row for each thing that is passed on. Drawn is not measured, and the row says so. */
export function drawnRows(leads = []) {
  const by = new Map();
  for (const l of leads) if (l.ends && l.kind !== "ground") { const k = `${l.kind}/${l.ends.is}`; by.set(k, [...(by.get(k) ?? []), l]); }
  return [...by.values()].flatMap(chains).map(({ list, a, b }) => {
    const carries = [volts(list.find((l) => l.figures)?.figures), list[0].ends.is].filter((x, i, all) => x && !all.some((y, j) => j < i && y.includes(x))).join(", ");
    const flows = list.some((l) => l.flows); // which way it goes is only known where the drawing says that it flows
    return { key: `d:${list[0].key}`, drawn: true, flows, state: "drawn", title: `${a} ${flows ? "→" : "–"} ${b}`, carries, way: [...new Set(list.flatMap((l) => [l.ends.a, l.ends.b]))].filter((x) => x !== a && x !== b), leads: list.map((l) => l.key), units: [...new Set(list.flatMap((l) => l.units))], on: [a, b] };
  });
}

export function leadsOf({ model, maps = {}, facts = {}, rows = [], sizes = {} }) {
  const units = Object.keys(sizes);
  const big = (list) => [...list].sort((a, b) => (sizes[b] ?? 0) - (sizes[a] ?? 0))[0];
  const out = model.devices.flatMap((d) => (maps[d.map]?.modules ? within(d, units.filter((u) => model.of(u)?.device === d.key), facts, maps[d.map]) : []));
  // The design's own wires, as its model draws them: each says from which body to which it runs, what it carries, and which line of the design's wiring it is.
  for (const via of units) for (const run of facts[via]?.runs ?? []) if (run.wire) out.push({ key: `${via}:${run.is}`, units: [run.a, run.b].filter((u) => u in sizes), via, run: run.is, kind: run.wire, state: "fits", flows: Boolean(run.flows), quiet: Boolean(run.quiet), ends: run.a && run.b ? { a: run.a, b: run.b, is: run.is } : null, figures: run.figures ?? null, label: volts(run.figures) || run.is, name: volts(run.figures) ? run.is : "" });
  const end = (name) => { if (!name) return null; const low = name.toLowerCase(); const p = model.parts.find((x) => x.bodies?.length && (x.name.toLowerCase() === low || x.name.toLowerCase().startsWith(low))); return p ? big(p.bodies) : null; };
  /** Two whole devices are joined by what they send, where the project says so: from the one's radio to the other's. */
  const radio = (name) => { const d = model.devices.find((x) => x.name === name); return d ? units.find((u) => facts[u]?.radio && model.of(u)?.device === d.key) : null; };
  for (const r of rows) if (r.join?.kind === "radio" && radio(r.join.a) && radio(r.join.b)) out.unshift({ key: r.key, units: [radio(r.join.a), radio(r.join.b)], kind: "radio", state: r.state, label: r.join.short ?? "By radio", name: r.join.says ?? "" });
  for (const r of rows) {
    if (!r.join || !["fits", "reckoned", "refused", "not_known", "drawn"].includes(r.state)) continue;
    if (r.join.kind === "radio") continue;
    const pair = [end(r.join.a), end(r.need?.part ?? r.join.b)];
    if (!pair[0] || !pair[1] || pair[0] === pair[1]) continue;
    out.push({ key: r.key, units: pair, kind: r.need?.what === "power" ? "power" : r.need?.what === "signal" ? "signal" : "data", state: ["reckoned", "drawn"].includes(r.state) ? "fits" : r.state, flows: r.need?.what === "power" && r.state !== "refused", label: volts(r.need?.figures) || null, name: `${r.join.a} to ${r.need?.part ?? r.join.b}` });
  }
  return out;
}
