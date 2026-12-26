import { keyOf } from "./circuit.js";

const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;
const low = (t = "") => (/^[A-Z][a-z]/.test(t) ? `${t[0].toLowerCase()}${t.slice(1)}` : t);
const stop = (t) => (/[.!?]$/.test(t.trim()) ? t.trim() : `${t.trim()}.`);
const list = (refs) => (refs.length > 1 ? `${refs.slice(0, -1).join(", ")} and ${refs.at(-1)}` : refs[0]);
const some = (refs) => (refs.length > 4 ? `${refs.slice(0, 3).join(", ")} and ${refs.length - 3} more` : list(refs));
const MOST = 14; // a walk is watched to its end or not at all
const POWER = 4; // of a long way the first steps say enough
const KINDS = { button: "The buttons", switch: "The switches", led: "The lights", plug: "The connectors", bridge: "Set by hand", knob: "Turned by hand" };
const SMALL = ["resistor", "capacitor", "diode", "zener", "coil", "ferrite bead"];
const LATE = { led: 1, plug: 2, bridge: 3 }; // told last, if there is room

/** A walk through a circuit, from what HS worked out of its connections: what the board is for, how the power runs, then the groups that matter. [{key, title, says}], the first of the whole board. */
export function walkOf(c, n = 0) {
  if (!c || c.failed || !c.parts?.length) return [];
  const part = new Map(c.parts.map((p) => [p.ref, p])); const net = new Map(c.nets.map((x) => [x.net, x]));
  const name = (ref) => { const p = part.get(ref); return p?.value && p.value !== ref && p.value !== "~" ? `${ref} (${p.value})` : ref; };
  const says = (p) => p?.does ?? (p?.says && ["chip", "controller"].includes(p.kind) ? cap(p.says) : ""); // of a transistor its library only gives the limits
  const wire = (x) => (/^(supply|gate|base|wire) /.test(x.name) ? `the ${x.name}` : x.name);
  const begins = c.way.find((s) => !s.after && s.by);
  const about = c.about?.length ? c.about.slice(0, 3).join(" ") : begins ? `The power comes in at ${name(begins.by)}.` : "";
  const steps = [{ key: null, title: "The whole board", says: [about, `${c.parts.length} components, ${c.nets.length} wires.`].filter(Boolean).join(" ") }];

  const power = []; const seen = new Map(); // three alike fuses to three alike plugs are one step
  for (const s of c.way) {
    const x = net.get(s.net); const by = part.get(s.by); if (!x || !by) continue;
    const alike = s.after ? `${s.after} ${by.kind} ${by.value}` : s.net;
    if (seen.has(alike)) { seen.get(alike).also.push(by.ref); continue; }
    const step = { key: keyOf(n, "net", s.net), by: by.ref, also: [], title: s.after ? `Then ${wire(x)}` : `Power in: ${wire(x)}`, says: s.after ? stop(`${name(s.by)}: ${says(by) || `leads to ${wire(x)}`}`) : `It comes in at ${name(s.by)} and reaches ${x.ends.length} pins.` };
    seen.set(alike, step); power.push(step);
  }
  const shown = power.slice(0, POWER);
  for (const { key, title, says: said, also } of shown) steps.push({ key, title, says: also.length ? `${said} ${some(also)} do${also.length === 1 ? "es" : ""} the same.` : said });

  const told = new Set(shown.flatMap((s) => [s.by, ...s.also]));
  const groups = []; const twins = new Map(); const supplies = [];
  c.blocks.forEach((b, at) => {
    const first = part.get(b.parts[0]);
    if (!first || ["Power in", "Other parts"].includes(b.name) || told.has(first.ref) || !says(first) || SMALL.includes(first.kind)) return; // a group that nobody can say anything of, or only of its resistors, is no step
    if (b.name.startsWith("Makes ")) { supplies.push({ b, first }); return; }
    const alike = KINDS[first.kind] ?? `${first.kind} ${first.value}`;
    if (first.value && first.kind !== "controller" && twins.has(alike)) { twins.get(alike).also.push(first.ref); return; }
    const group = { b, first, at, also: [], title: b.name };
    twins.set(alike, group); groups.push(group);
  });
  for (const g of groups) if (g.also.length && KINDS[g.first.kind]) g.title = KINDS[g.first.kind];
  groups.sort((a, b) => (LATE[a.first.kind] ?? 0) - (LATE[b.first.kind] ?? 0) || a.at - b.at);
  if (supplies.length) steps.push({ key: keyOf(n, "block", supplies[0].b.name), title: supplies.length > 1 ? "The other supplies" : supplies[0].b.name, says: `${supplies.slice(0, 4).map(({ first }) => stop(`${first.ref} ${low(says(first))}`)).join(" ")}${supplies.length > 4 ? ` ${supplies.length - 4} more like ${supplies.length === 5 ? "this" : "these"}.` : ""}` });
  for (const { b, first, also, title } of groups.slice(0, MOST - steps.length)) {
    const more = b.parts.filter((r) => r !== first.ref); const does = says(first);
    const said = about.includes(does.split(": ").at(-1)) ? `${name(first.ref)} is what runs the program.` : stop(`${name(first.ref)}: ${does}`); // the first step has told the rest
    const rest = also.length ? `${some(also)} ${also.length === 1 ? "is" : "are"} of the same kind.` : !more.length ? "" : more.length > 4 ? `${more.length} more parts belong to it.` : `${list(more)} belong${more.length === 1 ? "s" : ""} to it.`;
    steps.push({ key: keyOf(n, "block", b.name), title, says: [first.kind === "controller" ? said : stop(`${name(first.ref)}: ${does}`), rest].filter(Boolean).join(" ") });
  }
  return steps;
}
