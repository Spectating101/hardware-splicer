/**
 * The dark room a device stands in: one wide soft lamp, a cold one behind it, a floor that takes the shadow, and the camera.
 * One unit is 100 mm. The picture is never coarser than the screen; without a graphics card it stands still and is gathered.
 */
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { gatherer, shiftOf } from "../bench/gather.js";
import { drawnBySoftware } from "../bench/studio.js";
import { paceOf } from "./pace.js";
import { Picture } from "./picture.js";

export const SCALE = 10;
const DARK = 0x050608;
const ease = (k) => (k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2);

/** Panes of light that only metal and glass see. */
function studioLight(renderer) {
  const room = new THREE.Scene(); room.background = new THREE.Color(0x030405);
  const pane = (w, h, at, power, colour = 0xffffff) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(colour).multiplyScalar(power), side: THREE.DoubleSide })); m.position.set(...at); m.lookAt(0, 0, 0); room.add(m); };
  pane(6, 2.2, [-5, 7, 4], 7, 0xfff1e0); pane(10, 0.7, [2, 6.5, -7], 6, 0xcfe0ff); pane(0.6, 6, [8, 2.5, -2], 5, 0xb4cfff); pane(0.7, 5, [-8, 2, -3], 5, 0xffdfbd); pane(8, 0.5, [0, 2.4, 9], 3); pane(4, 4, [3, 9, 2], 1.6);
  const map = new THREE.PMREMGenerator(renderer); const got = map.fromScene(room, 0.015).texture; map.dispose(); room.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
  return got;
}

/** The floor: a pool of lamp light that falls off into the dark, the shadow of what stands on it, and a faint picture of it. ``mirror``: {uMirror, uSize}. */
function floorOf(mirror) {
  const m = new THREE.MeshLambertMaterial({ color: 0x2b2e33 }); // it mirrors nothing: a bright floor takes the depth out of the glass
  m.onBeforeCompile = (s) => {
    if (mirror) Object.assign(s.uniforms, mirror);
    s.vertexShader = s.vertexShader.replace("#include <common>", "#include <common>\nvarying vec2 vOn;").replace("#include <begin_vertex>", "#include <begin_vertex>\nvOn = (modelMatrix * vec4(position, 1.0)).xz;");
    s.fragmentShader = s.fragmentShader.replace("#include <common>", `#include <common>\nvarying vec2 vOn;${mirror ? "uniform sampler2D uMirror; uniform vec2 uSize;" : ""}`).replace("#include <opaque_fragment>", `${mirror ? "vec2 on = gl_FragCoord.xy / uSize; vec3 seen = vec3(0.0); for (int i = 0; i < 12; i++) { float a = float(i) * 2.4; float w = sqrt((float(i) + 0.5) / 12.0) * 0.011; seen += min(texture2D(uMirror, on + vec2(cos(a) * uSize.y / uSize.x, sin(a)) * w).rgb, vec3(1.2)); } seen /= 12.0; float up = 1.0 - abs(normalize(vViewPosition).y);" : ""} float far = dot(vOn, vOn); outgoingLight = min(outgoingLight, vec3(0.018) + outgoingLight * 0.07); outgoingLight *= 1.0 / (1.0 + far * 0.03); outgoingLight += vec3(0.0018, 0.0021, 0.0027);${mirror ? " outgoingLight += seen * 0.085;" : ""}\n#include <opaque_fragment>`);
  };
  const floor = new THREE.Mesh(new THREE.CircleGeometry(60, 96).rotateX(-Math.PI / 2), m); floor.receiveShadow = true; return floor;
}

export function roomOf(el) {
  const soft = drawnBySoftware(); const lamp = { value: new THREE.Color(0.66, 0.78, 0.92) }; const dim = { value: 1 }; const works = { value: new THREE.Vector3(0, -99, 0) };
  const renderer = new THREE.WebGLRenderer({ antialias: soft, powerPreference: "high-performance" });
  const ratio = Math.max(1, Math.min(window.devicePixelRatio || 1, 2)); renderer.setPixelRatio(ratio);
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap; renderer.shadowMap.autoUpdate = false;
  renderer.domElement.tabIndex = -1; el.append(renderer.domElement);
  const scene = new THREE.Scene(); scene.background = new THREE.Color(DARK); scene.environment = studioLight(renderer);
  const camera = new THREE.PerspectiveCamera(26, 1, 0.1, 160);
  const controls = new OrbitControls(camera, renderer.domElement); Object.assign(controls, { enableDamping: !soft, dampingFactor: 0.08, minDistance: 1.2, maxDistance: 60, maxPolarAngle: 1.54, zoomToCursor: true });
  const key = new THREE.SpotLight(0xfff0de, 1, 60, 0.42, 0.9, 1.6); key.castShadow = true; key.shadow.mapSize.setScalar(soft ? 1024 : 2048); key.shadow.bias = -0.0004; key.shadow.normalBias = 0.02; key.shadow.radius = 4;
  const rim = new THREE.SpotLight(0x9cc0ff, 1, 60, 0.5, 0.9, 1.6);
  const hand = new THREE.SpotLight(0xffffff, 0, 14, 0.8, 0.9, 1.3); // only for what has been taken out
  const fill = new THREE.HemisphereLight(0xdce8f6, 0x3a3f46, 1); // so that the inside is seen, not only its edges
  const warm = new THREE.PointLight(0xffe2c4, 1, 9, 1.4); // in the works, and with what moves there: the eye goes where something is done
  scene.add(warm, key, key.target, rim, rim.target, hand, hand.target, fill);
  const world = new THREE.Group(); scene.add(world); // all that stands there; upside down for a moment, it is its own picture in the floor
  const glossy = soft ? null : { uMirror: { value: null }, uSize: { value: new THREE.Vector2(1, 1) } }; const floor = floorOf(glossy); scene.add(floor); const below = soft ? null : new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType }); if (glossy) glossy.uMirror.value = below.texture;
  const behind = soft ? null : { uBack: { value: null }, uPx: { value: new THREE.Vector2(1, 1) } }; // what lies behind the near walls of glass
  renderer.toneMapping = soft ? THREE.ACESFilmicToneMapping : THREE.NoToneMapping; renderer.toneMappingExposure = 1.3;
  const picture = soft ? null : new Picture(renderer, scene, camera, behind, { film: 1, corner: 0.5, samples: 4, glow: [0.5, 0.6, 1.25] }); const average = soft ? gatherer(renderer) : null;

  let going = null; let quiet = 0; let wide = 4; let shade = 1; let lamps = [1, 1, 1]; const home = new THREE.Vector3(); const seen = { p: new THREE.Vector3(), was: new THREE.Vector3(9, 9, 9), eye: new THREE.Vector3() }; const spare = { x: 0, y: 0 }; let touched = false; let jitter = 0; let late = 16; const pace = paceOf();
  const low = () => spare.y; const size = () => { const [w, h] = [el.clientWidth || 1, el.clientHeight || 1]; quiet = 0; renderer.setSize(w, h); picture?.fine(!pace.tier && w * h * ratio * ratio < 1.05e6 ? 4 : 0); picture?.spill(pace.tier ? 0.25 : 0.5); picture?.size(w, h, ratio, low()); below?.setSize(Math.ceil((w * ratio) / 3), Math.ceil((h * ratio) / 3)); glossy?.uSize.value.set(w * ratio, h * ratio); camera.aspect = w / h; camera.setViewOffset(w, h, 0, low(), w, h); camera.updateProjectionMatrix(); };
  const mirror = () => { world.scale.y = -1; floor.visible = false; const at = scene.background; scene.background = null; renderer.setRenderTarget(below); renderer.setClearColor(0, 1); renderer.clear(); renderer.render(scene, camera); renderer.setRenderTarget(null); scene.background = at; floor.visible = true; world.scale.y = 1; world.updateMatrixWorld(true); };
  const watch = new ResizeObserver(size); watch.observe(el); size();
  controls.addEventListener("start", () => { going = null; touched = true; });
  const shift = () => { const p = seen.p.copy(controls.target).project(camera); const d = Math.hypot(p.x - seen.was.x, p.y - seen.was.y) * el.clientWidth * ratio * 0.5 + camera.position.distanceTo(seen.eye) * 160; seen.was.copy(p); seen.eye.copy(camera.position); return d; };
  return {
    renderer, scene, camera, controls, lamp, dim, works, soft, picture, el, behind, world,
    /** The lamps and the shadow are set for what stands there: ``box`` in units of the room, ``inside``: the largest thing, which has the warm lamp in it. */
    light(box, inside = box) {
      const c = box.getCenter(home); const r = box.getSize(new THREE.Vector3()).length() / 2; wide = r; const k = r * r;
      key.position.set(c.x - r * 2.3, r * 2.7, c.z + r * 0.7); key.target.position.copy(c); key.shadow.camera.near = r; key.shadow.camera.far = r * 7; key.angle = 0.44; key.shadow.camera.updateProjectionMatrix();
      rim.position.set(c.x + r * 1.5, r * 1.9, c.z - r * 2.2); rim.target.position.copy(c);
      { const m = inside.getCenter(new THREE.Vector3()); const s = inside.getSize(new THREE.Vector3()); const big = s.length() / 5.6; warm.position.set(m.x, inside.min.y + s.y * 0.58, m.z + s.z * 0.06); warm.distance = 2.3 * big; lamps = [9 * k ** 0.8, 21 * k ** 0.8, 24 * big ** 1.6]; } this.shade(1);
    },
    /** How bright everything is that has not been taken out: 1 as it stands, less while a part hangs in front. */
    shade(k) { shade = k; dim.value = 0.2 + 0.8 * k; key.intensity = lamps[0] * (0.05 + 0.95 * k); rim.intensity = lamps[1] * (0.35 + 0.65 * k); warm.intensity = lamps[2] * k; scene.environmentIntensity = 0.34 + 0.42 * k; fill.intensity = 0.03 + 0.09 * k; },
    /** The warm lamp goes with what works: ``at`` in the room. */
    follow(at) { warm.position.copy(at); works.value.copy(at); },
    /** What lies further away than ``far`` goes out of focus; ``much`` 0 to 1. */
    focus(far, much) { picture?.focus(far, much); },
    /** The light on what hangs in front. */
    hold(at, power) { hand.intensity = power * wide ** 1.3 * 19; hand.target.position.copy(at); hand.position.copy(camera.position).sub(at).multiplyScalar(0.8).applyAxisAngle(new THREE.Vector3(0, 1, 0), -0.55).add(at).add(new THREE.Vector3(0, wide * 0.8, 0)); hand.distance = hand.position.distanceTo(at) * 1.6; },
    /** Where the camera stands to see ``box`` whole from ``dir``; ``fill``: how much of the window it takes, or [across, up], ``points``: what there really is of it, for the corners of a box are mostly empty. */
    seeing(box, dir = [-0.62, 0.52, 1], fill = 0.9, points = null) {
      const c = box.getCenter(new THREE.Vector3()); const d = new THREE.Vector3(...dir).normalize(); const right = new THREE.Vector3(0, 1, 0).cross(d).normalize(); const up = d.clone().cross(right);
      const [across, tall] = [fill, fill].map((f, i) => (Array.isArray(f) ? f[i] : f) * Math.tan((camera.fov * Math.PI) / 360)); let far = 0; const p = new THREE.Vector3(); const mid = [[1e9, -1e9], [1e9, -1e9]];
      const each = (f) => { if (points) { for (const q of points) f(p.copy(q).sub(c)); return; } for (let i = 0; i < 8; i += 1) f(p.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).sub(c)); };
      for (let turn = 0; turn < 3; turn += 1) { // twice more, for near corners take more room than far ones
        far = 0; each((q) => { far = Math.max(far, Math.abs(q.dot(right)) / (across * camera.aspect) + q.dot(d), Math.abs(q.dot(up)) / tall + q.dot(d)); });
        mid[0] = [1e9, -1e9]; mid[1] = [1e9, -1e9]; each((q) => { const z = far - q.dot(d); [q.dot(right) / z, q.dot(up) / z].forEach((v, i) => { mid[i][0] = Math.min(mid[i][0], v); mid[i][1] = Math.max(mid[i][1], v); }); });
        c.addScaledVector(right, ((mid[0][0] + mid[0][1]) / 2) * far).addScaledVector(up, ((mid[1][0] + mid[1][1]) / 2) * far);
      }
      return [c.clone().addScaledVector(d, far), c.clone()];
    },
    fly([eye, target], now = false, ms = 1200) { touched = false; if (now || soft) { going = null; camera.position.copy(eye); controls.target.copy(target); controls.update(); quiet = 0; } else going = { from: [camera.position.clone(), controls.target.clone()], to: [eye, target], at: performance.now(), ms }; },
    get touched() { return touched; }, get flying() { return Boolean(going); },
    /** How many points of the window the picture is moved up, to leave room for words below; it glides there. */
    spare(y) { spare.x = y; if (soft) { spare.y = y; size(); } },
    wake() { quiet = 0; },
    /** One picture. ``still``: nothing of what stands there moves. ``turn``: it turns by itself, slowly. */
    step(dt, now, still, turn, quick = 0) {
      if (going) { const k = Math.min(1, (now - going.at) / going.ms); const e = ease(k); camera.position.lerpVectors(going.from[0], going.to[0], e); controls.target.lerpVectors(going.from[1], going.to[1], e); if (k === 1) going = null; }
      else if (turn && !touched) camera.position.sub(controls.target).applyAxisAngle(new THREE.Vector3(0, 1, 0), Math.cos(now / 5200) * 0.0008).add(controls.target);
      if (Math.abs(spare.x - spare.y) > 0.3) { spare.y += (spare.x - spare.y) * (1 - Math.exp(-dt * 5)); const [w, h] = [el.clientWidth, el.clientHeight]; if (picture) picture.oy = spare.y; camera.setViewOffset(w, h, 0, spare.y, w, h); quiet = 0; }
      controls.update(); const moved = shift(); quiet = still && !going && moved < 0.01 ? quiet + 1 : 0;
      // the lamp stands a little elsewhere each time: together the pictures make a wide soft lamp; shadow and mirror take turns, neither is missed for one picture
      if (picture) {
        if (quiet < 2 && pace.took(dt)) size(); const [often, seldom] = [[2, 6], [4, 8], [8, 16]][pace.tier]; // how many pictures go by between two shadows, and two mirrorings
        if (quiet < 50) { jitter = (jitter + 1) % 16; const [x, y] = shiftOf(jitter, 1); const p = key.position; const [px, pz] = [p.x, p.z]; p.x += x * wide * 0.16; p.z += y * wide * 0.16; late = late * 0.95 + dt * 50; if (quiet > 1 || jitter % (late > 34 ? seldom : often) === 1) mirror(); if (!(jitter % often) || quiet > 1) renderer.shadowMap.needsUpdate = true; picture.paint(moved, quiet > 1, quick); p.x = px; p.z = pz; }
        return;
      }
      if (quiet > 10) return; const n = Math.max(0, quiet - 1); const [w, h] = [el.clientWidth, el.clientHeight]; const [x, y] = shiftOf(n); renderer.shadowMap.needsUpdate = n === 0;
      camera.setViewOffset(w, h, x, low() + y, w, h); renderer.render(scene, camera); average.add(n); average.show(); camera.setViewOffset(w, h, 0, low(), w, h);
    },
    where(v) { const p = v.clone().project(camera); return [((p.x + 1) / 2) * el.clientWidth, ((1 - p.y) / 2) * el.clientHeight, p.z < 1]; },
    get tier() { return pace.tier; },
    /** Prepares every shader at once before the first picture, so that nothing stands still when something is seen for the first time (the way of Teardown's kit/warm.js; its licence lies in third_party/teardown). */
    async warm() { if (!picture || !renderer.compileAsync) return; const was = renderer.getRenderTarget(); renderer.setRenderTarget(picture.raw); const done = renderer.compileAsync(scene, camera); renderer.setRenderTarget(was); await done; },
    get shaded() { return shade; },
    dispose() { watch.disconnect(); controls.dispose(); scene.traverse((o) => { o.geometry?.dispose?.(); for (const m of [o.material].flat()) if (m) { for (const v of Object.values(m)) if (v?.isTexture) v.dispose(); m.dispose?.(); } }); scene.environment.dispose(); below?.dispose(); picture?.dispose(); average?.dispose(); renderer.dispose(); renderer.forceContextLoss(); renderer.domElement.remove(); },
  };
}
