import { keyOf } from "./circuit.js";

const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;
const stop = (t) => (/[.!?]$/.test(t.trim()) ? t.trim() : `${t.trim()}.`);
const list = (refs) => (refs.length > 1 ? `${refs.slice(0, -1).join(", ")} and ${refs.at(-1)}` : refs[0]);
const MOST = 14; // a walk is watched to its end or not at all

/** A walk through a circuit, from what HS worked out of its connections: how the power runs, then every group of parts. [{key, title, says}], the first of the whole board. */
export function walkOf(c, n = 0) {
  if (!c || c.failed || !c.parts?.length) return [];
  const part = new Map(c.parts.map((p) => [p.ref, p])); const net = new Map(c.nets.map((x) => [x.net, x]));
  const name = (ref) => { const p = part.get(ref); return p?.value && p.value !== ref ? `${ref} (${p.value})` : ref; };
  const says = (p) => p?.does ?? (p?.says ? cap(p.says) : p?.what ? cap(p.what) : "");
  const begins = c.way.find((s) => !s.after && s.by);
  const steps = [{ key: null, title: "The whole board", says: `${c.parts.length} components, ${c.nets.length} wires.${begins ? ` The power comes in at ${name(begins.by)}.` : ""}` }];
  const twins = new Map(); // three alike fuses to three alike plugs are one step
  for (const s of c.way) {
    const x = net.get(s.net); const by = part.get(s.by); if (!x || !by) continue;
    const alike = s.after ? `${s.after} ${by.kind} ${by.value}` : s.net;
    if (twins.has(alike)) { twins.get(alike).push(by.ref); continue; }
    twins.set(alike, []);
    steps.push({ key: keyOf(n, "net", s.net), alike, title: s.after ? `Then ${x.name}` : `Power in: ${x.name}`, says: s.after ? stop(`${name(s.by)}: ${says(by) || `leads to ${x.name}`}`) : `It comes in at ${name(s.by)} and reaches ${x.ends.length} pins.` });
  }
  for (const s of steps) { const more = twins.get(s.alike); if (more?.length) s.says += ` ${list(more)} do${more.length === 1 ? "es" : ""} the same.`; delete s.alike; }
  steps.splice(6); // of a long way the first steps say enough: what each supply is for comes with its group
  const groups = c.blocks.filter((b) => b.name !== "Power in" && b.parts.length > 1);
  for (const b of groups.slice(0, MOST - steps.length)) {
    const first = b.parts.map((r) => part.get(r)).find((p) => p?.does || p?.says) ?? part.get(b.parts[0]);
    const more = b.parts.filter((r) => r !== first.ref);
    steps.push({ key: keyOf(n, "block", b.name), title: b.name, says: `${stop(`${name(first.ref)}: ${says(first)}`)} ${more.length > 4 ? `${more.length} more parts belong` : `${list(more)} belong${more.length === 1 ? "s" : ""}`} to it.` });
  }
  return steps;
}
