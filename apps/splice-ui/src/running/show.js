/**
 * A design that runs: the model, HS's simulation of it, and a staging, on the stage. The next device needs its data and, if it is worth it, a staging of its own; no new page.
 */
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { stageOf } from "./kit/stage.js";
import { opening, over, pace } from "./kit/story.js";
import * as plain from "./stages/plain.js";

/** Free-hand stagings, by the name the model gives itself (``extras.stage``). One with ``mount`` acts by itself on a stage of its own; every other is built on the common stage and follows HS's simulation. */
export const STAGES = { "test-box": () => import("./stages/testBox.js"), "slim-deck": () => import("./stages/slimDeck/scene.js"), "flying-light": () => import("./stages/flyingLight/scene.js") };

/** {about, runs, choose, play, speed, view, casing, sound, dispose, time}. ``play``: HS's simulation, ``ask``: how HS is asked (buildsApi.readWords). ``tell`` hears once a picture: {t, seconds, run, pace, big, small, over, places}. */
export async function show(el, { url, play, ask, tell = () => {}, still = false, zUp = true }) {
  const loader = new GLTFLoader(); loader.setMeshoptDecoder(MeshoptDecoder);
  const gltf = await loader.loadAsync(url); const json = gltf.parser.json; const extras = json.asset?.extras ?? {};
  gltf.scene.traverse((o) => { for (const m of [o.material].flat()) if (m) for (const t of [m.map, m.normalMap, m.roughnessMap, m.metalnessMap, m.emissiveMap]) if (t) t.anisotropy = 16; }); // print stays sharp on a surface seen aslant
  const staging = await (STAGES[extras.stage]?.() ?? plain);
  if (staging.mount) { if (zUp) gltf.scene.rotation.x = -Math.PI / 2; return staging.mount(el, { model: gltf, extras, ask }); } // it brings its own words and keys: {alone: true, dispose}
  if (!play?.runs?.length) throw new Error("HS has kept no run of this design, so there is nothing to show.");
  const stage = stageOf(el); let gone = false;
  try {
    const own = (o) => { for (let x = o; x; x = x.parent) { const i = gltf.parser.associations.get(x)?.nodes; if (i != null && json.nodes[i].mesh != null) return json.nodes[i]; } return { name: o.name }; };
    const bodies = new Map(); const world = new THREE.Group(); stage.scene.add(world); world.add(gltf.scene); if (zUp) gltf.scene.rotation.x = -Math.PI / 2; // the app hands models out standing on their z
    world.updateMatrixWorld(true);
    gltf.scene.traverse((o) => { if (!o.isMesh) return; const n = own(o); const name = staging === plain ? (n.name ?? o.name).split("/").slice(0, 2).join("/") : n.name; if (!bodies.has(name)) bodies.set(name, { name, extras: n.extras, meshes: [], runs: n.extras?.runs ?? [] }); bodies.get(name).meshes.push(o); o.castShadow = o.receiveShadow = true; o.material = o.material.clone(); });
    bodies.forEach((b) => { let o = b.meshes[0]; while (o.parent && o.parent !== gltf.scene && gltf.parser.associations.get(o)?.nodes == null) o = o.parent; b.root = o; }); // the whole body, however many materials it has
    if (staging !== plain) bodies.forEach((b) => world.attach(b.root)); // each stands by itself in the frame of the stage
    // a staged model stands in its own millimetres; any other is brought to the size of the stage and set on the mat
    let scale = 10;
    if (staging === plain) { const box = new THREE.Box3().setFromObject(world); const size = box.getSize(new THREE.Vector3()); scale = 2.6 / Math.max(size.x, size.z, size.y * 1.3); const mid = box.getCenter(new THREE.Vector3()); world.position.set(-mid.x * scale, -box.min.y * scale + 0.002, -mid.z * scale); }
    world.scale.setScalar(scale); world.updateMatrixWorld(true);
    const time = { run: 0, t: 0, playing: true, speed: 1, wait: 0, touched: false, seen: "whole" }; let audio = null;
    const click = (k = 0) => { if (!audio) return; const n = audio.createBufferSource(); const b = audio.createBuffer(1, 2200, audio.sampleRate); const d = b.getChannelData(0); for (let i = 0; i < d.length; i += 1) d[i] = (Math.random() * 2 - 1) * Math.exp(-i / 130) + 0.5 * Math.sin(i * 0.19) * Math.exp(-i / 420); n.buffer = b; const g = audio.createGain(); g.gain.value = 0.55; const p = audio.createStereoPanner(); p.pan.value = -0.1 + 0.15 * k; n.connect(g).connect(p).connect(audio.destination); n.start(); };
    const ctx = { stage, world, scale, bodies, play, clock: stage.clock, click, mm: (x, y, z) => new THREE.Vector3(x / 1000, z / 1000, -y / 1000), each: (n, f) => bodies.get(n)?.meshes.forEach(f), show: (n, on) => { const b = bodies.get(n); if (b) b.root.visible = on; }, run: () => play.runs[time.run], index: () => time.run };
    const set = staging.build(ctx); const runs = staging.about.runs(play);
    const choose = (i) => { time.run = i; time.t = opening(play.runs[i]); time.wait = 0; set.begin(); stage.wake(); };
    const view = (name, hand = true) => { time.seen = name; if (hand) time.touched = name !== "whole"; stage.fly(set.view(name), false, clockNow()); };
    let virtual = null; const clockNow = () => virtual ?? performance.now(); const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    stage.controls.addEventListener("start", () => { time.touched = true; });
    const frame = (dt, now) => {
      const run = play.runs[time.run]; const story = !time.touched; const p = pace(play, run, time.t, story && runs.length > 1);
      if (time.playing) time.t = over(run, time.t + dt * time.speed * p);
      if (time.t > run.seconds) { time.t = run.seconds; time.wait += dt; if (time.playing && time.wait > (story ? 0.45 : 1.1)) choose((time.run + 1) % play.runs.length); }
      const said = set.apply(time.t, dt); set.frame(time.playing ? dt : 0, p);
      if (story && !calm) { const to = set.eye(time.t); if (to !== time.seen) view(to, false); }
      stage.step(time.playing ? dt : 0, now, time.playing && story && !calm, !time.playing); tell({ t: time.t, seconds: run.seconds, run: time.run, pace: p * time.speed, playing: time.playing, seen: time.seen, places: set.names.map(([text, v]) => [text, ...stage.where(v)]), ...said });
    };
    let before = performance.now(); let raf = 0;
    const tick = (now) => { if (gone) return; raf = requestAnimationFrame(tick); if (virtual != null || document.hidden) { before = now; return; } const dt = Math.min(0.05, (now - before) / 1000); stage.ease(now - before); before = now; frame(dt, now); };
    choose(staging.about.start ?? 0); stage.fly(set.view("whole"), true); stage.shadows();
    if (still) frame(0.016, before); else raf = requestAnimationFrame(tick);
    return {
      about: staging.about, stage, runs, time, choose, view, names: set.names.map(([text]) => text),
      play: (on) => { time.playing = on; }, speed: (x) => { time.speed = x; }, casing: (on) => { set.casing(on); stage.wake(); }, sound: (on) => { audio?.close(); audio = on ? new AudioContext() : null; },
      /** For a clip: one picture on a clock of its own. */
      step: (dt) => { virtual ??= performance.now(); virtual += dt * 1000; frame(dt, virtual); },
      dispose() { gone = true; cancelAnimationFrame(raf); audio?.close(); stage.dispose(); },
    };
  } catch (err) { stage.dispose(); throw err; }
}
