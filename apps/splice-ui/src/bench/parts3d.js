/** Which meshes of a model are one part, what to call it, and how the parts come away from each other. No three.js here, so it can be tested. */
const FASTENER = /\b(screws?|bolts?|nuts?|washers?|rivets?|standoffs?|inserts?|clips?|zip ?ties?)\b/i;
const MARK = /\b(ink|label|text|legend|engraving|marking|pin hole|speaker hole|stripe)\b/i; // drawn on a part, not a part

const MADE_OF = /^(plastic|metal|steel|alumini?um|brass|wood|rubber|printed)_(?=[a-z])/i;

const words = (s) => s.replace(/_stand-in\b/gi, "").replace(/[_]+/g, " ").replace(/\s+/g, " ").trim();
const cap = (s) => (s ? `${s[0].toUpperCase()}${s.slice(1)}` : s);

/** One mesh's own part: a CAD file nests its pieces (machine/display/cell1), and the piece's name ("plastic", "cell1") says nothing. */
export function unitOf(name) {
  const path = name.split("/").filter(Boolean);
  return (path.length > 1 ? path[1] : path[0] ?? "").replace(/#\d+$/, "");
}

/** What a person calls it: copies share a name. */
export function plainPart(unit) {
  const plain = words(unit.replace(MADE_OF, "").replace(/\.\d{3}$/, "").replace(/(?<=[a-z])-(?=\d+$)/i, "")).replace(/(?<=[a-z]{2,}) ?\d+[LR]?$/i, "");
  return cap(plain || words(unit)).replace(/\b(usb|led|lcd|pcb|ac|dc)\b/gi, (w) => w.toUpperCase()) || "Part without a name";
}

export const isFastener = (name) => FASTENER.test(words(name));

/**
 * Which bodies hide what is inside: those the model itself calls covers, else every large body whose box holds three or more others. Nothing else is guessed: a model of
 * one solid has no inside to show.
 */
export function coversOf(units, span) {
  const said = units.filter((u) => u.cover != null);
  if (said.some((u) => u.cover)) return new Set(said.filter((u) => u.cover).map((u) => u.key));
  const slack = span * 0.004;
  const holds = (a, b) => a.box.min.every((v, i) => b.box.min[i] >= v - slack && b.box.max[i] <= a.box.max[i] + slack);
  const size = (u) => Math.hypot(...u.box.min.map((v, i) => u.box.max[i] - v));
  const sides = (u) => u.box.min.map((v, i) => u.box.max[i] - v);
  const around = units.filter((u) => size(u) > span * 0.12 && units.filter((o) => o !== u && size(o) < size(u) * 0.95 && holds(u, o)).length >= 3);
  // the lid of a box holds nothing, but lies on it and is as wide and as long as it
  const lids = units.filter((u) => !around.includes(u) && around.some((c) => {
    const [mine, its] = [sides(u), sides(c)];
    return [0, 1, 2].filter((i) => mine[i] > its[i] * 0.85 && mine[i] < its[i] * 1.2).length === 2 && [0, 1, 2].every((i) => u.box.min[i] <= c.box.max[i] + slack && u.box.max[i] >= c.box.min[i] - slack);
  }));
  if (around.length) return new Set([...around, ...lids].map((u) => u.key));
  // nothing holds the rest by itself: the wide panels that stand round it do so together
  const panels = units.filter((u) => sides(u).filter((v) => v > span * 0.3).length >= 2);
  const all = { box: { min: [0, 1, 2].map((i) => Math.min(...panels.map((u) => u.box.min[i]))), max: [0, 1, 2].map((i) => Math.max(...panels.map((u) => u.box.max[i]))) } };
  return new Set(panels.length > 1 && units.filter((u) => !panels.includes(u) && holds(all, u)).length >= 3 ? panels.map((u) => u.key) : []);
}

/** A model that says in which layer each body lies comes apart as a repairer takes it apart: layer by layer, along the way the back comes off. */
function byLayers(units, span) {
  const all = [...new Set(units.filter((u) => u.layer != null).map((u) => u.layer))].sort((a, b) => a - b);
  const base = all.at(-1);
  return new Map(units.map((u) => [u.key, u.layer == null || !u.axis ? [0, 0, 0] : u.axis.map((v) => v * (base - u.layer) * span * 0.085)]));
}

/** Where a lead runs that no cable of the model shows: from the one contact ``p`` to the other ``q``, over what lies between, the way ``up``. */
export function arch(p, q, up, lift) {
  const at = (t, h) => p.map((v, i) => v + (q[i] - v) * t + up[i] * h);
  return [p, at(0.06, lift * 0.55), at(0.25, lift * 0.95), at(0.75, lift * 0.95), at(0.94, lift * 0.55), q];
}

/**
 * units: [{key, name, box: {min: [x,y,z], max}}]. Gives each the way it moves when the model is pulled apart, as a vector for "all the
 * way". The large parts move out from the middle; a small one goes with the part it sits on and stands off a little, so that it can be
 * seen where it belongs; what is only drawn on a part stays on it.
 */
export function pullApart(units, span) {
  if (units.some((u) => u.layer != null && u.axis)) return byLayers(units, span);
  const mid = (b) => b.min.map((v, i) => (v + b.max[i]) / 2);
  const size = (b) => Math.hypot(...b.min.map((v, i) => b.max[i] - v));
  const gap = (b, p) => Math.hypot(...p.map((v, i) => Math.max(b.min[i] - v, 0, v - b.max[i])));
  const all = units.map((u) => ({ ...u, mid: mid(u.box), size: size(u.box) }));
  let large = all.filter((u) => u.size > span * 0.16 && !MARK.test(words(u.name)) && !isFastener(u.name));
  if (large.length < 2) large = all;
  const out = new Map();
  // large parts that lie in or on one another are a stack: they come apart along its thin side, in their order, and out from its middle
  const stacks = [];
  const meet = (a, b) => a.min.every((v, i) => v < b.max[i] + span * 0.01 && b.min[i] < a.max[i] + span * 0.01);
  for (const u of large) {
    const touching = stacks.filter((s) => s.some((o) => meet(o.box, u.box)));
    for (const s of touching) stacks.splice(stacks.indexOf(s), 1);
    stacks.push([u, ...touching.flat()]);
  }
  const whole = [0, 1, 2].map((i) => large.reduce((sum, u) => sum + u.mid[i], 0) / large.length);
  for (const stack of stacks) {
    const lo = [0, 1, 2].map((i) => Math.min(...stack.map((u) => u.box.min[i])));
    const hi = [0, 1, 2].map((i) => Math.max(...stack.map((u) => u.box.max[i])));
    const middle = lo.map((v, i) => (v + hi[i]) / 2);
    const depth = lo.map((v, i) => hi[i] - v);
    const thin = depth.indexOf(Math.min(...depth));
    const order = [...stack].sort((a, b) => a.mid[thin] - b.mid[thin]);
    const apart = stacks.length > 1 ? 0.35 : 0;
    order.forEach((u, n) => out.set(u.key, u.mid.map((v, i) => (v - middle[i]) * (i === thin ? 1 : 0.8) + (middle[i] - whole[i]) * apart
      + (i === thin && order.length > 1 ? (n - (order.length - 1) / 2) * Math.min(span * 0.12, (span * 0.6) / order.length) : 0))));
  }
  const on = (list, u) => list.reduce((best, h) => { const d = gap(h.box, u.mid) * 1000 + h.size; return d < best.d ? { h, d } : best; }, { h: list[0], d: Infinity }).h;
  const small = all.filter((u) => !out.has(u.key));
  for (const u of small.filter((x) => !MARK.test(words(x.name)))) {
    const host = on(large, u);
    // off the face it sits on: the way it stands out furthest for the size of what carries it
    const off = u.mid.map((v, i) => v - host.mid[i]);
    const reach = off.map((v, i) => Math.abs(v) / (host.box.max[i] - host.box.min[i] || 1));
    const way = reach.indexOf(Math.max(...reach));
    const step = Math.sign(off[way] || 1) * Math.min(span * 0.16, span * 0.04 + Math.abs(off[way]) * 1.5);
    out.set(u.key, out.get(host.key).map((v, i) => v + (i === way ? step : 0)));
  }
  const parts = all.filter((u) => out.has(u.key));
  for (const u of small) if (!out.has(u.key)) out.set(u.key, out.get(on(parts, u).key));
  return out;
}

/** The names beside the model: large things first, copies counted once, all fasteners as one line. */
export function partList(units) {
  const by = new Map();
  for (const u of units) {
    if (MARK.test(words(u.name))) continue;
    const name = isFastener(u.name) ? "Screws and other fasteners" : plainPart(u.key);
    const row = by.get(name) ?? { name, keys: [], size: 0, last: isFastener(u.name) };
    row.keys.push(u.key);
    row.size = Math.max(row.size, Math.hypot(...u.box.min.map((v, i) => u.box.max[i] - v)));
    by.set(name, row);
  }
  let rows = [...by.values()];
  if (rows.length > 24) { // sixty keys are one line, not sixty
    const first = (r) => r.name.split(" ")[0];
    const many = new Map();
    for (const r of rows) if (!r.last) many.set(first(r), (many.get(first(r)) ?? 0) + 1);
    const joined = new Map();
    for (const r of rows) {
      const name = !r.last && many.get(first(r)) >= 6 ? first(r) : r.name;
      const row = joined.get(name) ?? { ...r, name, keys: [], size: 0 };
      joined.set(name, { ...row, keys: [...row.keys, ...r.keys], size: Math.max(row.size, r.size) });
    }
    rows = [...joined.values()];
  }
  return rows.sort((a, b) => a.last - b.last || b.size - a.size);
}
