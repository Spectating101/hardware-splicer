/**
 * A whole made of parts, and the way its parts come together: each from where it is taken, along a way in the air, to its place. The same way backwards takes any whole apart again.
 * What a body is and where it comes from is said by the caller; nothing is guessed from its name, and nothing here knows what the whole is for.
 */
import * as THREE from "three";
import { toCreasedNormals } from "three/examples/jsm/utils/BufferGeometryUtils.js";

const smooth = (x) => { const k = Math.min(1, Math.max(0, x)); return k * k * (3 - 2 * k); };
const ROW = 0.42; // metres: how wide one column is of the table on which the rest lies
const HAND = 0.42; // how much of the whole time one part is on its way

/** The bodies of a model in HS's own form: nodes "whole/label/material", upright in z, in millimetres. Gives Map of label to its meshes, in metres and upright in y. */
export function bodiesOf(gltf) {
  const got = new Map(); const turn = new THREE.Matrix4().makeRotationX(-Math.PI / 2).scale(new THREE.Vector3(0.001, 0.001, 0.001)); gltf.scene.updateMatrixWorld(true);
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return; const label = String(o.userData?.name ?? o.name).split("/")[1]; if (!label) return;
    const flat = o.geometry.clone().applyMatrix4(turn.clone().multiply(o.matrixWorld)); const geometry = flat.attributes.normal ? flat : toCreasedNormals(flat, 0.6);
    const mesh = new THREE.Mesh(geometry, o.material); mesh.name = o.name; if (!got.has(label)) got.set(label, []); got.get(label).push(mesh);
  });
  return got;
}

/** The same out of a file in the stage's own form (thing.js): Map of module to its bodies, each keeping its place in the whole, its leads and what turns on it. */
export function piecesOf(thing) {
  thing.root.updateMatrixWorld(true); const back = thing.root.matrixWorld.clone().invert(); const depth = (o) => { let n = 0; for (let p = o; p; p = p.parent) n += 1; return n; };
  const tops = [...thing.parts.values()].filter((p) => p.id).flatMap((p) => p.tops.map((top) => ({ id: p.id, top }))).sort((a, b) => depth(b.top) - depth(a.top)); const got = new Map();
  for (const { id, top } of tops) { const frame = new THREE.Group(); back.clone().multiply(top.parent.matrixWorld).decompose(frame.position, frame.quaternion, frame.scale); frame.add(top); if (!got.has(id)) got.set(id, []); got.get(id).push(frame); }
  return got;
}

/**
 * The parts by where they come from, in the order in which they set out: ``bodies`` is [{label, name, from: {kind: "device", key, part?} | {kind: "own"|"buy"|"make"|"none"|"unsaid"}, ntd}].
 * Old things first, then what one has, what is made, what is bought; then what is in no line of the parts list; what nobody has said anything of comes last and is called so.
 */
export function groupsOf(bodies) {
  const order = ["device", "own", "make", "buy", "none", "unsaid"]; const by = new Map();
  for (const b of bodies) { const from = b.from ?? { kind: "unsaid" }; const id = from.kind === "device" ? `device ${from.key}` : from.kind; if (!by.has(id)) by.set(id, { id, kind: from.kind, key: from.key ?? null, bodies: [] }); by.get(id).bodies.push(b); }
  return [...by.values()].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
}

/** When each part sets out and arrives, as shares of the whole time. It is an order to look at, not the order of building: that one stands in the instructions. */
export function times(count) { return Array.from({ length: count }, (_, i) => { const at = count > 1 ? (i / (count - 1)) * (1 - HAND) : 0; return [at, at + HAND]; }); }

/** How far a part is on its way when the whole is ``k`` of the way together: 0 where it comes from, 1 in its place. */
export const wayAt = ([from, to], k) => smooth((k - from) / (to - from));

/**
 * What comes from no old thing lies beside, as on a table: each group in rows of its own, the groups in two columns, so that nothing lies on what belongs to another.
 * ``groups``: [[{key, w, d}]], how wide and deep each thing is; gives Map of key to the middle of its place, [x, z], all in metres from one corner.
 */
export function table(groups) {
  const columns = [0, 1].map(() => ({ end: 0, wide: 0, at: [] }));
  for (const list of groups) {
    const c = columns[1].end < columns[0].end ? columns[1] : columns[0]; let [x, z, deep] = [0, c.end, 0];
    for (const { key, w, d } of list) { if (x && x + w > ROW) { z += deep + 0.03; x = 0; deep = 0; } c.at.push([key, x + w / 2, z + d / 2]); x += w + 0.03; deep = Math.max(deep, d); c.wide = Math.max(c.wide, x); }
    c.end = z + deep + 0.07;
  }
  return new Map(columns.flatMap((c, i) => c.at.map(([key, x, z]) => [key, [x + (i ? columns[0].wide + 0.05 : 0), z]])));
}

/**
 * Puts a whole together in ``room``. ``made``: Map of bodiesOf or piecesOf, ``bodies``: as for groupsOf, ``starts(group)``: where in the room a group comes from, for all that comes from no old thing the one corner of the table where it begins, ``at``: where the whole stands, ``scale``: units of the room in a metre.
 * Gives {set(k), stand, size, box, places(): where each group lies as long as something of it still does, groups, dispose()}.
 */
export function assembly(world, { made, bodies, starts, at, scale }) {
  const stand = new THREE.Group(); stand.scale.setScalar(scale); world.add(stand); const whole = new THREE.Box3(); const known = bodies.filter((b) => made.has(b.label)); const groups = groupsOf(known);
  for (const list of made.values()) for (const m of list) { m.updateMatrixWorld(true); whole.expandByObject(m); }
  const low = whole.min.y; const middle = whole.getCenter(new THREE.Vector3()); stand.position.set(at.x - middle.x * scale, at.y - low * scale, at.z - middle.z * scale); stand.updateMatrixWorld(true);
  const boxOf = (b) => made.get(b.label).reduce((box, m) => box.expandByObject(m), new THREE.Box3());
  // what stands lowest sets out first, so that nothing waits in the air for what carries it
  const all = groups.flatMap((g) => g.bodies.map((b) => ({ g, b, box: boxOf(b) }))); const when = new Map([...all].sort((p, q) => p.box.min.y + p.box.max.y - q.box.min.y - q.box.max.y).map((p, i, l) => [p, times(l.length)[i]]));
  const lies = table(groups.filter((g) => g.kind !== "device").map((g) => all.filter((o) => o.g === g).map((o) => { const s = o.box.getSize(new THREE.Vector3()); return { key: o, w: Math.max(s.x, 0.02), d: Math.max(s.z, 0.02) }; })));
  const parts = all.map((one) => {
    const { g, b, box } = one;
    const hold = new THREE.Group(); hold.name = b.label; made.get(b.label).forEach((m) => { if (m.isMesh) m.castShadow = m.receiveShadow = true; hold.add(m); }); stand.add(hold);
    const mid = box.getCenter(new THREE.Vector3()); const size = box.getSize(new THREE.Vector3());
    const start = starts(g, b); const own = start.isVector3 ? start : start.at; const from = stand.worldToLocal(own.clone()).sub(mid);
    if (lies.has(one)) { const [x, z] = lies.get(one); from.x += x; from.y += size.y / 2; from.z += z; }
    const top = Math.max(from.y, 0) + whole.max.y - low + size.y; const way = new THREE.CatmullRomCurve3([from, new THREE.Vector3(from.x * 0.75, top, from.z * 0.75), new THREE.Vector3(0, top * 0.6, 0), new THREE.Vector3()], false, "centripetal");
    return { g, b, hold, way, when: when.get(one), mid, size };
  });
  const missing = bodies.filter((b) => !made.has(b.label)); let far = 0;
  parts.forEach((p) => p.hold.position.copy(p.way.getPoint(0))); stand.updateMatrixWorld(true); // where each group lies before it sets out: over its far edge its name covers none of it
  const homes = groups.map((g) => { const box = new THREE.Box3(); parts.filter((p) => p.g === g).forEach((p) => box.expandByObject(p.hold)); const at = box.getCenter(new THREE.Vector3()); return { g, at: at.set(at.x, box.max.y, box.min.z) }; });
  return {
    stand, groups, parts, missing, size: whole.getSize(new THREE.Vector3()).multiplyScalar(scale), box: new THREE.Box3().setFromObject(stand),
    /** ``k``: 0 all where it comes from, 1 all together; gives which parts are on their way. */
    set(k) { far = k; const going = []; for (const p of parts) { const w = wayAt(p.when, k); p.hold.position.copy(p.way.getPoint(w)); if (w > 0 && w < 1) going.push(p.b); } stand.updateMatrixWorld(true); return going; },
    places() { return homes.map(({ g, at }) => ({ id: g.id, at: parts.some((p) => p.g === g && wayAt(p.when, far) < 0.2) ? at : null })); },
    dispose() { stand.traverse((o) => { o.geometry?.dispose(); }); stand.removeFromParent(); },
  };
}
