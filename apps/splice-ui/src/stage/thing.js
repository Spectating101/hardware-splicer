/**
 * A device as its file describes it: which bodies are one part, what covers them, what moves, what shines, where it is joined and what runs in its leads.
 * It knows no device: every word comes out of the file (``extras``), and is held to the device's map by the caller.
 */
import * as THREE from "three";

const said = (o) => o.userData ?? {};
/** What a body belongs to: its own word, else that of what it hangs on; "" is the case. */
export function partOf(o, root) { for (let n = o; n && n !== root.parent; n = n.parent) if (said(n).module) return said(n).module; return ""; }
const flagged = (o, root, key) => { for (let n = o; n && n !== root.parent; n = n.parent) if (said(n)[key] != null) return said(n)[key]; return undefined; };
const v3 = (a) => new THREE.Vector3(...a);
const named = (mesh, word) => [mesh.material].flat().some((m) => (m?.name ?? "").replace(/^hs-part[ -]/, "").toLowerCase().startsWith(word));

/** A clear wall as it is seen: a file marks its inner faces (COLOR_0 green), and drawn too they would make every pane double. The whole body stays under ``geometry.userData.whole``, for a cut through it. */
export function outside(geometry) {
  const c = geometry.attributes.color; if (!c) return geometry; const at = geometry.index; const n = at ? at.count : geometry.attributes.position.count; const keep = [];
  for (let i = 0; i < n; i += 3) { const v = [0, 1, 2].map((k) => (at ? at.getX(i + k) : i + k)); if (!v.every((x) => c.getY(x) > 0.5)) keep.push(...v); }
  if (keep.length === n) return geometry; const got = new THREE.BufferGeometry(); for (const [name, a] of Object.entries(geometry.attributes)) got.setAttribute(name, a); got.morphAttributes = geometry.morphAttributes; got.morphTargetsRelative = geometry.morphTargetsRelative; got.setIndex(keep); got.userData = { ...geometry.userData, whole: geometry }; return got;
}

/**
 * ``gltf`` as the loader gives it. Gives {root, parts, covers, clear, liquids, lit, slides, runs, turns, danger, lids, clips, rails, feeds, says, assumed}.
 * ``parts``: Map of id to {id, meshes, tops, out, contacts, clips, lit, warm}; ``tops`` are the nodes to take hold of when it leaves.
 */
export function readThing(gltf) {
  const root = gltf.scene; const whole = gltf.parser?.json?.asset?.extras ?? gltf.asset?.extras ?? {};
  const parts = new Map(); const covers = []; const lids = []; const clear = []; const liquids = []; const lit = []; const slides = []; const runs = []; const turns = []; const danger = whole.danger ?? null; const never = new Set(danger?.modules ?? []);
  const part = (id) => { if (!parts.has(id)) parts.set(id, { id, meshes: [], tops: [], out: null, contacts: [], clips: [], lit: [], warm: [] }); return parts.get(id); };
  root.updateMatrixWorld(true); const up = root.matrixWorld.clone().invert(); const own = (o) => up.clone().multiply(o.matrixWorld).invert(); // from the device's metres into the frame of a body, which may carry a scale
  root.traverse((o) => {
    const id = partOf(o, root); const x = said(o); if (never.has(id)) { o.visible = false; return; } // what is never opened is not drawn, whatever the file holds
    if (x.turns?.axis) turns.push({ node: o, axis: v3(x.turns.axis).normalize(), ratio: x.turns.ratio ?? 1, by: x.turns.by ?? "", rest: o.quaternion.clone() });
    if (x.out?.length && id) part(id).out = x.out.map(v3);
    for (const c of x.contacts ?? []) if (id) part(id).contacts.push({ ...c, needs: (c.is ?? (c.gives ? "offers" : "needs")) === "needs", node: o, at: v3(c.at).applyMatrix4(own(o)), dir: v3(c.dir ?? [0, 0, 1]).transformDirection(own(o)), d: c.d ?? 0.004, pins: (c.pins ?? []).map(([name, p]) => ({ name, at: v3(p).applyMatrix4(own(o)) })) });
    for (const r of x.runs ?? []) if (r.at?.length > 1) runs.push({ ...r, node: o, frame: own(o), part: id, at: r.at.map(v3), d: r.d > 0.05 ? r.d / 1000 : r.d ?? 0.0012 }); // the first files had the width in millimetres
    if (x.slides?.node) slides.push({ ...x.slides, mesh: o });
    if (!o.isMesh) return;
    if (named(o, "glass") || named(o, "clear")) o.geometry = outside(o.geometry);
    if (flagged(o, root, "cover") && named(o, "glass")) { covers.push({ mesh: o, part: id }); return; }
    if (named(o, "glass") || named(o, "clear")) clear.push(o); else if (named(o, "liquid")) liquids.push(o);
    const glow = flagged(o, root, "glow");
    if (named(o, "lit") || glow?.colour) { const l = { mesh: o, part: id, colour: new THREE.Color(glow?.colour ?? 0xffffff), power: glow?.power ?? 1, clip: glow?.with ?? null, own: !glow?.colour }; lit.push(l); if (id) part(id).lit.push(l); }
    if (id && flagged(o, root, "heats")) part(id).warm.push(o); // gets warm when its motor is held fast
    if (id) part(id).meshes.push(o); if (flagged(o, root, "cover") && !danger) lids.push(o); // an opaque cover comes off with the shell; one that has to stay shut never does
  });
  // the nodes to take hold of: the highest one of a part on each branch
  root.traverse((o) => { const id = said(o).module; if (id && parts.has(id) && (!o.parent || partOf(o.parent, root.parent ?? root) !== id)) parts.get(id).tops.push(o); });
  const rails = new Map(); // a clip that is nothing but the way of a part, from one stop to the other: never played, only looked up
  for (const clip of gltf.animations ?? []) if (said(clip).by === "way" && said(clip).module) rails.set(said(clip).module, clip);
  const clips = (gltf.animations ?? []).filter((clip) => !said(clip).by).map((clip) => {
    const belongs = said(clip).module ?? [...parts.keys()].filter((id) => id && clip.name.startsWith(id)).sort((a, b) => b.length - a.length)[0] ?? "";
    if (belongs) part(belongs).clips.push(clip.name);
    return { clip, part: belongs };
  });
  return { root, parts, covers, clear, liquids, lit, slides, runs, turns, danger, lids, clips, rails, feeds: whole.feeds ?? null, says: whole.says ?? "", assumed: whole.assumed ?? [], open: whole.inside ?? null };
}

/**
 * Whether a part runs where it is: in its device while what feeds it is there, outside only when something feeds it. ``out``: the parts taken out, ``fed``: those fed outside.
 * ``pulled``: the parts whose plug is out, ``rest``: what HS says of the device then. Only "works" lets the rest run on; whatever else it says, or if it does not know, it stands.
 */
export function runsNow(thing, id, { out = new Set(), fed = new Set(), still = false, pulled = new Set(), rest = "" } = {}) {
  if (out.has(id)) return fed.has(id);
  if (pulled.size && (pulled.has(id) || rest !== "works")) return false;
  return !still && !(thing.feeds && out.has(thing.feeds));
}

/** Where a need joins that the map names no contact for: the free end of the part's own lead, for that is what one has in the hand. */
export function leadEnd(part, runs) {
  const r = runs.find((x) => x.part === part?.id && (x.is === "motor" || x.is === "supply") && x.to === part.id); if (!r) return null;
  const body = new THREE.Box3(); part.meshes.forEach((m) => body.expandByObject(m)); const ends = [[r.at[0], r.at[1]], [r.at.at(-1), r.at.at(-2)]].map(([p, q]) => ({ p, q, far: body.distanceToPoint(p.clone().applyMatrix4(r.frame).applyMatrix4(r.node.matrixWorld)) }));
  const [end] = ends.sort((a, b) => b.far - a.far); return { by: "", needs: true, node: r.node, at: end.p.clone().applyMatrix4(r.frame), dir: end.p.clone().sub(end.q).normalize().transformDirection(r.frame), d: r.d, pins: [] };
}

/** Turns what is meant to turn, each about its own axle: ``turns`` of the file, ``by`` how many turns of its first one. */
const turned = new THREE.Quaternion();
export function turnTo(turns, by) { for (const t of turns) t.node.quaternion.copy(t.rest).multiply(turned.setFromAxisAngle(t.axis, (by % (1 / (t.ratio || 1))) * t.ratio * 2 * Math.PI)); }

/** The two places of a contact at which a meter's probes stand: what is asked about and its ground, or the first two. By the contact's own words only; null where the file draws no such places. */
export function pinsOf(part, by, needs) {
  const c = (part?.contacts ?? []).find((x) => x.needs === needs && x.by?.toLowerCase() === by?.toLowerCase() && x.pins.length > 1); if (!c) return null;
  const ground = c.pins.find((p) => /^ground\b/i.test(p.name)); const first = c.pins.find((p) => p !== ground);
  return { node: c.node, pins: [first, ground ?? c.pins.find((p) => p !== first)] };
}

/** The way of a hand: from where the part sits, through the points of the file, or up and forward where it says nothing. */
export const wayOut = (part, size) => [new THREE.Vector3(), ...(part.out?.length ? part.out : [new THREE.Vector3(0, size.y * 0.9, 0), new THREE.Vector3(0, size.y * 1.05, size.z * 0.9)])];

/** The contact at which a need or an offer of the map stands: by its own words, else the only one there is. */
export function contactOf(part, by, needs) {
  const mine = (part?.contacts ?? []).filter((c) => c.needs === needs);
  return mine.find((c) => c.by && by && c.by.toLowerCase() === by.toLowerCase()) ?? (mine.length === 1 ? mine[0] : null);
}
