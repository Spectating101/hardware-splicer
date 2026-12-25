/**
 * The phone shop's test box on the stage. Free-hand: this file is about this one device and no other; what every device shares lies in ``../kit``.
 * From HS's simulation: the buttons, the orders to the relays, amps and volts. Drawn after them: armatures, coils, the light in the leads, warmth, the lamps of the board under test.
 */
import * as THREE from "three";
import { flow, want, ways } from "../kit/light.js";
import { acrylic, clear } from "../kit/acrylic.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { spot } from "../kit/stage.js";
import { edges as edgesOf, line as lineOf, step as stepOf } from "../kit/story.js";

/** A round part with its rim broken, as every turned part has it. */
const rod = (r, h) => { const b = Math.min(0.00018, r * 0.25, h * 0.3); const pts = [new THREE.Vector2(0, -h / 2)]; for (const s of [-1, 1]) for (let i = 0; i <= 4; i += 1) { const a = ((s < 0 ? i : 4 - i) / 4) * (Math.PI / 2); pts.push(new THREE.Vector2(r - b + b * Math.sin(a), s * (h / 2 - b + b * Math.cos(a)))); } pts.push(new THREE.Vector2(0, h / 2)); return new THREE.LatheGeometry(pts, 96); };
const COLOUR = { power: 0xff8a1c, charge: 0x2ee67f, low: 0xffd23a, data: 0x3f9bff, signal: 0xb07bff, ground: 0x5f86ad, cut: 0xff2a1c };
const RUNS = [ // the six runs HS holds the program to, in a person's words
  { name: "Switch on", kind: "power", says: "START is pressed. The program gives relay K1 its order, and the board under test draws its current." },
  { name: "Too much", kind: "cut", says: "At 3 s the board suddenly wants 0.65 A. The limit is 0.50 A: the order to K1 is gone 0.05 s later." },
  { name: "Stays off", kind: "power", says: "After a cut, START alone does nothing. RESET clears, and only then START switches on again." },
  { name: "Test a battery", kind: "charge", says: "A phone battery is plugged into TEST. The program puts the 10 ohm load on it." },
  { name: "Weak battery", kind: "charge", says: "Its voltage falls under 80 percent. The program takes the load off at once." },
  { name: "Red button", kind: "cut", says: "Pressed while the output is on: everything lets go, without the program." },
];

const LIMIT = 0.5; // the limit HS holds the knob at in these runs
const VIEWS = { whole: [[-0.95, 2.3, 4.2], [-0.04, 0.42, 0.36]], relays: [[-0.06, 0.50, 0.80], [0.150, 0.262, 0.215]], load: [[0.9, 1.7, 1.75], [0.0, 0.32, -0.3]], front: [[0, 0.85, 5.6], [0, 0.42, 0.3]], top: [[0, 5.9, 0.75], [0, 0, 0.4]] };

export const about = {
  runs: () => RUNS, views: [["whole", "Whole"], ["relays", "Relays"], ["load", "Load"], ["front", "Front"], ["top", "Top"]], start: 1,
  key: [["#ff8a1c", "12 V"], ["#ffd23a", "5 V"], ["#2ee67f", "source under test"], ["#b07bff", "orders of the program"], ["#3f9bff", "data"], ["#ff2a1c", "over the limit"]],
  honest: "Computed by HS from the design's program: buttons, orders, the moment of the cut. Amps and volts as the design declares them, not measured. Relays, light and warmth are drawn after the orders. Nothing is built.",
};

/** Sets the box up on the stage. ``ctx``: {stage, world, mm, scale, bodies, each, show, clock, run, index, click}. */
export function build(ctx) {
  const { stage, world, mm, bodies, each, show, clock, click } = ctx; const { soft, scene } = stage; const S = ctx.scale;
  const relays = []; const state = {}; let lcd = null; let ring = null; let haze = null; let heat = 0; let came = 0; let leds = null;
  const step = (n, t) => stepOf(ctx.run(), n, t); const line = (n, t) => lineOf(ctx.run(), n, t); const edges = (n) => edgesOf(ctx.run(), n);
  world.position.y = 0.06;
  const glass = ["Box, lower half", "Lid"].flatMap((n) => bodies.get(n)?.meshes ?? []).map((m) => acrylic(m, stage.lamp, soft));
  bodies.forEach((b) => b.meshes.forEach((m) => { const c = m.material; if (/solder_mask/.test(c.name)) c.envMapIntensity = 1.3; if (/wire_/.test(c.name)) c.color.multiplyScalar(0.55); if (/abs_cream/.test(c.name)) c.color.set(0xb9b6ac); }));
  each("Lid screws", (m) => { m.material.envMapIntensity = 1.6; });
  const wires = ways(bodies, world, COLOUR, soft); const W = (...parts) => wires.filter((w) => parts.some((p) => w.body.startsWith(p))); const put = want;
  const spark = new THREE.PointLight(0x9fd0ff, 0, 0.5, 2); scene.add(spark); // one light for all four: it stands where a contact opens
  stage.mat(); buildRelays(); display(); knobRing(); rise(); stage.dust();
  if (soft) { stage.plain(world, new Set(glass)); for (const r of relays) r.copper = r.coil.material; }

  function buildRelays() {
    const caseOf = soft ? new THREE.MeshBasicMaterial({ color: 0x3f86ff, transparent: true, opacity: 0.07, depthWrite: false }) : clear(stage.lamp, 0x3f86ff);
    const iron = new THREE.MeshStandardMaterial({ color: 0xb9c0c8, metalness: 0.55, roughness: 0.38, envMapIntensity: 2.2 }); const silver = new THREE.MeshStandardMaterial({ color: 0xf4f6f8, metalness: 0.5, roughness: 0.22, envMapIntensity: 2.4 }); const plastic = new THREE.MeshStandardMaterial({ color: 0x12151a, roughness: 0.6 });
    const turns = (() => { const c = document.createElement("canvas"); c.width = 8; c.height = 256; const g = c.getContext("2d"); for (let y = 0; y < 256; y += 1) { const v = 130 + 110 * Math.abs(Math.sin((y / 256) * Math.PI * 26)); g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(0, y, 8, 1); } return new THREE.CanvasTexture(c); })();
    for (let k = 0; k < 4; k += 1) {
      const x = 16.25 + 18.5 * k; const g = new THREE.Group(); g.position.copy(mm(x, -22.5, 15.6)); g.rotation.y = Math.PI; world.add(g); // its contacts towards us
      const add = (geo, mat, a, b, c, to = g) => { const m = new THREE.Mesh(geo, mat); m.position.set(a / 1000, b / 1000, c / 1000); m.castShadow = true; to.add(m); return m; };
      const bx = (w, h, d) => new RoundedBoxGeometry(w / 1000, h / 1000, d / 1000, 4, Math.min(0.25, w * 0.3, h * 0.3, d * 0.3) / 1000); // no edge of a real part is sharp
      const shell = add(bx(15.4, 15.2, 19), caseOf, 0, 7.6, 0); shell.castShadow = false; shell.renderOrder = 12; const e = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(0.0154, 0.0152, 0.019)), new THREE.LineBasicMaterial({ color: new THREE.Color(0.35, 0.62, 1.5), transparent: true, opacity: 0.6, blending: THREE.AdditiveBlending })); e.renderOrder = 13; shell.add(e);
      add(bx(14.4, 1.2, 18), plastic, 0, 0.8, 0);
      const copper = new THREE.MeshStandardMaterial({ color: 0xc96a2a, metalness: 0.9, roughness: 0.32, bumpMap: turns, bumpScale: 2.2, map: turns, emissive: 0x9a55ff, emissiveIntensity: 0 });
      const coil = add(new THREE.CylinderGeometry(0.0043, 0.0043, 0.0074, 96), copper, 0, 5.6, 2.6); add(rod(0.0054, 0.0006), plastic, 0, 9.6, 2.6); add(rod(0.0054, 0.0006), plastic, 0, 1.7, 2.6); add(rod(0.0018, 0.0095), iron, 0, 5.8, 2.6);
      add(bx(7, 9.8, 0.9), iron, 0, 6, 8.2); add(bx(7, 0.9, 6.5), iron, 0, 1.6, 5.2);
      const arm = new THREE.Group(); arm.position.set(0, 0.0112, 0.0082); g.add(arm); add(bx(6.6, 0.8, 11), iron, 0, 0, -5.2, arm); add(bx(2.4, 0.35, 8), new THREE.MeshStandardMaterial({ color: 0xc98b3a, metalness: 1, roughness: 0.3 }), 0, 0.2, -12.4, arm); add(rod(0.0011, 0.0016), silver, 0, 0, -15.6, arm);
      add(rod(0.0013, 0.0012), silver, 0, 9.0, -7.4); add(bx(2.4, 0.5, 4), silver, 0, 8.2, -7.8); add(rod(0.0013, 0.0012), silver, 0, 14.2, -7.4); add(bx(2.4, 0.4, 4), silver, 0, 14.8, -7.8); add(bx(2.4, 7, 0.4), silver, 0, 4.6, -9.6);
      const flash = new THREE.Sprite(new THREE.SpriteMaterial({ map: spot(), color: new THREE.Color(2.2, 3.2, 5), blending: THREE.AdditiveBlending, transparent: true, opacity: 0, depthWrite: false })); flash.position.set(0, 0.0098, -0.0074); flash.scale.setScalar(0.009); g.add(flash);
      relays.push({ arm, copper, coil, flash, at: 0, v: 0, order: false, hot: 0 });
    }
  }
  function display() {
    const c = document.createElement("canvas"); c.width = 1024; c.height = 232; const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; t.flipY = false;
    each("Display", (m) => { if (/lcd$/.test(m.material.name)) m.material = new THREE.MeshBasicMaterial({ map: t, toneMapped: true, color: new THREE.Color(1.5, 1.5, 1.5) }); });
    lcd = { c, t, was: "" };
  }
  function write(a, b, alarmed) {
    const s = `${a}|${b}|${alarmed}`; if (s === lcd.was) return; lcd.was = s; const g = lcd.c.getContext("2d"); g.fillStyle = alarmed ? "#5a1420" : "#123cc4"; g.fillRect(0, 0, 1024, 232); g.font = "600 88px 'DejaVu Sans Mono', monospace"; g.textAlign = "center"; g.textBaseline = "middle";
    [a, b].forEach((l, j) => { for (let i = 0; i < 16; i += 1) { const x = 32 + i * 60; const y = 12 + j * 108; g.fillStyle = alarmed ? "#6d1c2a" : "#1a49da"; g.fillRect(x + 3, y + 2, 54, 98); if (l[i] && l[i] !== " ") { g.fillStyle = "#f1f7ff"; g.fillText(l[i], x + 30, y + 54); } } }); lcd.t.needsUpdate = true;
  }
  /** Round the limit knob: how much of the limit is drawn. */
  function knobRing() {
    const u = { part: { value: 0 }, over: { value: 0 } }; ring = u;
    const m = new THREE.Mesh(new THREE.RingGeometry(0.0122, 0.0142, 96).rotateX(-Math.PI / 2), new THREE.ShaderMaterial({ uniforms: u, transparent: true, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false, vertexShader: "varying vec3 vP; void main() { vP = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }", fragmentShader: "uniform float part, over; varying vec3 vP; void main() { float a = atan(vP.x, vP.z) / 6.2831853 + 0.5; float at = fract(a); float tick = step(0.5, fract(at * 40.0)); vec3 c = mix(vec3(1.0, 0.52, 0.10), vec3(1.0, 0.08, 0.04), over); gl_FragColor = vec4(at < part ? c * 3.0 * tick : vec3(0.10, 0.16, 0.24) * tick, 1.0); }" }));
    m.position.copy(mm(-42, -28, 75.4)); m.renderOrder = 22; world.add(m);
  }

  function rise() { // warm air over the heat sink, only for the look: it follows the load the program has put on
    const n = 90; const g = new THREE.BufferGeometry(); const at = new Float32Array(n * 3); const seed = new Float32Array(n); for (let i = 0; i < n; i += 1) { at.set([(-48 + Math.random() * 96) / 1000, 0, -(64 + Math.random() * 30) / 1000], i * 3); seed[i] = Math.random(); } g.setAttribute("position", new THREE.BufferAttribute(at, 3)); g.setAttribute("seed", new THREE.BufferAttribute(seed, 1));
    haze = new THREE.Points(g, new THREE.ShaderMaterial({ uniforms: { now: clock, on: { value: 0 }, px: { value: 1 } }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, vertexShader: "attribute float seed; uniform float now, px; varying float vA; void main() { float k = fract(seed + now * (0.10 + 0.08 * seed)); vec3 p = position; p.y = 0.068 + k * 0.075; p.x += sin(now * 1.3 + seed * 40.0) * 0.004 * k; vA = sin(k * 3.1416); vec4 q = modelViewMatrix * vec4(p, 1.0); gl_PointSize = px * (18.0 + 22.0 * seed) / -q.z; gl_Position = projectionMatrix * q; }", fragmentShader: "uniform float on; varying float vA; void main() { float d = length(gl_PointCoord - 0.5) * 2.0; gl_FragColor = vec4(vec3(1.0, 0.32, 0.08) * vA * on * 0.16 * exp(-d * d * 3.5) * step(d, 1.0), 1.0); }" })); haze.frustumCulled = false; world.add(haze);
  }
  function words(t, s) { // the lines the program itself writes, by its own forms
    const f = (v, n) => v.toFixed(n); const vin = 5.7 * (2.1228 - (0.0965 / 3) * s.amps); const cutAt = edges("output_power").filter(([at, v]) => v === 0 && at <= t).at(-1)?.[0];
    if (s.test) { const v = (s.volts / 100) * 4.2; const off = edges("load").find(([at, x]) => x === 0 && at <= t); if (off) return ["DROPS UNDER 80%", `4.20>${f(0.745 * 4.2, 2)}V`, true]; if (s.k2) return [`4.20>${f(v, 2)}V ${Math.round(s.volts)}%`, `load ${f(v / 10, 2)}A ${Math.max(0, 60 - Math.floor(t - 2.73))}s`]; return [`TEST  ${f(s.source ? v : 0, 2)}V`, s.source ? "reading..." : "plug it in"]; }
    if (s.k1) return [`ON ${f(vin, 2)}V ${f(s.amps, 2)}A`, `limit ${f(LIMIT, 2)}A`];
    const cleared = edges("reset").some(([at, v]) => v === 1 && at <= t && cutAt != null && at > cutAt);
    if (cutAt != null && !cleared) { if (ctx.index() === 5) return ["STOPPED", s.stop ? "turn red button" : `RESET  now ${f(s.amps, 2)}`, true]; return [`CUT: over ${f(LIMIT, 2)}A`, `RESET  now ${f(s.amps, 2)}`, true]; }
    return [`OFF  in ${f(vin, 1)}V`, `limit ${f(LIMIT, 2)}A`];
  }
  function apply(t, dt) {
    const s = Object.assign(state, { k1: step("output_power", t), k2: step("load", t), k3: step("load_high_voltage", t), start: step("start", t), reset: step("reset", t), test: step("second_mode", t) || (ctx.index() === 3 || ctx.index() === 4 ? t > 2 : 0), source: step("source_in", t), stop: step("stop_button", t), amps: Math.max(0, line("current", t)), volts: line("source_voltage", t) });
    const testing = ctx.index() === 3 || ctx.index() === 4; const flow = s.k1 ? s.amps : 0; const load = s.k2 ? ((s.volts / 100) * 4.2) / 10 : 0; const over = s.amps > LIMIT;
    // what lies on the bench for this run
    for (const n of ["Router board under test", "Test lead OUT red", "Test lead OUT black"]) show(n, !testing); for (const n of ["Phone battery under test", "Test lead TEST red", "Test lead TEST black"]) show(n, testing);
    const put = (list, on, speed, colour) => { for (const w of list) { w.want = on; w.speed = speed; w.u.colour.value.copy(colour ?? w.base); } };
    put(wires, 0, 0); const red = new THREE.Color(COLOUR.cut); const run = 0.25 + flow * 9;
    put(W("Red wire, socket to F1", "Red wire, F1 to Q1", "Red wire, Q1 to the sensor"), 0.5 + flow * 1.5, run, over && s.k1 ? red : undefined); put(W("Red wire, D1"), 0.45, 0.25); put(W("Red wire, sensor to K1"), s.k1 ? 0.7 + flow * 2 : 0.35, s.k1 ? run : 0, over && s.k1 ? red : undefined);
    put(W("Red wire, K1 to OUT", "Test lead OUT red"), s.k1 ? 0.85 + flow * 2.4 : 0, run, over ? red : undefined); put(W("Test lead OUT black", "Black wire, OUT black", "Black wire, socket"), s.k1 ? 0.35 + flow : 0.12, run * 0.8);
    put(W("Orange wire, 5 V to the Nano", "Orange wire, 5 V to the display", "Orange wire, 5 V to the knob", "Orange wire, 5 V to the red button"), 0.42, 0.3); put(W("Orange-white wire"), s.stop ? 0 : 0.42, 0.3);
    put(W("Blue wire, D7"), s.k1 ? 1.5 : 0, 1.2, new THREE.Color(COLOUR.signal)); put(W("Blue-white wire, D8"), s.k2 ? 1.5 : 0, 1.2, new THREE.Color(COLOUR.signal)); put(W("Green wire, D9"), s.k3 ? 1.5 : 0, 1.2);
    put(W("Yellow wire, sensor"), 0.12 + s.amps * 3.2, 0.6, over ? red : undefined); put(W("Green wire, START"), s.start ? 2.4 : 0, 3); put(W("Green-white wire, RESET"), s.reset ? 2.4 : 0, 3); put(W("Brown-white wire, switch"), s.test ? 0.9 : 0, 0.8);
    const chat = lcd && performance.now() - (lcd.at ?? 0) < 260 ? 1.4 : 0.3; put(W("Blue wire, SDA", "Blue-white wire, SCL"), chat, 2.4); put(W("Green wire, knob"), 0.25, 0.2);
    put(W("Test lead TEST red", "Red wire, TEST to F2", "Red wire, F2 to the thermal", "Red wire, thermal fuse", "Red wire, K2 to K3"), s.source ? (s.k2 ? 1.5 : 0.5) : 0, s.k2 ? 1.6 : 0); put(W("Red wire, K2 to RL1", "Black wire, RL1", "Test lead TEST black", "Black wire, TEST black"), s.k2 ? 1.4 : 0, 1.6, new THREE.Color(COLOUR.charge));
    // the relays follow the orders
    [s.k1, s.k2, s.k3, 0].forEach((o, k) => { const r = relays[k]; if (Boolean(o) !== r.order) { r.order = Boolean(o); click(k); if (!o && k === 0 && s.amps > 0.03) { r.flash.material.opacity = 1; spark.position.setFromMatrixPosition(r.flash.matrixWorld); spark.intensity = 0.07; } } });
    // things a hand moves
    each("START cap", (m) => { m.position.y = m.userData.y0 ??= m.position.y; m.position.y -= s.start ? 0.0024 : 0; }); each("RESET cap", (m) => { m.position.y = m.userData.y0 ??= m.position.y; m.position.y -= s.reset ? 0.0024 : 0; }); each("Stop button head", (m) => { m.position.y = m.userData.y0 ??= m.position.y; m.position.y -= s.stop ? 0.006 : 0; });
    each("Lever", (m) => { m.userData.q0 ??= m.quaternion.clone(); m.userData.p0 ??= m.position.clone(); const a = s.test ? 0.42 : 0; m.quaternion.copy(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), a)).multiply(m.userData.q0); const pivot = mm(-78, -28, 83); m.position.copy(m.userData.p0).sub(pivot).applyAxisAngle(new THREE.Vector3(1, 0, 0), a).add(pivot); });
    const [a, b, bad] = words(t, s); if (`${a}|${b}|${bad}` !== lcd.was) lcd.at = performance.now(); write(a, b, bad);
    ring.part.value = Math.min(1, s.amps / LIMIT); ring.over.value = over ? 1 : 0;
    heat += ((s.k2 || s.k3 ? 1 : 0) - heat) * (1 - Math.exp(-dt / 2.4)); each("Load resistor RL1", (m) => { if (m.material.emissive) { m.material.emissive.set(0xff3a08); m.material.emissiveIntensity = 0.75 * heat; } }); each("Heat sink", (m) => { m.material.emissive?.set(0xff2a04); m.material.emissiveIntensity = 0.07 * heat; });
    haze.material.uniforms.on.value = heat; haze.material.uniforms.px.value = stage.renderer.domElement.height / 90;
    came += (1 - came) * (1 - Math.exp(-dt * 5)); const far = (1 - came) * 0.11;
    for (const n of ["Router board under test", "Test lead OUT red", "Test lead OUT black", "Phone battery under test", "Test lead TEST red", "Test lead TEST black"]) { const root = bodies.get(n)?.root; if (root) { root.userData.z0 ??= root.position.z; root.position.z = root.userData.z0 + far; } }
    leds?.forEach((m) => { m.userData.z0 ??= m.position.z; m.position.z = m.userData.z0 + far; }); lamps(s.k1 && !testing, over);
    stage.redden(bad && !state.wasBad, bad); state.wasBad = bad;
    return { big: testing ? `${load.toFixed(2)} A` : `${s.amps.toFixed(2)} A`, small: testing ? "through the load" : s.k1 || s.amps < 0.005 ? `limit ${LIMIT.toFixed(2)} A` : "dying away", over };
  }
  function lamps(on) { // small lamps on the board under test: for the look, they say that it has its 12 V
    if (!leds) { leds = [[-150, -176, 0x4dff8a], [-144, -176, 0x4dff8a], [-138, -176, 0xffb53d]].map(([x, y, c]) => { const m = new THREE.Mesh(new THREE.BoxGeometry(0.0022, 0.001, 0.0014), new THREE.MeshBasicMaterial({ color: c })); m.position.copy(mm(x, y, -3.6)); const g = new THREE.Sprite(new THREE.SpriteMaterial({ map: spot(), color: new THREE.Color(c).multiplyScalar(1.6), blending: THREE.AdditiveBlending, transparent: true, depthWrite: false })); g.scale.setScalar(0.012); g.position.y = 0.002; m.add(g); m.userData.c = new THREE.Color(c); world.add(m); return m; }); }
    leds.forEach((m, i) => { const lit = on && (i !== 2 || Math.sin(clock.value * 17) > 0); m.visible = ctx.index() !== 3 && ctx.index() !== 4; m.material.color.copy(m.userData.c).multiplyScalar(lit ? 3 : 0.08); m.children[0].visible = lit; });
  }

  /** Where the eye should be: on the relay when it lets go, on the load while it is tried, else on the whole. */
  function eye(t) {
    const testing = ctx.index() === 3 || ctx.index() === 4;
    for (const [at] of testing ? edges("load") : edges("output_power").filter(([, v]) => v === 0 || ctx.index() === 0)) { if (t > at - 0.42 && t < at + 0.5) return "relays"; if (testing && t >= at + 0.5 && t < at + 2.2) return "load"; }
    return "whole";
  }
  const { frame } = { frame(dt, pace) {
    flow(wires, dt, pace);
    for (const r of relays) { const to = r.order ? 1 : 0; const d = Math.min(dt, 0.02) * Math.max(0.25, pace); r.v += ((to - r.at) * 900 - r.v * 26) * d; r.at = Math.min(1.02, Math.max(-0.04, r.at + r.v * d)); r.arm.rotation.x = 0.17 * (1 - r.at) - 0.045; r.hot += (to - r.hot) * (1 - Math.exp(-dt * 6)); r.copper.emissiveIntensity = r.hot * 3.4; const fade = Math.exp(-dt * 7); r.flash.material.opacity *= fade; } spark.intensity *= Math.exp(-dt * 7);
  } };
  return {
    apply, frame, eye,
    view: (name) => { const [p, q] = VIEWS[name].map((v) => [...v]); if (name === "relays" && (ctx.index() === 3 || ctx.index() === 4)) { p[0] += 0.185; q[0] += 0.185; } return [p, q]; },
    begin() { came = 0; heat = 0; state.wasBad = false; stage.redden(false, false); relays.forEach((r) => { r.order = false; }); },
    casing: (on) => glass.forEach((m) => { m.visible = on; }),
    names: [["Relay K1: 12 V to the board", mm(16.25, -22.5, 32)], ["K2: 10 ohm load", mm(34.75, -22.5, 32)], ["K3: 20 ohm load", mm(53.25, -22.5, 32)], ["Controller", mm(-55, 6, 24)], ["Current sensor", mm(-17, -12, 24)], ["5 V converter", mm(-26, -37, 32)], ["Limit", mm(-42, -28, 95)], ["Red stop button", mm(65, 25, 108)], ["START", mm(2, -28, 84)], ["RESET", mm(34, -28, 84)], ["Display", mm(-38, 28, 78)], ["Load resistors", mm(-5, 50, 50)], ["Heat sink", mm(0, 82, 68)], ["Fuse F1", mm(-112, -20, 52)], ["Fuse F2", mm(112, -26, 52)], ["12 V adapter", mm(-215, 115, 30)]].map(([text, p]) => [text, p.multiplyScalar(S).add(world.position)]),
  };
}
