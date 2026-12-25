/**
 * Old devices, whole, of clear glass, running. One part at a time can be taken out: the device stops, the part comes out along the way of a hand and hangs in front, and a lead from
 * another device reaches it, or turns red. What it does then is HS's answer and nothing else: ``run.js`` plays it, and without one the part stands still.
 * No device is known here: ``thing.js`` reads the file, the caller brings HS's joins.
 */
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { clear, glass, liquid } from "./glass.js";
import { axisOf } from "./law.js";
import { across, COLOUR, flow, probes, spark, ways } from "./leads.js";
import { momentAt, moves, now as nowOf, sweepOf, turnOf, wayOf } from "./run.js";
import { roomOf, SCALE } from "./room.js";
import { sound } from "./sound.js";
import { contactOf, leadEnd, pinsOf, readThing, runsNow, turnTo, wayOut } from "./thing.js";
import { assembly, bodiesOf, piecesOf } from "./together.js";

const smooth = (x) => { const k = Math.min(1, Math.max(0, x)); return k * k * (3 - 2 * k); };
const FED = { runs: 1, holds: 0.28, beyond: 1 }; // how much shines of a part that is fed, by HS's word; everything else is dark
const HOME = [-0.62, 0.47, 1]; // where one stands at first
const COMES = 1500; // milliseconds from its place to where it hangs

/** A soft halo over a part: what one points at. */
const halo = () => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { on: { value: 0 }, colour: { value: new THREE.Color(0.55, 0.78, 1.1) } },
  vertexShader: "#include <common>\n#include <morphtarget_pars_vertex>\nvarying vec3 vN, vP; void main() {\n#include <beginnormal_vertex>\n#include <morphnormal_vertex>\n#include <begin_vertex>\n#include <morphtarget_vertex>\nvN = normalize(normalMatrix * objectNormal); vec4 p = modelViewMatrix * vec4(transformed, 1.0); vP = -p.xyz; gl_Position = projectionMatrix * p; gl_Position.z -= 0.0004 * gl_Position.w; }",
  fragmentShader: "uniform float on; uniform vec3 colour; varying vec3 vN, vP; void main() { float f = pow(1.0 - abs(dot(normalize(vN), normalize(vP))), 2.0); gl_FragColor = vec4(colour * on * (0.03 + 0.42 * f), 1.0); }" });

/**
 * ``things``: [{key, url}], or a file that is read already. ``tell(s)`` hears every picture: {over, held, places}. ``onFeed()``: somebody took hold of the glowing place where the part asks for power (``call``). ``shy(key, part)``: a clear part that a hand reaches through, a door for one, when something lies behind it. ``onPick(key, part)``: a part was clicked, or null for nothing.
 * Gives {take(key, part), along(part), back(), join({key, part, by, need, state, piece}, run), view(name), casing(on), run(on), dispose, still}.
 */
export async function show(el, { things, tell = () => {}, onPick = () => {}, shy = () => false, onFeed = () => {}, still = false }) {
  const loader = new GLTFLoader(); loader.setMeshoptDecoder(MeshoptDecoder);
  const files = await Promise.all(things.map((t) => t.file ?? loader.loadAsync(t.url)));
  const room = roomOf(el); const { scene } = room; let gone = false;
  const flare = new THREE.PointLight(0xffffff, 0, 3, 1.8); scene.add(flare); const glowing = halo(); const wanting = [0, 1].map(() => spark(scene, COLOUR.supply)); // where a part that hangs in front asks for power
  const hot = spark(scene, COLOUR.refused); const cinder = new THREE.PointLight(0xff3014, 0, 2.4, 1.4); scene.add(cinder); // the heat of a coil that is held fast, also where a plate stands before it
  /** A file as it stands in this room: its glass, its clear walls, what shines, what moves, the light in its leads. ``as``: the room, or the same with another brightness. */
  const dress = (gltf, key, light = room) => {
    const thing = readThing(gltf); const { root } = thing; const stand = new THREE.Group(); stand.scale.setScalar(SCALE); stand.add(root); room.world.add(stand); stand.updateMatrixWorld(true);
    thing.covers.forEach(({ mesh }) => glass(mesh, light)); thing.clear.forEach((m) => { m.material = clear(light, m.material.color?.getHex?.() ?? 0x9fb8cc); m.castShadow = false; m.renderOrder = 12; }); thing.liquids.forEach((m) => { m.material = liquid(light, m.material.color); m.castShadow = false; m.renderOrder = 10; });
    root.traverse((o) => { if (o.isMesh && !o.material.isShaderMaterial) { o.castShadow = o.receiveShadow = true; for (const t of [o.material.map, o.material.normalMap, o.material.roughnessMap]) if (t) t.anisotropy = 16; } });
    for (const l of thing.lit) { l.mesh.castShadow = false; const m = l.mesh.material = l.mesh.material.clone(); if (!l.own || m.emissive?.getHex() === 0) m.emissive = l.colour.clone(); l.most = (m.emissiveIntensity || 1) * 2.6 * l.power; l.at = 0; }
    const mixer = new THREE.AnimationMixer(root); const acts = thing.clips.map(({ clip, part }) => { const a = mixer.clipAction(clip); a.play(); return { a, part, name: clip.name, pace: 1, sweep: sweepOf(clip), load: 0, v: 0 }; });
    // how a sliding picture goes on past its edge is the file's word: a belt repeats, a sheet ends
    const slides = thing.slides.flatMap((s) => { const node = root.getObjectByName(THREE.PropertyBinding.sanitizeNodeName(s.node)); const map = s.mesh.material?.map; return node && map ? [{ ...s, by: node, map, maps: [map, s.mesh.material.normalMap, s.mesh.material.roughnessMap].filter(Boolean) }] : []; });
    const leads = ways(thing.runs, light.dim);
    return { key, thing, stand, mixer, acts, slides, leads, size: new THREE.Vector3() };
  };
  const all = files.map((gltf, i) => dress(gltf, things[i].key));
  // the largest thing that shines and moves carries a light with it: it is seen on what it passes
  const ember = new THREE.PointLight(0xffd9ab, 0, 3, 1.5); scene.add(ember); const rides = (t, mesh) => t.thing.clips.some(({ clip }) => clip.tracks.some((k) => { const n = t.thing.root.getObjectByName(k.name.slice(0, k.name.lastIndexOf("."))); for (let p = mesh; p; p = p.parent) if (p === n) return true; return false; }));
  const shining = all.flatMap((t) => t.thing.lit.filter((l) => rides(t, l.mesh)).map((l) => ({ l, long: new THREE.Box3().setFromObject(l.mesh).getSize(new THREE.Vector3()).length() }))).sort((a, b) => b.long - a.long)[0]?.l ?? null;
  // side by side, each at its own size, the widest first
  const boxes = all.map((t) => new THREE.Box3().setFromObject(t.stand)); let x = 0; const whole = new THREE.Box3();
  all.forEach((t, i) => { const b = boxes[i]; b.getSize(t.size); t.stand.position.set(x - b.min.x, -b.min.y, -(b.min.z + b.max.z) / 2); x += t.size.x + 0.5; t.stand.updateMatrixWorld(true); whole.union(b.setFromObject(t.stand)); });
  if (!all.length) whole.set(new THREE.Vector3(-1.5, 0, -1.5), new THREE.Vector3(1.5, 1, 1.5)); // nothing old on the stage: only what is put together
  const middle = whole.getCenter(new THREE.Vector3()).x; all.forEach((t) => { t.stand.position.x -= middle; t.stand.updateMatrixWorld(true); }); whole.min.x -= middle; whole.max.x -= middle;
  { const big = [...all].sort((a, b) => b.size.length() - a.size.length())[0]; room.light(whole, big ? new THREE.Box3().setFromObject(big.stand) : whole); }

  // what goes the longest way in the largest thing: the lamp goes with it
  const works = (() => {
    let best = null; const t = [...all].sort((a, b) => b.size.length() - a.size.length())[0];
    for (const { clip } of t?.thing.clips ?? []) for (const k of clip.tracks) if (k.name.endsWith(".position")) { const node = t.thing.root.getObjectByName(k.name.slice(0, -9)); if (!node) continue; const b = new THREE.Box3(); for (let i = 0; i < k.values.length; i += 3) b.expandByPoint(new THREE.Vector3(k.values[i], k.values[i + 1], k.values[i + 2])); const long = b.getSize(new THREE.Vector3()).length(); const body = new THREE.Box3().setFromObject(node); if (!body.isEmpty() && (!best || long > best.long)) best = { long, node, t, off: body.getCenter(new THREE.Vector3()).setY(body.min.y + 0.28).setZ(body.max.z + 0.55).sub(node.getWorldPosition(new THREE.Vector3())) }; }
    return best;
  })();
  let playing = null; // what HS worked out for the part that hangs in front: {run, since}
  let held = null; let lead = null; let over = null; let running = true; let cased = true; let wasStill = false;
  // what the window is set to: a body that bends has the bounds of all its shapes at once, so it does not count
  const solid = all.flatMap((t) => { const got = []; t.stand.traverse((o) => { if (!o.isMesh || o.renderOrder === 6 || o.morphTargetInfluences) return; o.geometry.boundingBox ?? o.geometry.computeBoundingBox(); const b = o.geometry.boundingBox; for (let i = 0; i < 8; i += 1) got.push(new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).applyMatrix4(o.matrixWorld)); }); return got; });
  const see = (dir, fill) => room.seeing(whole, dir, fill, solid); const eye = () => see(HOME);
  const of = (key) => all.find((t) => t.key === key);
  const centre = (part) => { const b = new THREE.Box3(); part.meshes.forEach((m) => b.expandByObject(m)); return b; };
  /** Takes the bodies of a part out of the tree without moving them, and leaves behind what belongs to others. */
  function lift(t, part) {
    const hand = new THREE.Group(); room.world.add(hand); const moved = [];
    for (const top of part.tops) {
      const hold = new THREE.Group(); top.parent.updateWorldMatrix(true, false); top.parent.matrixWorld.decompose(hold.position, hold.quaternion, hold.scale); hand.add(hold);
      const others = []; top.traverse((o) => { const m = o.userData.module; if (o !== top && m && m !== part.id && !others.some((x) => isUnder(o, x.o))) others.push({ o, from: o.parent, at: [o.position.clone(), o.quaternion.clone(), o.scale.clone()] }); });
      others.forEach(({ o }) => t.stand.attach(o)); moved.push({ top, from: top.parent, hold, others }); hold.add(top); // its own place in it stays, so its clip goes on
    }
    return { hand, moved };
  }
  const isUnder = (o, up) => { for (let n = o.parent; n; n = n.parent) if (n === up) return true; return false; };
  function put({ hand, moved }) { for (const m of moved) { m.from.add(m.top); m.others.forEach(({ o, from, at }) => { from.add(o); o.position.copy(at[0]); o.quaternion.copy(at[1]); o.scale.copy(at[2]); }); } hand.removeFromParent(); }

  const mean = (v) => (Array.isArray(v) ? (v[0] + v.at(-1)) / 2 : v ?? 0);
  // what a person does with it: the volts turned to (null: what the supply gives), a hand on it, the clock slowed down
  let hands = { volts: null, holds: null, slow: 1 }; const fresh = () => ({ volts: null, holds: null, slow: 1 });
  // parts that are joined stay out while another one is fetched: smaller, at the side, each with its lead and HS's answer for it
  const kept = [];
  /** Does something with a kept part as if it were the one in front. */
  const as = (h, f) => { const was = [held, lead, playing, hands]; held = h; lead = h.lead; playing = h.playing; hands = h.hands; try { return f(); } finally { if (!held) kept.splice(kept.indexOf(h), 1); h.lead = lead; h.playing = playing; [held, lead, playing, hands] = was; } };
  const aside = () => { Object.assign(held, { lead, playing, hands: fresh() }); kept.push(held); held = null; lead = null; playing = null; };
  const forward = (h) => { kept.splice(kept.indexOf(h), 1); held = h; lead = h.lead; playing = h.playing; hands = fresh(); };
  const meter = probes(room.world); let touched = null; const ear = sound(); let pulled = { key: null, parts: new Set(), rest: "" };
  /** Begins what HS worked out; an axis with a law goes on from where it stands. */
  const begin = (run, from = null) => { playing = run ? { run, since: 0, axis: run.law ? axisOf(run.law, { driver: run.state === "one_way" ? null : run.state, x: from ?? 0 }) : null } : null; };
  const unjoin = () => { lead?.line.dispose(); lead = null; playing = null; hands.holds = null; };
  /** Another part of the same device comes along: it flies to where it sat beside the first, and what of it rides on the first one rides on it again. */
  function along(id) {
    const part = held?.t.thing.parts.get(id); if (!part?.tops.length || held.part.id === id || held.also.some((x) => x.part === part)) return;
    const got = lift(held.t, part); const riding = [];
    for (const m of got.moved) for (const mine of held.moved) { const i = mine.others.findIndex((x) => x.o === m.top); if (i >= 0) riding.push({ m, ...mine.others.splice(i, 1)[0] }); }
    held.also.push({ part, ...got, riding, at: performance.now(), k: 0 }); held.t.leads.filter((l) => l.part === id).forEach((l) => { l.u.dim = { value: 1 }; }); room.wake();
  }
  const settle = (x) => { for (const r of x.riding) { r.from.add(r.o); r.o.position.copy(r.at[0]); r.o.quaternion.copy(r.at[1]); r.o.scale.copy(r.at[2]); } x.moved = x.moved.filter((m) => !x.riding.some((r) => r.m === m)); x.riding = []; };
  const putAll = (h) => { h.undo?.forEach((f) => f()); if (h.rail) { h.rail.stop(); h.acts.forEach((x) => { x.c.a.enabled = true; }); } h.also.forEach((x) => { settle(x); put(x); }); put(h); };
  function take(key, id, keep = false) {
    point(null);
    if (held) { if (held.key === key && held.part.id === id && !held.leaving) return; if (keep && lead && !held.leaving) aside(); else { unjoin(); putAll(held); held = null; } }
    const again = kept.find((h) => h.key === key && h.part.id === id); if (again && !again.leaving) { forward(again); room.wake(); return; } if (again) as(again, () => { putAll(held); held = null; });
    const t = of(key); const part = t?.thing.parts.get(id); if (!part?.tops.length) return;
    const box = centre(part); const mid = box.getCenter(new THREE.Vector3()); const size = box.getSize(new THREE.Vector3()); const got = lift(t, part);
    const way = wayOut(part, t.size.clone().divideScalar(SCALE)).map((p) => p.clone().multiplyScalar(SCALE));
    held = { key, t, part, ...got, mid, size, way: new THREE.CatmullRomCurve3(way, false, "centripetal"), also: [], acts: t.acts.filter((c) => c.part === id).map((c) => ({ c, sweep: sweepOf(c.a.getClip()), turn: turnOf(c.a.getClip()), was: c.a.time })), at: performance.now(), k: still || room.soft ? 1 : 0, leaving: false, front: 1, centre: new THREE.Vector3() };
    { const first = held.acts.find((x) => x.sweep); held.share = held.home = first ? first.sweep.shareAt(first.was) : 0; }
    held.warm = part.warm.map((m) => { const was = m.material; m.material = was.clone(); m.material.emissive = new THREE.Color(0xff2408); m.material.emissiveMap = null; m.material.emissiveIntensity = 0; held.undo = [...(held.undo ?? []), () => { m.material.dispose(); m.material = was; }]; return m.material; });
    // a clear part in the hand is lit like any other one there, and stands in front of what is out of focus
    for (const m of part.meshes) if (t.thing.clear.includes(m)) { const was = m.material; const mine = clear({ ...room, dim: { value: 1 } }, was.uniforms?.tint?.value.getHex() || 0x9fb8cc); mine.depthWrite = true; m.material = mine; held.undo = [...(held.undo ?? []), () => { mine.dispose(); m.material = was; }]; }
    { const rail = t.thing.rails.get(id); if (rail) { held.rail = t.mixer.clipAction(rail); held.rail.reset().play(); held.rail.timeScale = 0; held.acts.forEach((x) => { x.c.a.enabled = false; }); } } // from here on it goes by its own way
    t.leads.filter((l) => l.part === id).forEach((l) => { l.u.dim = { value: 1 }; }); room.wake(); room.spare(70); room.fly(see([-0.5, 0.42, 1], 0.84), false, 1300);
  }
  const back = (one = false) => {
    if (!held) return; const stay = one ? kept.filter((h) => !h.leaving).at(-1) : null;
    if (stay) { unjoin(); Object.assign(held, { leaving: true, at: performance.now() }); aside(); forward(stay); room.wake(); return; }
    for (const h of [...kept]) if (!h.leaving) as(h, () => { unjoin(); Object.assign(held, { leaving: true, at: performance.now() }); }); unjoin(); held.leaving = true; held.at = performance.now(); room.wake(); room.spare(26); room.fly(eye(), false, 1400); };
  const pieces = new Map(); // drawn pieces by their address: the body, or null where there is none
  /** Joins what hangs in front to what another part gives. ``state``: HS's word on the voltage; ``run``: what HS worked out that it does then; ``piece``: {there, model}, a piece that belongs between them, there or still missing. */
  function join(to, run = null) {
    if (!held || !to) { unjoin(); room.wake(); return; }
    const url = to.piece?.model; if (url && !pieces.has(url)) { pieces.set(url, null); loader.loadAsync(url).then((g) => { pieces.set(url, g.scene); if (lead?.to === to) { const at = playing; join({ ...to }, run); if (at) playing = at; } }).catch(() => {}); }
    const giver = of(to.key)?.thing.parts.get(to.part); const a = contactOf(giver, to.by, false); const b = contactOf(held.part, to.need, true) ?? (to.need ? null : held.end ??= leadEnd(held.part, held.t.thing.runs)); if (b && !b.by) held.end = b;
    const id = `${to.key}/${to.part}/${to.state}/${to.piece ? `${to.piece.there}${Boolean(pieces.get(url))}` : ""}`; if (lead?.id === id) { lead.to = to; if (playing?.run !== run) begin(run, playing?.axis?.x); room.wake(); return; } const from = playing?.axis?.x; unjoin(); if (!a || !b) return; begin(run, from);
    lead = { id, to, key: to.key, state: to.state, a, b, line: across(room.world, room.dim, to.state === "refused", flare, to.piece ? { ...to.piece, drawn: pieces.get(url) } : null) }; room.wake();
  }
  /** What HS says of the kept parts by now: [{key, part, refused, run}]. What is refused turns red and stands, however well it went before. */
  const others = (list) => { for (const x of list) { const h = kept.find((k) => k.key === x.key && k.part.id === x.part && !k.leaving); if (h?.lead) as(h, () => { held.to ??= lead.to; join(x.refused ? { ...held.to, state: "refused" } : held.to, x.refused ? null : x.run); }); } };
  const place = (c) => { c.node.updateWorldMatrix(true, false); const at = c.at.clone().applyMatrix4(c.node.matrixWorld); return { at, dir: c.dir.clone().transformDirection(c.node.matrixWorld) }; };

  // what one points at
  const ray = new THREE.Raycaster(); const mouse = new THREE.Vector2(); let asked = null; let down = null; const shells = [];
  function under(e) {
    const r = room.renderer.domElement.getBoundingClientRect(); mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2); ray.setFromCamera(mouse, room.camera);
    let best = null; let behind = null; for (const t of all) for (const p of t.thing.parts.values()) { if (!p.id) continue; const hit = ray.intersectObjects(p.meshes.filter((m) => m.visible), false)[0]; if (!hit) continue; const one = { far: hit.distance, key: t.key, part: p }; if (t.thing.clear.includes(hit.object) && shy(t.key, p.id)) { if (!behind || one.far < behind.far) behind = one; } else if (!best || one.far < best.far) best = one; }
    return best ?? behind;
  }
  function point(to) {
    if (to?.part === over?.part) return; over = to; for (const s of shells.splice(0)) s.removeFromParent(); room.renderer.domElement.style.cursor = to ? "pointer" : "grab"; glowing.uniforms.on.value = 0;
    for (const m of (to?.part === held?.part ? [] : to?.part.meshes) ?? []) { const s = new THREE.Mesh(m.geometry, glowing); s.raycast = () => {}; s.renderOrder = 15; if (m.morphTargetInfluences) { s.morphTargetInfluences = m.morphTargetInfluences; s.morphTargetDictionary = m.morphTargetDictionary; } m.add(s); shells.push(s); }
    room.wake();
  }
  const dom = room.renderer.domElement; let next = 0;
  /** The two ends of the way of the part in front, in the window: along this line a hand moves it. */
  const ends = () => {
    const clip = (held?.rail ?? held?.acts.find((x) => x.sweep)?.c.a)?.getClip(); if (!clip) return null; let best = null;
    for (const k of clip.tracks) if (k.name.endsWith(".position")) for (let i = 0; i < 3; i += 1) { const v = k.values.filter((_, n) => n % 3 === i); const [lo, hi] = [Math.min(...v), Math.max(...v)]; if (!best || hi - lo > best.hi - best.lo) best = { lo, hi, i, k }; }
    const node = best && held.t.thing.root.getObjectByName(best.k.name.slice(0, -9)) || held.hand.getObjectByName(best?.k.name.slice(0, -9)); if (!node?.parent) return null;
    return [best.lo, best.hi].map((x) => { const p = node.position.clone().setComponent(best.i, x); return room.where(node.parent.localToWorld(p)); });
  };
  const release = () => { if (!hands.holds) return; hands.holds = null; room.controls.enabled = true; };
  const move = (e) => {
    if (hands.holds) { const [p, q] = hands.holds.line; const long = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2; const by = ((e.clientX - hands.holds.x) * (q[0] - p[0]) + (e.clientY - hands.holds.y) * (q[1] - p[1])) / Math.max(1, long); if (Math.abs(by) > 0.004) playing?.axis?.put(hands.holds.from + by * playing.run.law.travel_mm); return; }
    if (e.buttons) return; asked = e;
  }; const leave = () => { asked = null; point(null); };
  dom.addEventListener("pointermove", move); dom.addEventListener("pointerleave", leave);
  // before the camera's own hand: a press on what hangs in front holds it, and the camera stays
  dom.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY];
    // the glowing place asks to be touched, so a touch there does what it promises, whether one presses or pulls
    if (wanting[0].visible) { const r = dom.getBoundingClientRect(); const [x, y] = room.where(wanting[0].position); if (Math.hypot(e.clientX - r.left - x, e.clientY - r.top - y) < 28) { down = null; e.stopImmediatePropagation(); onFeed(); return; } }
    const line = playing?.axis && lead?.line.there && under(e)?.part === held?.part ? ends() : null; if (line) { hands.holds = { x: e.clientX, y: e.clientY, from: playing.axis.x, line }; room.controls.enabled = false; down = null; dom.setPointerCapture?.(e.pointerId); } }, true);
  dom.addEventListener("pointerup", release); dom.addEventListener("pointercancel", release); dom.addEventListener("pointerup", (e) => { if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return; const hit = under(e); onPick(hit?.key ?? null, hit?.part.id ?? null); });

  /** The part in front stands where HS says it stands at this moment, and all that belongs to it (belt, pulleys, cables) with it. */
  function drive(dt, live) {
    const goes = playing && moves(playing.run) && playing.run.tracks.position_mm; const told = live && goes; const t = running ? dt * hands.slow : 0; if (live && playing) playing.since += t;
    const axis = goes ? playing.axis : null; if (told && axis) axis.step(t, { volts: hands.volts ?? mean(playing.run.figures.v), held: Boolean(hands.holds) });
    const s = !playing ? null : axis ? { position: axis.x, current: axis.amps, turns: null, state: axis.state, says: axis.says, volts: axis.volts } : nowOf(playing.run, playing.since);
    // the knock at the end of its way, and the heat of a motor that is held fast: a sign for what HS says, not a temperature
    if (told && axis) { if (axis.state === "end" && held.did === "runs" && !hands.holds) { held.knock = performance.now(); ear.knock(); } held.did = axis.state; }
    const stalled = told && axis && (axis.state === "end" || axis.state === "held") && s.current > 0.05; held.heat = Math.min(1, Math.max(0, (held.heat ?? 0) + dt * hands.slow * (stalled ? 0.45 : -0.35)));
    for (const w of held.warm) w.emissiveIntensity = held.heat * held.heat * 1.5;
    if (told) held.share = s.position / wayOf(playing.run); else { const to = held.leaving ? held.home : goes ? nowOf(playing.run, 0).position / wayOf(playing.run) : held.share; held.share += (to - held.share) * (1 - Math.exp(-dt * 6)); }
    const spins = live && playing && moves(playing.run) && s.turns != null; for (const x of held.acts) if (spins) { if (x.turn) { x.c.a.enabled = true; x.c.a.time = x.turn(s.turns); } } else if (held.rail) held.rail.time = held.share * held.rail.getClip().duration; else if (x.sweep) x.c.a.time = momentAt(x.sweep, held.share);
    return live ? s : null;
  }
  const tilt = new THREE.Quaternion(); const front = new THREE.Vector3(); const right = new THREE.Vector3();
  /** A motor takes most where it turns round. How much the light in a lead of the whole device swells: with the clip of the motor it feeds, as such a device works; no figure of anybody's own. */
  const drawnLoad = (t, w) => { const c = w.is === "motor" ? t.acts.find((x) => x.part === (w.to ?? w.part) && x.sweep) : null; return c ? 0.25 + 0.35 * Math.min(1, Math.abs(c.v) * 3) + 1.5 * c.load : 1; };
  function frame(dt, now) {
    const act = () => { const live = lead && !lead.line.refused && lead.line.there; const does = drive(dt, live); return { h: held, live, does, carries: Boolean(live && (does?.current != null ? does.current > 0.01 : playing && moves(playing.run))) }; }; // whether there is current in it, by HS's answer
    const fronts = [...(held ? [act()] : []), ...[...kept].map((h) => as(h, act))]; const { live = null, does = null } = held ? fronts[0] : {}; const idsOf = (h) => (h.leaving ? [] : [h.part.id, ...h.also.map((x) => x.part.id)]);
    let moving = Boolean(held?.k > 0 && held.k < 1) || Boolean(held && !room.soft) || Boolean(lead) || kept.length > 0;
    for (const t of all) { // a device whose supply feeds something else is dark at home, unless its own board is said to run too
      const here = fronts.filter((f) => f.h.t === t); const mine = here.length > 0; const out = new Set(here.flatMap((f) => idsOf(f.h))); const frontOf = (id) => here.find((f) => idsOf(f.h).includes(id)); const how = { out, fed: new Set(here.filter((f) => f.carries).flatMap((f) => idsOf(f.h))), still: !running || Boolean(lead && t !== held?.t && t.key === lead.key && !lead.to.home), ...(pulled.key === t.key ? { pulled: pulled.parts, rest: pulled.rest } : {}) };
      let any = false; const runs = new Map(); const is = (id) => { if (!runs.has(id)) runs.set(id, mine && out.size && !out.has(id) ? false : runsNow(t.thing, id, how)); return runs.get(id); }; // with a part missing the whole device stands
      for (const c of t.acts) { c.pace += ((is(c.part) && !here.some((f) => f.h.part.id === c.part) ? 1 : 0) - c.pace) * (1 - Math.exp(-dt * 4)); if (c.pace < 0.004) c.pace = 0; c.a.timeScale = room.soft || still ? 0 : c.pace; any ||= c.pace > 0; }
      if (any) t.mixer.update(dt); else if (mine) t.mixer.update(0);
      for (const c of t.acts) if (c.sweep && dt > 0) { const share = c.sweep.shareAt(c.a.time); const v = (share - (c.share ?? share)) / dt; c.share = share; c.load = Math.max(c.load * Math.exp(-dt * 7), Math.min(1, Math.abs(v - c.v) * 2.2)); c.v = v; }
      moving ||= any;
      // with a plug out and HS saying that it works, only less well, it is on but nothing goes: what exactly still goes nobody has said
      const lit = (id) => is(id) || (running && pulled.key === t.key && !(mine && out.size) && !pulled.parts.has(id) && pulled.rest.startsWith("works"));
      for (const s of t.slides) { const v = s.by.position[s.axis]; s.maps.forEach((m) => m.offset.set(v * s.per_m[0], v * s.per_m[1])); }
      for (const l of t.thing.lit) { const clip = l.clip && t.acts.find((c) => c.name === l.clip); const to = here[0]?.h === held && held?.part.id === l.part && hands.does ? FED[hands.does] ?? 0 : clip ? is(l.part) ? clip.pace : 0 : lit(l.part) ? 1 : 0; l.at += (to - l.at) * (1 - Math.exp(-dt * 6)); l.mesh.material.emissiveIntensity = l.most * (0.03 + 0.97 * l.at); }
      for (const w of t.leads) w.want = (w.is === "supply" ? lit(w.from ?? w.part) && lit(w.to ?? w.part) : is(w.from ?? w.part) && is(w.to ?? w.part) && is(w.part)) && !(out.size && mine && !out.has(w.part)) ? drawnLoad(t, w) : here[0]?.h === held && held?.part.id === w.part && hands.does ? FED[hands.does] ?? 0 : frontOf(w.part)?.carries && w.is !== "data" ? Math.min(2, 0.3 + (frontOf(w.part).does?.current ?? 0) * 2.6) : 0; flow(t.leads, dt); moving ||= t.leads.some((w) => w.u.on.value > 0.01);
    }
    if (shining) { shining.mesh.geometry.boundingBox ?? shining.mesh.geometry.computeBoundingBox(); shining.mesh.geometry.boundingBox.getCenter(ember.position).applyMatrix4(shining.mesh.matrixWorld); ember.position.y -= 0.12; ember.distance = whole.max.y * 1.7; ember.intensity = 0.6 * shining.at * room.shaded; }
    if (works && held?.t !== works.t) room.follow(works.node.getWorldPosition(ember.up.clone()).add(works.off));
    for (const h of [...kept]) as(h, () => hang(dt, now, kept.indexOf(h) + 1)); if (made && gather(dt)) moving = true; if (held) hang(dt, now, 0); else if (!made && room.shaded < 1) room.shade(Math.min(1, room.shaded + dt * 1.6));
    { const spot = calling == null || !held || held.leaving ? null : contactOf(held.part, calling, true) ?? (calling ? null : held.end ??= leadEnd(held.part, held.t.thing.runs)); const open = spot ? [spot] : []; // only where something here could feed it
       wanting.forEach((s, i) => { const c = open[i]; const seen = Boolean(c) && held.k > 0.8 && !(lead?.line.there) && !hands.does; s.visible = seen; if (seen) { s.position.copy(place(c).at); s.scale.setScalar(Math.min(1, held.size.length() / 2.2) * (0.17 + 0.03 * Math.sin(now / 260)) * smooth((held.k - 0.8) * 5)); } }); }
    { const heat = held?.warm.length ? held.heat ?? 0 : 0; hot.visible = heat > 0.02; cinder.intensity = 5 * heat * heat; if (hot.visible) { const b = new THREE.Box3(); held.part.warm.forEach((m) => b.expandByObject(m)); b.getCenter(hot.position); cinder.position.copy(hot.position); const s = b.getSize(new THREE.Vector3()).length(); hot.scale.setScalar(s * 1.5); hot.material.opacity = 0.6 * heat * heat; } }
    const draw = (d) => { if (lead) { const [a, b] = [place(lead.a), place(lead.b)]; lead.line.step(dt, a, b, d?.current ?? null); } }; for (const f of fronts) if (f.h !== held && kept.includes(f.h)) as(f.h, () => draw(f.does)); draw(does);
    { const p = touched && (!held || held.k > 0.95) ? touched : null; if (p) p.node.updateWorldMatrix(true, false); meter.step(dt, p?.pins.map((x) => x.at.clone().applyMatrix4(p.node.matrixWorld)) ?? null, right, front.clone().negate()); if (p) moving = true; }
    ear.hear({ share: does?.state === "runs" && playing?.axis ? Math.abs(playing.axis.v) / playing.run.law.mm_s : 0, amps: running ? does?.current ?? 0 : 0 });
    if (asked && now > next && !room.flying) { next = now + 70; const e = asked; asked = null; point(under(e)); }
    if (over && glowing.uniforms.on.value < 0.99) { glowing.uniforms.on.value += (1 - glowing.uniforms.on.value) * (1 - Math.exp(-dt * 14)); moving = true; }
    if (room.soft || still) moving = false; if (moving) wasStill = false; else if (!wasStill) { wasStill = true; room.wake(); }
    // how many points the part in front goes from one picture to the next
    const quick = does?.state === "runs" && playing?.axis ? (Math.abs(playing.axis.v) / playing.run.law.travel_mm) * el.clientWidth * 0.55 * dt * hands.slow : 0;
    room.step(dt, now, !moving, !held && !still, quick);
    const boxOf = (part) => { const b = centre(part); const [xs, ys] = [[], []]; for (let i = 0; i < 8; i += 1) { const [x, y] = room.where(new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z)); xs.push(x); ys.push(y); } return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
    const tag = (part, key) => { const b = centre(part); const c = b.getCenter(new THREE.Vector3()); c.y = b.max.y; return { key, part: part.id, at: room.where(c) }; };
    tell({ over: over ? tag(over.part, over.key) : null, held: held && !held.leaving && held.k > 0.75 ? { ...tag(held.part, held.key), box: boxOf(held.part), needs: [...held.part.contacts.filter((c) => c.needs), ...(held.end ? [held.end] : [])].map((c) => ({ by: c.by, at: room.where(place(c).at) })) } : null, kept: fronts.filter((f) => f.h !== held && !f.h.leaving && f.h.k > 0.75).map((f) => ({ ...tag(f.h.part, f.h.key), amps: f.live ? f.does?.current ?? null : null, refused: Boolean(f.h.lead?.line.refused) })), live: Boolean(live), refused: Boolean(lead?.line.refused), does, probes: touched && (!held || held.k > 0.95) ? meter.names().map((p, i) => ({ name: touched.pins[i].name, at: room.where(p) })) : [],
      pulled: pulled.key ? [...pulled.parts].flatMap((id) => { const x = of(pulled.key)?.thing.parts.get(id); return x?.meshes.length ? [{ part: id, at: tag(x, pulled.key).at }] : []; }) : [],
      made: made ? { k: made.k, t: made.program?.t ?? null, going: made.going?.map((b) => b.alone ?? b.name) ?? [], places: made.a.places().map((p) => ({ id: p.id, at: p.at && room.where(p.at) })) } : null,
      piece: lead?.line.piece ? room.where(lead.line.piece) : null, marks: held && !held.leaving && held.k > 0.75 ? marks.map((m) => { const c = contactOf(of(m.key)?.thing.parts.get(m.part), m.by, false); return { id: m.id, at: c ? room.where(place(c).at) : null }; }) : [] });
  }
  /** Where the part is that was taken out: on its way, or hanging in front, large, turning a little. ``row``: 0 for the one in front, 1 and up for those kept at the side. */
  function hang(dt, now, row) {
    const h = held; const k = room.soft || still ? (h.leaving ? 0 : 1) : Math.min(1, (now - h.at) / COMES); h.k = h.leaving ? 1 - k : k;
    if (h.leaving && k >= 1) { putAll(h); h.acts.forEach((x) => { x.c.a.time = x.was; }); const ids = [h.part.id, ...h.also.map((x) => x.part.id)]; h.t.leads.filter((l) => ids.includes(l.part)).forEach((l) => { l.u.dim = room.dim; }); held = null; if (row || kept.some((x) => !x.leaving)) return;
      all.forEach((t) => { t.stand.position.copy(t.home); t.near = 0; t.moved = false; t.stand.updateMatrixWorld(true); }); room.shade(1); room.focus(0, 0); return; }
    const cam = room.camera; cam.getWorldDirection(front); right.crossVectors(front, cam.up).normalize(); const far = cam.position.distanceTo(room.controls.target) * 0.52; const tall = 2 * far * Math.tan((cam.fov * Math.PI) / 360); const wide = tall * cam.aspect;
    // the device that gives comes forward too, to the right below the part and into the same light
    const from = lead ?? kept.find((x) => x.lead && !x.leaving)?.lead; const giver = h.leaving || !from ? null : all.find((t) => t !== h.t && t.key === from.key);
    if (!row) for (const t of all) if (t !== h.t) {
      t.near = still || room.soft ? (t === giver ? 1 : 0) : Math.min(1, Math.max(0, t.near + (t === giver ? 1 : -1) * dt / 0.9)); if (!t.near && !t.moved) continue; t.moved = t.near > 0;
      const deep = 1.5; const to = cam.position.clone().addScaledVector(front, far * deep).addScaledVector(right, wide * deep * 0.29).addScaledVector(cam.up, -tall * deep * 0.055); to.x -= t.size.x / 2; to.y -= t.size.y / 2; t.stand.position.lerpVectors(t.home, to, smooth(t.near)); t.stand.updateMatrixWorld(true);
    }
    const long = h.size.x >= h.size.z; const across_ = Math.max(h.size.x, h.size.z); const big = Math.min(4, (tall * 0.46) / Math.hypot(h.size.y, Math.min(h.size.x, h.size.z)), (wide * 0.62) / across_); // as large as it goes, its long side across the window
    const flat = 1 - Math.min(1, h.size.y / (0.45 * Math.max(h.size.x, h.size.z))); // a flat thing is held up to the eye
    const wantsFront = row ? 0 : 1; h.front = still || room.soft ? wantsFront : h.front + (wantsFront - h.front) * (1 - Math.exp(-dt * 5)); const f = h.front;
    const there = cam.position.clone().addScaledVector(front, far).addScaledVector(right, -wide * (0.31 - 0.19 * f)).addScaledVector(cam.up, tall * (-0.10 - 0.13 * Math.max(0, row - 1) + 0.205 * f));
    // it meets the stop: a short shake along its way
    const since = h.knock ? (now - h.knock) / 1000 : 9; if (since < 0.6) there.addScaledVector(right, wide * 0.006 * Math.exp(-since * 9) * Math.sin(since * 75));
    const [a, b] = [smooth(h.k / 0.62), smooth((h.k - 0.42) / 0.58)]; const path = h.way.getPoint(a).add(h.mid); const at = path.lerp(there, b); const s = 1 + (big * (0.42 + 0.58 * f) - 1) * b; const face = Math.atan2(long ? -right.z : right.x, long ? right.x : right.z); const turn = b * (Math.atan2(Math.sin(face), Math.cos(face)) - 0.2); // it turns to whoever looks, a little aslant, and then stands still: what sways has no sharp edges
    h.hand.quaternion.setFromAxisAngle(cam.up, turn).premultiply(tilt.setFromAxisAngle(right, b * flat * 0.62)); h.hand.scale.setScalar(s); h.hand.position.copy(at).sub(h.mid.clone().multiplyScalar(s).applyQuaternion(h.hand.quaternion)); h.hand.updateMatrixWorld(true); h.centre.copy(at);
    for (const x of h.also) { x.k = room.soft || still ? 1 : Math.min(1, (now - x.at) / 1000); const e = smooth(x.k); if (e === 1 && x.riding.length) settle(x); x.hand.position.copy(h.hand.position).multiplyScalar(e); x.hand.quaternion.identity().slerp(h.hand.quaternion, e); x.hand.scale.setScalar(1 + (s - 1) * e); }
    if (row) return; room.shade(1 - 0.9 * smooth(h.k)); room.hold(at, b); room.focus(far * (giver ? 1.5 : 1.12) + (giver ? giver.size.length() * 0.45 : h.size.length() * s * 0.5), b);
  }

  // a whole made of parts out of these things and others: ``k`` how far it is together, ``to`` where that goes, ``pace`` a second
  let made = null;
  /** ``url`` or ``file``: the model of the whole; ``bodies``: [{label, name, from, ntd}] as in together.js. The old things step back into the dark; each part sets out from where it sits in them, the rest from beside. Comes together by itself. */
  async function become({ url, file, bodies: told }) {
    apart(); const g = file ?? await loader.loadAsync(url); if (gone) return null; const bright = { ...room, dim: { value: 1 } }; const own = g.parser?.json?.asset?.extras?.device ? dress(g, "", bright) : null; if (own) own.stand.removeFromParent(); // a file of the stage's own form, or a model of a design as HS keeps it
    const shown = own ? piecesOf(own.thing) : bodiesOf(g); if (!own) for (const list of shown.values()) for (const m of list) if (/clear|glass/.test(m.material.name ?? "")) { m.material = clear(bright, m.material.color?.getHex?.() ?? 0x9fb8cc); m.renderOrder = 12; m.userData.clear = true; }
    const bodies = [...told, ...[...shown.keys()].filter((l) => !told.some((b) => b.label === l)).map((l) => ({ label: l, name: l.replaceAll("_", " ") }))]; // what is drawn and in no paper stands there too, and is called so
    const deep = whole.max.z + 3.2; const at = new THREE.Vector3(0, 0, deep); const strange = [...new Set(bodies.filter((b) => b.from?.kind === "device" && !of(b.from.key)).map((b) => b.from.key))];
    const starts = (group, b) => {
      if (group.kind === "device") { const t = of(group.key); const p = t?.thing.parts.get(b.from.part); if (p?.meshes.length) return centre(p).getCenter(new THREE.Vector3()); if (t) return new THREE.Box3().setFromObject(t.stand).getCenter(new THREE.Vector3()); return new THREE.Vector3(-3.4, 0.5, deep + 0.4 - strange.indexOf(group.key) * 1.6); }
      return new THREE.Vector3(1.9, 0, deep - 2.6);
    };
    const a = assembly(room.world, { made: shown, bodies, starts, at, scale: SCALE }); a.set(1); a.box.setFromObject(a.stand); a.set(0); for (const list of shown.values()) for (const m of list) if (m.userData.clear) m.castShadow = false;
    const left = bodies.flatMap((b) => (b.from?.kind === "device" ? of(b.from.key)?.thing.parts.get(b.from.part)?.meshes ?? [] : [])).filter((m) => m.visible); left.forEach((m) => { m.visible = false; }); // it has left the old thing
    const wide_ = a.box.clone().expandByObject(a.stand); const corners = (b) => Array.from({ length: 8 }, (_, i) => new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z)); const points = [...corners(a.box), ...a.parts.flatMap((x) => corners(new THREE.Box3().setFromObject(x.hold)))]; made = { a, k: still ? 1 : 0, to: 1, pace: 1 / 8, all: wide_, points, words: 120, seen: false, own, left, program: null, lit: new Map() }; room.shade(0.12); look(1500); room.wake(); return { groups: a.groups.map((x) => ({ id: x.id, kind: x.kind, key: x.key, bodies: x.bodies })), missing: a.missing };
  }
  /** The camera sees the whole, or all that lies about before it is one, in what the words below leave free of the window. */
  const look = (ms) => { const free = 1 - Math.min(0.5, made.words / room.el.clientHeight); room.spare(made.words / 2); room.fly(made.seen ? room.seeing(made.a.box, [-0.5, 0.62, 1], [0.8, 0.86 * free]) : room.seeing(made.all, [-0.16, 0.85, 1], [0.94, 0.94 * free], made.points), false, ms); };
  const apart = () => { if (!made) return; room.spare(26); made.left.forEach((m) => { m.visible = true; }); made.a.dispose(); made = null; room.hold(new THREE.Vector3(), 0); room.fly(eye()); room.wake(); };
  /** The whole does what HS's simulation of its program says, at this moment of the run: what turns, turns by the counted way; what acts is seen to act; a lead shines while its part is fed. Apart, nothing of it acts. */
  function work(m, dt) {
    const p = m.program; const done = m.k === 1; if (done && p.going && running) { p.t = Math.min(p.seconds, p.t + dt * p.pace); if (p.t >= p.seconds) p.going = false; }
    const now = done ? p.at(p.t) : { turns: null, on: new Set() }; if (m.own) { if (now.turns != null) turnTo(m.own.thing.turns, now.turns); for (const w of m.own.leads) w.want = !done ? 0 : w.is === "supply" ? 0.45 : now.on.has(w.to ?? w.part) || now.on.has(w.from) ? 1 : 0; flow(m.own.leads, p.going ? dt * Math.min(3, p.pace) : dt); }
    for (const x of m.a.parts) { const on = now.on.has(x.b.label); let lamps = m.lit.get(x.b.label); if (on && !lamps) { const shine = halo(); shine.uniforms.colour.value.set(1.2, 0.62, 0.16); lamps = []; x.hold.traverse((o) => { if (o.isMesh && !o.material.isShaderMaterial) lamps.push(o); }); lamps = { shine, list: lamps.map((o) => { const c = new THREE.Mesh(o.geometry, shine); c.raycast = () => {}; c.renderOrder = 15; o.add(c); return c; }) }; m.lit.set(x.b.label, lamps); } if (lamps) { const u = lamps.shine.uniforms.on; u.value += ((on ? 1.6 : 0) - u.value) * (1 - Math.exp(-dt * 12)); lamps.list.forEach((c) => { c.visible = u.value > 0.02; }); } }
  }
  function gather(dt) {
    const m = made; const was = m.k; if (running && m.to != null) { const d = m.to - m.k; m.k += Math.sign(d) * Math.min(Math.abs(d), dt * m.pace); } m.going = m.a.set(m.k); const mid = m.a.box.getCenter(new THREE.Vector3()); if (m.k < 0.9) mid.lerp(m.all.getCenter(new THREE.Vector3()), 1 - m.k / 0.9); room.hold(mid, (0.8 + 0.2 * m.k) * (room.camera.position.distanceTo(mid) / 9) ** 1.3);
    if (m.program) work(m, dt);
    if (m.k > 0.93 && !m.seen) { m.seen = true; look(1900); } return was !== m.k || Boolean(m.program?.going);
  }

  await room.warm?.().catch(() => {}); if (gone) { room.dispose(); return null; }
  let before = performance.now(); let raf = 0;
  const tick = (now) => { if (gone) return; raf = requestAnimationFrame(tick); if (document.hidden) { before = now; return; } const dt = Math.min(0.05, (now - before) / 1000); before = now; frame(dt, now); };
  room.spare(26); room.fly(eye(), true); const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false; if (calm) running = false;
  raf = requestAnimationFrame(tick);
  let marks = []; let calling = null; const painted = [];
  all.forEach((t) => { t.home = t.stand.position.clone(); t.near = 0; });
  const VIEWS = { whole: HOME, front: [0, 0.2, 1], back: [0.5, 0.45, -1], side: [-1, 0.25, 0.12], top: [0, 1, 0.12] };
  return {
    things: all.map((t) => ({ key: t.key, feeds: t.thing.runs.filter((r) => r.is === "supply" && r.from && r.to).map((r) => [r.from, r.to]), parts: [...t.thing.parts.keys()].filter(Boolean), says: t.thing.says, danger: t.thing.danger, assumed: t.thing.assumed })), soft: room.soft,
    take, along, back, join, others, become, apart,
    /** Lets the whole run its program: {seconds, at(t): {turns, on: Set of its parts that act}}, null stops it. */
    program(p) { if (made) made.program = p ? { t: 0, pace: 1, going: true, ...p } : null; room.wake(); },
    /** ``t``: to this moment, ``pace``: how fast, ``going``: on or held. */
    clock(how) { if (made?.program) Object.assign(made.program, how); room.wake(); },
    /** How far the whole is together, 0 to 1, by hand. */
    together(k) { if (!made) return; made.to = null; made.k = Math.min(1, Math.max(0, k)); if (made.seen && made.k < 0.8) { made.seen = false; look(900); } room.wake(); },
    /** The words below the whole take this many points of the window: it stands clear of them, unless a hand has moved the camera. */
    clear(px) { if (!made || Math.abs(px - made.words) < 6) return; made.words = px; if (!room.touched) look(900); room.wake(); },
    view: (name) => room.fly(see(VIEWS[name])),
    /** ``does``: what HS says a part without a motion does at the volts turned to (runs, holds, beyond, off, may die), null where nobody turns.
     * ``volts``: turned to, null for what the supply gives; ``slow``: how fast the clock runs, 1 as it is. */
    handle(how) { Object.assign(hands, how); room.wake(); },
    /** Where the part in front asks for power that something here could give: the contact's words, null for nowhere. */
    call(by) { calling = by; room.wake(); },
    /** ``list``: [{id, key, part, by}], contacts whose places are told with every picture. */
    mark(list) { marks = list; },
    /** The meter's probes at a contact of a part, by the words the file has for it: {key, part, by, needs}, or null. Says whether the file draws the places. */
    probe(to) { touched = to ? pinsOf(of(to.key)?.thing.parts.get(to.part), to.by, to.needs) : null; room.wake(); return Boolean(touched); },
    /** The parts of one device whose plug is out, and what HS says of the rest then: {key, parts, rest}. */
    pull(to) { pulled = to ? { ...to, parts: new Set(to.parts) } : { key: null, parts: new Set(), rest: "" }; room.wake(); },
    hear(on) { ear.on(on); },
    casing(on) { cased = on; for (const t of [...all, ...(made?.own ? [made.own] : [])]) for (const mesh of [...t.thing.covers.map((c) => c.mesh), ...t.thing.lids]) mesh.visible = cased; room.wake(); },
    /** Marks parts of one device with a colour that stays: {part: 0x...}, by key. */
    paint(key, colours) { for (const p of painted.splice(0)) { p.shells.forEach((x) => x.removeFromParent()); p.shine.dispose(); } const t = of(key); for (const [id, colour] of Object.entries(colours ?? {})) { const part = t?.thing.parts.get(id); if (!part?.meshes.length) continue; const shine = halo(); shine.uniforms.colour.value.set(colour).multiplyScalar(1.7); shine.uniforms.on.value = 1.5; painted.push({ shine, shells: part.meshes.map((m) => { const s = new THREE.Mesh(m.geometry, shine); s.raycast = () => {}; s.renderOrder = 14; if (m.morphTargetInfluences) { s.morphTargetInfluences = m.morphTargetInfluences; s.morphTargetDictionary = m.morphTargetDictionary; } m.add(s); return s; }) }); } room.wake(); },
    /** Where parts are in the window: [{part, at}]. */
    places(key, ids) { const t = of(key); return ids.flatMap((id) => { const p = t?.thing.parts.get(id); if (!p?.meshes.length) return []; const b = centre(p); const c = b.getCenter(new THREE.Vector3()); c.y = b.max.y; return [{ part: id, at: room.where(c) }]; }); },
    get inner() { return { all, room }; }, // for tests on the page
    run(on) { running = on; room.wake(); },
    /** What lies at a place of the window: the id of a part, or null. */
    under: (x, y) => under({ clientX: x, clientY: y })?.part.id ?? null,
    /** Where a part is in the window, for whoever wants to point at it. */
    find(id) {
      const p = all.map((t) => t.thing.parts.get(id)).find(Boolean); if (!p) return null; const r = room.renderer.domElement.getBoundingClientRect(); const places = p.meshes.map((m) => room.where(new THREE.Box3().setFromObject(m).getCenter(new THREE.Vector3())));
      return places.find(([x, y]) => under({ clientX: r.left + x, clientY: r.top + y })?.part === p) ?? places[0];
    },
    dispose() { gone = true; cancelAnimationFrame(raf); dom.removeEventListener("pointermove", move); dom.removeEventListener("pointerleave", leave); glowing.dispose(); meter.dispose(); ear.dispose(); room.dispose(); },
  };
}
