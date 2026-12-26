/** A design's circuits as the desk uses them: one key for each component, wire and group, and which bodies of the 3D model they are. */

export const keyOf = (n, kind, id) => `circuit ${n} ${kind} ${id}`;
/** {circuit, kind, id, thing} of such a key, or null. ``kind``: part, net or block. */
export function chosenIn(circuits, key) {
  const m = /^circuit (\d+) (part|net|block) (.+)$/s.exec(key ?? ""); const c = m && circuits?.[Number(m[1])];
  if (!c) return null;
  const thing = m[2] === "part" ? c.parts.find((p) => p.ref === m[3]) : m[2] === "net" ? c.nets.find((x) => x.net === m[3]) : c.blocks.find((b) => b.name === m[3]);
  return thing ? { circuit: c, n: Number(m[1]), kind: m[2], id: m[3], thing } : null;
}
/** The references that a chosen component, wire or group is about. */
export const refsOf = (at) => (!at ? [] : at.kind === "part" ? [at.id] : at.kind === "net" ? [...new Set(at.thing.ends.map((e) => e.ref))] : at.thing.parts);

const plain = (t) => String(t).toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
/** The part of the design's own list that a hand-wired component is: the one line that carries its number. */
export function lineOf(part, parts) {
  const say = plain(part.value || part.ref); if (say.length < 4) return null;
  const hits = parts.filter((p) => ` ${plain(`${p.name} ${p.number ?? ""}`)} `.includes(` ${say} `));
  return hits.length === 1 ? hits[0] : null;
}
/** Which bodies of the model to light: on its own board each body carries the reference; else the line of the parts list it is. */
export function bodiesOf(at, { units, onBoard, parts }) {
  const refs = new Set(refsOf(at));
  if (onBoard) return units.filter((u) => refs.has(u));
  return at.circuit.parts.filter((p) => refs.has(p.ref)).flatMap((p) => lineOf(p, parts)?.bodies ?? []);
}

/** The copper of one wire on a board, in the board's own millimetres. */
const same = (a, b) => String(a ?? "").replace(/^\//, "") === String(b ?? "").replace(/^\//, ""); // a wire on the top sheet is "/+5V" in one file and "+5V" in another
export const copperOf = (board, net) => (!board || !net ? null : { tracks: board.tracks.filter((t) => same(t.net, net)), vias: board.vias.filter((v) => same(v.net, net)) });

const FLAT = /MountingHole|TestPoint|Fiducial|Logo|NetTie|SolderJumper|Symbol:/i;
/** What a board carries besides the shapes that are published: {ref, box, high, under}, in millimetres. How high such a part is nobody says; it is drawn low, a third as high as it is wide. */
export const blocksOf = (board) => (board?.parts ?? []).filter((p) => p.box && !FLAT.test(p.footprint ?? "")).map((p) => { const [w, d] = [p.box[2] - p.box[0], p.box[3] - p.box[1]]; return { ref: p.ref, box: p.box, under: p.layer === "B.Cu", high: Math.min(5, Math.max(0.5, Math.min(w, d) * 0.3)) }; });

/** How the power runs, as lines of steps from each socket: [[{ref, net}, ...]]. A branch begins again at the wire it leaves. */
export function runsOf(way) {
  const lines = [];
  for (const s of way) {
    const line = s.after && lines.find((l) => l.at(-1).net === s.after);
    if (line) line.push({ ref: s.by, net: s.net });
    else lines.push(s.after ? [{ ref: null, net: s.after }, { ref: s.by, net: s.net }] : [{ ref: s.by, net: s.net }]);
  }
  return lines;
}
