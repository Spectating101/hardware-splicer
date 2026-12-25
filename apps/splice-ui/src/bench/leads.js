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
    out.push({ key: `${via}:${run.is}`, units: [of(run.from)[0], of(run.to)[0]].map((u) => u ?? via), via, run: run.is, kind, state: "fits", label: volts((fed || charge)?.figures) || run.says || "data" });
  }
  const board = units.find((u) => facts[u]?.module === "main_board" && facts[u]?.contact);
  if (board) for (const m of map.modules) {
    if (m.id === "main_board" || met.has(m.id) || gone.has(m.id)) continue;
    const need = (m.needs ?? []).find((n) => n.what === "its own board" || n.what === "signal");
    const unit = of(m.id).find((u) => facts[u].contact);
    if (need && unit) out.push({ key: `${unit}:board`, units: [unit, board], kind: "data", state: "not_known", label: facts[unit].way ?? null });
  }
  return out;
}

export function leadsOf({ model, maps = {}, facts = {}, rows = [], sizes = {} }) {
  const units = Object.keys(sizes);
  const big = (list) => [...list].sort((a, b) => (sizes[b] ?? 0) - (sizes[a] ?? 0))[0];
  const out = model.devices.flatMap((d) => (maps[d.map]?.modules ? within(d, units.filter((u) => model.of(u)?.device === d.key), facts, maps[d.map]) : []));
  const end = (name) => { if (!name) return null; const low = name.toLowerCase(); const p = model.parts.find((x) => x.bodies?.length && (x.name.toLowerCase() === low || x.name.toLowerCase().startsWith(low))); return p ? big(p.bodies) : null; };
  for (const r of rows) {
    if (!r.join || !["fits", "reckoned", "refused", "not_known"].includes(r.state)) continue;
    const pair = [end(r.join.a), end(r.need?.part ?? r.join.b)];
    if (!pair[0] || !pair[1] || pair[0] === pair[1]) continue;
    out.push({ key: r.key, units: pair, kind: r.need?.what === "power" ? "power" : r.need?.what === "signal" ? "signal" : "data", state: r.state === "reckoned" ? "fits" : r.state, label: volts(r.need?.figures) || null });
  }
  return out;
}
