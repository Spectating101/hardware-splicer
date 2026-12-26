/**
 * The splice of a project, read out of what it already holds: which old devices it starts from, which part comes out of which of them,
 * which bodies of the 3D model a part is, what is open on it and which step mounts it. No React and no three.js here, so it can be tested.
 *
 * Where the project says a thing itself (its ``splice`` record: devices, made, links, about, steps; the list beside a model) that is taken. A record that
 * names every line by its number leaves nothing to guess, and nothing is guessed. Only an older one is matched by name, and that says so (``how: "name"``).
 * What matches nothing stays without a part. A link is never evidence that something fits.
 */
import { obstacles } from "./obstacles.js";
import { isFastener, plainPart } from "./parts3d.js";

const SMALL = new Set("the and for with from that this one two its his her out not but are was has have can will when only all any per into over under than then them they their there here some more most each both side sides piece pieces pack part parts set kind choose used old dead broken small large black white red green blue grey yellow plastic steel metal brass aluminium wood printed hole holes long wide thick pair strip upper lower left right stand module board".split(" "));

/** The words that tell a thing apart. "16 x 2" is one figure, and "posts" is "post". */
export function wordsOf(text = "") {
  const said = text.toLowerCase().replace(/(\d+(?:\.\d+)?)\s*x\s*(\d+)/g, "$1x$2").replace(/[_/.,;:()"'’-]+/g, " ").split(/\s+/);
  return [...new Set(said.map((w) => (w.length > 3 && !/\d/.test(w) ? w.replace(/(?<!s)s$/, "") : w)).filter((w) => w.length > 2 || /^[a-z]\d$/.test(w)))];
}

/** Finds the one row a text means: by its rare words, and only when no other row is as near. */
export function matcher(rows) {
  const bags = rows.map((r) => new Set(wordsOf(r.name)));
  const often = new Map();
  for (const bag of bags) for (const w of bag) often.set(w, (often.get(w) ?? 0) + 1);
  const worth = (w) => (SMALL.has(w) ? 0.15 : 1) / (often.get(w) ?? 1);
  /** The row that a short name (a body of the model) is. */
  const named = (name) => {
    const said = wordsOf(name);
    const whole = said.reduce((n, w) => n + (SMALL.has(w) ? 0.15 : 1), 0);
    if (!whole) return -1;
    const got = bags.map((bag) => ({ share: said.reduce((n, w) => n + (bag.has(w) ? (SMALL.has(w) ? 0.15 : 1) : 0), 0) / whole, rare: said.reduce((n, w) => n + (bag.has(w) ? worth(w) : 0), 0) }));
    const best = got.map((g, i) => [g, i]).filter(([g]) => g.share >= 0.6 && g.rare >= 0.34).sort((a, b) => b[0].rare - a[0].rare || b[0].share - a[0].share);
    return best.length && (best.length === 1 || best[0][0].rare > best[1][0].rare * 1.05) ? best[0][1] : -1;
  };
  /** The rows a longer text speaks of: at least two of a row's own words, or one that no other row has and that holds a figure. */
  const spokenOf = (text) => {
    const said = new Set(wordsOf(text));
    return bags.map((bag, i) => {
      const hits = [...bag].filter((w) => said.has(w) && !SMALL.has(w));
      const own = hits.filter((w) => often.get(w) === 1);
      return hits.length >= 2 && own.length >= 1 || own.some((w) => /\d/.test(w) && /[a-z]/.test(w) && w.length > 4) ? [i, hits.length] : null;
    }).filter(Boolean).sort((a, b) => b[1] - a[1]).map(([i]) => i);
  };
  return { named, spokenOf };
}

const glob = (pattern) => new RegExp(`^${pattern.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*")}$`, "i");
const fitsAny = (patterns, unit) => (patterns ?? []).some((p) => glob(p).test(unit));
/** The lines of the parts list that are meant: the one with that number, or, in an older record, those whose name begins so. */
const rowsOf = (parts, said) => { const it = said ? parts.filter((p) => p.number === said) : []; return it.length || !said ? it : parts.filter((p) => near(p.name, said)); };
const near = (a = "", b = "") => a.trim().toLowerCase().startsWith(b.trim().toLowerCase()) && b.trim() !== "";
/** Whether a record names the lines of the parts list by their numbers, all of them. */
const byNumber = (splice) => splice?.schema === "hs.splice_record.v2";
const LETTERS = "ABCDEFGHJKLMNP";

/** One colour a device, clear of the red and amber of a fault and the blue of what is chosen, and of different lightness; the letter says it without colour. */
export const DEVICE_COLOURS = ["#4a8f89", "#7a5a86", "#a3ad6a", "#6b5548", "#c9a0bb", "#3c5450", "#b3aac9", "#6e7440"];
export const SOURCE_COLOURS = { buy: "#a3a8af", own: "#c6c9ce", made: "#dfe1e5", none: "#c6c9ce" };

/** What a design does with each module of an old device. Only its own papers say it; where they do not, that is what stands there. */
export const FATES = { stays: "stays", out: "comes out", used: "used", replaced: "replaced", open: "open", unsaid: "not said", dropped: "left out" };

/** The few words of a finding: its first clause, cut at a word. */
export function brief(says = "", most = 64) {
  const clause = /^.{12,}?(?:[.;?!](?=\s|$)|$)/s.exec(says)?.[0] ?? says; // a dot inside a figure ends nothing
  if (clause.length <= most) return clause.replace(/[.;:]$/, "");
  return `${clause.slice(0, most).replace(/[\s,]+\S*$/, "")}…`;
}

/** A kept project's row and one of HS's own designs, in one form. */
function partsOf(made) {
  if (made.project) return made.project.parts.map((p, i) => ({ key: `p${i}`, name: p.name, qty: p.qty, from: p.from === "salvage" ? "device" : p.from, donor: p.donor || null,
    whole: p.from === "buy" && p.price === "used", ntd: p.unit_ntd ?? null, kind: p.price ?? null, seen: p.seen_on ?? null, link: p.link ?? null, note: p.note ?? null, number: p.number ?? null }));
  return (made.parts?.rows ?? []).map((r, i) => ({ key: `p${i}`, name: r.name, qty: r.qty, from: r.reused ? "device" : "buy", donor: r.reused ? r.thing || r.donor_name || r.donor || "a device HS does not name" : null,
    whole: Boolean(r.old), ntd: r.reused ? null : r.unit_ntd ?? null, kind: r.price?.state ?? null, seen: r.price?.seen ?? null, link: r.link ?? null, note: r.why_new ?? null, shop: r.price?.shop ?? null, yours: r.yours, number: r.part_number ?? null }));
}

/**
 * units: the bodies of the model ([] until it is open). Gives {devices, parts, groups, of(unit), colourOf(unit)}.
 * A device has {key, letter, colour, name, map, says}; a part has {key, name, device, bodies, how, ...}.
 */
export function spliceOf({ build, made, splice = {}, units = [], maps = {} }) {
  const parts = partsOf(made);
  const devices = [];
  const device = (name, more = {}) => {
    const known = devices.find((d) => d.name.toLowerCase() === name.toLowerCase());
    if (known) return Object.assign(known, Object.fromEntries(Object.entries(more).filter(([, v]) => v != null)));
    const n = devices.length;
    const d = { key: `d${n}`, letter: LETTERS[n % LETTERS.length], colour: DEVICE_COLOURS[n % DEVICE_COLOURS.length], name, map: null, says: "", takes: [], ...more };
    devices.push(d);
    return d;
  };
  for (const s of splice.devices ?? []) {
    const row = rowsOf(parts, s.row)[0];
    const d = device(s.name, { id: s.id ?? null, map: s.map ?? null, says: s.says ?? "", takes: s.takes ?? [], bodies: s.bodies ?? [], row: row?.key ?? null, modules: s.modules ?? [] });
    if (row) { row.is = [...(row.is ?? []), d.key]; row.from = "device"; }
  }
  // a line of the list that is a module of a device is that one thing, and stands there once
  for (const d of devices) for (const m of d.modules ?? []) for (const p of m.line ? rowsOf(parts, m.line).slice(0, 1) : []) Object.assign(p, { device: d.key, module: m.module, map: d.map, fate: m.state, says: m.says ?? "", said: m.from ?? "" });
  const have = build.request?.have ?? [];
  have.forEach((h, i) => { if (made.project ? build.maps?.[i] && !splice.devices?.length : true) device(h.name, { map: build.maps?.[i] ?? null, says: h.condition || "" }); });
  for (const p of parts) {
    if (p.is) continue;
    if (p.whole) { const d = device(p.name.split(",")[0], { row: p.key }); p.is = [d.key]; p.from = "device"; }
    else if (p.donor && !p.device) { p.device = device(p.donor).key; }
  }
  const made_ = (splice.made ?? []).map((m, i) => ({ key: `m${i}`, name: m.name, qty: 1, from: m.buy ? "buy" : "made", of: (m.of ?? []).map((o) => rowsOf(parts, o)[0]?.key).filter(Boolean), says: m.says ?? "", patterns: m.bodies ?? [] }));
  // modules taken from a device's map: parts of the design that no list has yet
  const taken = (splice.taken ?? []).filter((t) => !(splice.devices ?? []).some((d) => [d.name, d.id].includes(t.device) && d.modules?.some((m) => m.module === t.module && m.state))).map((t, i) => ({ key: `t${i}`, name: t.name, qty: 1, from: "device", device: (devices.find((d) => t.device && [d.name, d.id].includes(t.device)) ?? devices.find((d) => !t.device && d.map === t.map) ?? device(t.device || t.map, { map: t.map })).key, module: t.module, map: t.map, taken: true, fate: "used", says: "You took it. The design itself does not have it yet: have HS change it, or put it in by hand.", patterns: [] }));
  // what stands inside a device, from its map, with what this design does with it
  const inner = devices.flatMap((d) => (maps[d.map]?.modules ?? []).filter((m) => ![...taken, ...parts].some((t) => t.device === d.key && t.module === m.id)).map((m) => {
    const said = (d.modules ?? []).find((x) => x.module === m.id);
    return { key: `${d.key}/${m.id}`, name: m.name.split(/:| \(| with /)[0], qty: 1, from: "device", device: d.key, module: m.id, map: d.map, fate: said?.state ?? "unsaid", says: said?.says ?? "", said: said?.from ?? "", quote: said?.by === "person" ? null : said?.quote ?? null, broken: said?.broken ?? false, patterns: said?.bodies ?? [], function: m.function, bodies: [] };
  }));
  const all = [...parts, ...made_, ...taken, ...inner];
  for (const p of all) p.bodies = [];
  for (const x of splice.dropped ?? []) for (const p of all) if (p.module === x.module && p.fate === "used" && devices.find((d) => d.key === p.device)?.name === x.device) Object.assign(p, { fate: "dropped", says: "You took it. The design has no part out of this device." });

  const find = matcher(parts);
  const by = new Map(); // unit -> {part, device, how}
  const inside = new Map(); // bodies of a device that no list names, by their plain name
  for (const unit of units) {
    const link = Object.entries(splice.links ?? {}).find(([p]) => glob(p).test(unit));
    if (link?.[1] === "-") continue; // looked at, and in no list: the table it stands on, the phone it is tried with
    const number = splice.drawn?.[unit] ?? splice.drawn?.[Object.keys(splice.drawn ?? {}).find((l) => unit.replace(/[-_.]?\d+$/, "") === l)];
    const said = made_.find((m) => fitsAny(m.patterns, unit)) || link && rowsOf(parts, link[1])[0] || number && parts.find((p) => p.number === number);
    if (said) { said.bodies.push(unit); said.how = "said"; by.set(unit, { part: said.key, device: said.device ?? said.is?.[0] ?? null, how: "said" }); continue; }
    const own = devices.find((d) => fitsAny(d.bodies, unit));
    const piece = own && inner.find((m) => m.device === own.key && fitsAny(m.patterns, unit));
    if (piece) { piece.bodies.push(unit); piece.how = "said"; by.set(unit, { part: piece.key, device: own.key, how: "said" }); }
    else if (own) {
      const key = `${own.key}:${plainPart(unit)}`;
      const row = inside.get(key) ?? { key, name: plainPart(unit).replace(/, (upper|lower|left|right)$/i, ""), qty: 1, from: "device", device: own.key, bodies: [], how: "said", inside: true };
      row.bodies.push(unit); inside.set(key, row); by.set(unit, { part: key, device: own.key, how: "said" });
    }
    if (own || byNumber(splice) || splice.drawn?.[unit]) continue;
    const n = isFastener(unit) ? -1 : find.named(plainPart(unit));
    if (n >= 0) { const p = parts[n]; p.bodies.push(unit); p.how ??= "name"; by.set(unit, { part: p.key, device: p.device ?? p.is?.[0] ?? null, how: "name" }); }
  }
  all.push(...inside.values());
  const loose = units.filter((u) => !by.has(u));
  const rest = new Map();
  for (const u of loose) { const name = isFastener(u) ? "Screws and other fasteners" : plainPart(u); rest.set(name, [...(rest.get(name) ?? []), u]); }
  for (const [name, bodies] of rest) { const key = `u:${name}`; all.push({ key, name, qty: bodies.length, from: "none", bodies, how: null }); for (const u of bodies) by.set(u, { part: key, device: null, how: null }); }

  const colourOf = (unit) => {
    const at = by.get(unit);
    const d = at?.device && devices.find((x) => x.key === at.device);
    if (d) return d.colour;
    return SOURCE_COLOURS[all.find((p) => p.key === at?.part)?.from] ?? SOURCE_COLOURS.none;
  };
  const groups = [
    ...devices.map((d) => ({ key: d.key, device: d, title: d.name, parts: all.filter((p) => p.device === d.key) })),
    { key: "made", title: "Made by hand", parts: made_.filter((m) => m.from === "made") },
    { key: "buy", title: "To buy", parts: all.filter((p) => p.from === "buy") },
    { key: "own", title: "At hand", parts: all.filter((p) => p.from === "own") },
    { key: "none", title: "Drawn, and in no list", parts: all.filter((p) => p.from === "none") },
  ].filter((g) => g.device || g.parts.length);
  return { devices, parts: all, groups, guessed: [...by.values()].filter((x) => x.how === "name").length, of: (unit) => by.get(unit) ?? null, colourOf, find, listed: parts };
}

/**
 * Whether the colours of where things come from tell more than the thing's own look. ``share`` is how much of what is drawn is known to come out of an old
 * device, by the skin of each body's box; ``knows`` is whether anything at all is known about a body: a reading of the project, or a device it belongs to.
 */
export function sourceView({ model, units, skins = {}, splice = {} }) {
  const of = (u) => skins[u] ?? 1;
  const all = units.reduce((n, u) => n + of(u), 0);
  const donor = units.filter((u) => model.of(u)?.device).reduce((n, u) => n + of(u), 0);
  return { share: all ? donor / all : 0, knows: donor > 0 || Boolean(splice.devices?.length || splice.made?.length || Object.keys(splice.links ?? {}).length) };
}

/** What a line of the list is, short enough to stand in a list: up to the first comma, cut at a word. */
export function shortName(name = "", most = 40) {
  const head = name.split(/[,(]/)[0].trim();
  return head.length <= most ? head : `${head.slice(0, most).replace(/\s+\S*$/, "")}…`;
}

/** A text with the numbers a design gives its lines ("SW-1") said as what they are. Only whole numbers of this very list are changed. */
export function inWords(text = "", parts = []) {
  const names = new Map(parts.filter((p) => p.number).map((p) => [p.number, shortName(p.name)]));
  return text.split(/(\s+)/).map((w) => { const [, bare, tail] = /^(.*?)([.,;:)?!]*)$/.exec(w); return names.has(bare) ? names.get(bare) + tail : w; }).join("");
}

/** What is wrong or open, from everything that looked at the design, each with the parts it is about. */
export function faultsOf({ build, made, splice = {}, model, check, wiring, judged }) {
  const out = [];
  const about = (says) => {
    const said = (splice.about ?? []).find((a) => near(says, a.says));
    if (said) return said.on.flatMap((name) => [...model.devices.filter((d) => near(d.name, name)).map((d) => d.key), ...rowsOf(model.parts, name).map((p) => p.key)]);
    return byNumber(splice) ? [] : model.find.spokenOf(says).slice(0, 3).map((i) => model.listed[i].key);
  };
  const put = (says, by, stops, more = {}) => out.push({ key: `f${out.length}`, says, by, stops, on: more.lines?.length ? more.lines.map((l) => (l.part_number && (model.listed.find((p) => p.number === l.part_number)?.is?.[0] ?? model.listed.find((p) => p.number === l.part_number)?.key)) ?? model.listed[l.index]?.key).filter(Boolean) : about(`${more.name ?? ""} ${says}`.trim().startsWith(says) ? says : `${more.name} ${says}`), ...more });
  if (made.project) {
    for (const t of made.project.tests) if (t.result === "failed") put(`Failed: ${t.says}`, "A test of the design", true, { step: "tests", more: t.note }); // a test is named after what should be so
    for (const o of build.open_points ?? []) if (o.kind === "papers") put(o.says.replace(/^./, (c) => c.toUpperCase()), "Papers that are gone", true, { step: "open", instead: o.next });
    const over = made.project.budget_ntd ? made.project.cost.total_ntd - made.project.budget_ntd : 0;
    // over the budget is something to settle, here as under Checks; a page with its own list names it itself among what is open
    if (over > 0 && (made.parts?.bill || !made.project.open.some((o) => o.blocks))) put(`It costs NT$${made.project.cost.total_ntd.toLocaleString("en-US")}${made.project.cost.delivery_ntd ? " with delivery" : ""}, NT$${over.toLocaleString("en-US")} over your budget`, "Settle before you buy", true, { step: "parts", instead: "Decide whether it is worth that, or have it made cheaper." });
    for (const o of made.project.open) put(o.says, o.blocks ? "Settle before you build" : "Can wait", Boolean(o.blocks), { waits: !o.blocks, step: "open" });
  } else {
    for (const g of obstacles([...(made.failures ?? []), ...(made.gate_problems ?? []).map((f) => (typeof f === "string" ? f : JSON.stringify(f)))])) for (const x of g.items) put(x.name ? `${x.name}: ${x.says}` : x.says, "HS's tests", true, { step: "tests" });
    const review = build.result?.review;
    // what second readers found stands in ``reading`` where the engine has it: only what a later reader called mended is mended
    const read = (build.reading?.open ?? []).filter((o) => o?.says); // the same name once stood for how the request was read
    if (read.length) for (const o of read) put(o.says, "Second reader", true, { step: "tests", more: o.more, lines: o.parts });
    else if (build.reading?.known > 0) put(build.reading.says, "Second reader", true, { step: "tests" });
    else if (review?.blocking > 0) put(`The second reader found ${review.blocking} ${review.blocking === 1 ? "problem" : "problems"} that ${review.blocking === 1 ? "stops" : "stop"} it.`, "Second reader", true, { step: "tests" });
    for (const o of build.open_points ?? []) if (o.kind !== "fault") put(o.says.replace(/^./, (c) => c.toUpperCase()), o.first ? "What you asked for" : "Settle before you buy", Boolean(o.blocks || o.first || o.kind === "budget"), { lines: o.parts, first: Boolean(o.first), step: "tests", instead: o.next, name: o.part, lost: o.kind === "papers" && Boolean(build.reading?.lost) });
    for (const n of made.not_tested ?? []) put(inWords(`${n.quote}: ${n.why}`, model.listed), "Not tested", false, { waits: true, step: "tests" });
  }
  for (const w of wiring?.rows ?? []) put(w.says.replace(/^./, (c) => c.toUpperCase()), "Wiring, by the makers' figures", w.level === "wrong", { step: "checks", more: w.why, instead: w.do, gets: w.gets, stands: w.stands, unit: w.unit, source: w.from, lines: w.at.filter((x) => x.line != null).map((x) => ({ index: x.line, part_number: x.number })) });
  if (wiring?.broke) put(wiring.broke, "HS itself", true, { step: "checks" });
  for (const c of judged?.checks ?? []) if (c.state === "broke" || !["Tests", "Wiring", "Joins"].includes(c.what)) for (const f of c.faults ?? []) put(typeof f === "string" ? f : f.says ?? JSON.stringify(f), c.what, true, { step: "checks" });
  for (const f of check?.wrong ?? []) put(f.title, "Check before I buy", f.harm !== "delay", { step: "buy", name: f.name, instead: f.instead, what: f.what });
  return out.sort((a, b) => Boolean(b.first) - Boolean(a.first)); // what the thing is for stands above everything else
}

/** What was found, as one sentence to whoever works on it: every point in full, with what the finder would do instead. */
export function toMend(faults) {
  const rows = faults.filter((f) => f.by !== "Not tested");
  return rows.length ? `Please settle what was found, or say why it stays:\n${rows.map((f, i) => `${i + 1}. ${[f.name && !f.says.includes(f.name) ? f.name.split(/[,(]/)[0] : null, f.says].filter(Boolean).join(": ")}${f.what ? ` ${f.what}` : ""}${f.instead ? ` Instead: ${f.instead}` : ""} (${f.by})`).join("\n")}`.slice(0, 5900) : "";
}

/** The step that puts a part in: the first one whose title or text speaks of it. */
export function stepsOf({ steps = [], splice = {}, model }) {
  const at = new Map();
  steps.forEach((s, n) => {
    const said = (splice.steps ?? []).filter((x) => near(s.title, x.step)).flatMap((x) => x.parts);
    const keys = said.length || byNumber(splice) ? said.flatMap((name) => rowsOf(model.parts, name).map((p) => p.key)) : model.find.spokenOf(`${s.title} ${s.text ?? ""}`).map((i) => model.listed[i].key);
    for (const k of keys) if (!at.has(k)) at.set(k, n);
  });
  return at;
}

const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

const SETTLED = ["fits", "refused", "reckoned", "drawn"];
/** How many joins somebody still has to look at: a need that nothing meets yet, or a join nobody can vouch for. */
export const joinsOpen = (joins) => joins.filter((j) => !SETTLED.includes(j.state)).length;

/** Where the joins stand, in the one form that every place on the page uses. */
export function joinsSay(joins) {
  const n = (...states) => joins.filter((j) => states.includes(j.state)).length;
  const needs = n("open", "missing"), unsure = joinsOpen(joins) - needs;
  if (!joins.length) return "not looked at";
  if (n("refused")) return `${n("refused")} refused, ${joins.length} in all`;
  if (needs || unsure) return [needs && `${many(needs, "need")} still open`, unsure && `${many(unsure, "join")} to be checked`].filter(Boolean).join(", ");
  return n("drawn") ? `${joins.length}, none measured` : n("reckoned") ? `${joins.length} hold by figures` : `${joins.length}, all fit`;
}

/** The five steps with their true state. "done" is only said of what somebody did; nothing here makes a design more ready than it is. */
export function pathOf({ made, model, faults, joins = [], stepCount = 0, stepsDone = 0, check }) {
  const unknown = model.devices.filter((d) => !d.map).length;
  const stops = faults.filter((f) => f.stops);
  const parts = model.listed.length;
  const bad = joins.filter((j) => j.state === "refused").length;
  const drawn = made.files?.some((f) => f.shows);
  return [
    { key: "have", name: "What I have", state: !model.devices.length ? "none" : unknown ? "open" : "done", says: !model.devices.length ? "nothing named" : `${many(model.devices.length, "thing")}${unknown ? `, ${unknown} without a map` : ""}` },
    { key: "joins", name: "Joins", state: !joins.length ? "none" : bad ? "fault" : joins.some((j) => j.state !== "fits") ? "open" : "done", says: joinsSay(joins) },
    { key: "design", name: "Design", state: !parts ? "none" : drawn && !stops.length ? "done" : "open", says: parts ? `${many(parts, "part")}${drawn ? stops.length ? ", not settled" : "" : ", not drawn"}` : "nothing yet" },
    { key: "checks", name: "Checks", state: stops.length ? "fault" : check && !check.wrong?.length && check.read_by ? "done" : parts ? "open" : "none", says: stops.length ? `${stops.length} to settle` : check ? "nothing found" : parts ? "nothing to settle" : "not looked at" },
    { key: "build", name: "Build and change", state: stepCount && stepsDone >= stepCount ? "done" : stepsDone ? "open" : "none", says: stepCount ? (stepsDone ? `${stepsDone} of ${stepCount} done` : `${many(stepCount, "step")}, none done`) : "no steps yet" },
  ];
}

/** How the letter of an old device stands on its colour: white where that can be read, else ink. ``colour``: #rrggbb. */
export function chipStyle(colour) {
  const [r, g, b] = [1, 3, 5].map((i) => { const v = parseInt(colour.slice(i, i + 2), 16) / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return { background: colour, color: 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05) >= 4.5 ? "#ffffff" : "#15171a" };
}
