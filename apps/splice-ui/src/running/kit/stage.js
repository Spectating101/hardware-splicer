/**
 * The stage a running thing stands on: dark, one hard lamp, a cold one behind it, a mat, bloom, dust; and the ways it is spared on a weak machine.
 * The same for every device. What stands on it and what happens there is the staging (``../stages``).
 */
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { gatherer, shiftOf } from "../../bench/gather.js";
import { drawnBySoftware } from "../../bench/studio.js";
import { Picture } from "./picture.js";

let spotted = null;
/** A soft round light. */
export function spot() { if (spotted) return spotted; const c = document.createElement("canvas"); c.width = c.height = 64; const g = c.getContext("2d"); const d = g.createRadialGradient(32, 32, 0, 32, 32, 32); d.addColorStop(0, "#fff"); d.addColorStop(0.25, "rgba(255,255,255,.5)"); d.addColorStop(1, "rgba(255,255,255,0)"); g.fillStyle = d; g.fillRect(0, 0, 64, 64); spotted = new THREE.CanvasTexture(c); return spotted; }


/** {scene, camera, controls, lamp, clock, soft, small, redden, step, size, fly, mat, plain, dispose}. ``lamp``: what the cut edges of clear parts glow with. */
export function stageOf(el) {
  const soft = drawnBySoftware(); const small = el.clientWidth < 760; const clock = { value: 0 }; const lamp = { value: new THREE.Color(0.55, 0.85, 1.15) };
  const renderer = new THREE.WebGLRenderer({ antialias: soft, powerPreference: "high-performance" });
  const own = window.devicePixelRatio || 1; const fine = Math.max(1, Math.min(own, 2)); let ratio = soft ? 0.5 : fine; // never coarser than the screen; only a processor that draws every point itself takes fewer, and only while something moves
  renderer.setPixelRatio(ratio);
  renderer.shadowMap.enabled = !soft; renderer.shadowMap.type = THREE.PCFShadowMap; renderer.shadowMap.autoUpdate = false;
  el.append(renderer.domElement);
  const scene = new THREE.Scene(); scene.background = new THREE.Color(0x040506); scene.fog = new THREE.Fog(0x040506, 11, 24);
  const camera = new THREE.PerspectiveCamera(27, 1, 0.05, 60);
  const controls = new OrbitControls(camera, renderer.domElement);
  Object.assign(controls, { enableDamping: true, dampingFactor: 0.07, minDistance: 0.3, maxDistance: 14, maxPolarAngle: 1.5, zoomToCursor: true });
{ const room = new THREE.Scene(); room.background = new THREE.Color(0x020304);
  const pane = (w, h, x, y, z, p, c = 0xffffff) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(c).multiplyScalar(p), side: 2 })); m.position.set(x, y, z); m.lookAt(0, 0, 0); room.add(m); };
  pane(5, 1.1, -6, 6, 4, 8, 0xfff0dc); pane(9, 0.4, 2, 6.5, -6, 5, 0xbfd8ff); pane(0.4, 6, 8, 2, -2, 4, 0x9fc4ff); pane(0.5, 5, -8, 2, -3, 6, 0xffd9b0); pane(6, 0.35, 0, 2.2, 9, 3.2);
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(room, 0.012).texture; scene.environmentIntensity = 0.5; }
const key = new THREE.SpotLight(0xffecd2, 420, 30, 0.235, 0.95, 1.9); key.position.set(-5.2, 8.2, 4.6); key.castShadow = true; key.shadow.mapSize.setScalar(soft ? 1024 : 2048); key.shadow.bias = -0.0004; key.shadow.normalBias = 0.012; key.shadow.radius = 5;
const rim = new THREE.SpotLight(0x8fb8ff, 26, 14, 0.3, 0.8, 1.9); rim.position.set(3.4, 4.2, -5.4); rim.target.position.set(0, 0.5, 0); scene.add(rim.target);
const inside = new THREE.PointLight(0xffe2bd, 1.5, 2.6, 1.6); inside.position.set(0.25, 0.62, 0.5); scene.add(inside);
scene.add(key, key.target, rim);
const alarm = new THREE.PointLight(0xff2a1c, 0, 9, 1.7); alarm.position.set(0.3, 3.2, 1.6); scene.add(alarm);

  const picture = soft ? null : new Picture(renderer, scene, camera, null, { film: 1, corner: 0.62, glow: [0.62, 0.72, 1.0] }); const average = soft ? gatherer(renderer) : null;
  renderer.toneMapping = soft ? THREE.ACESFilmicToneMapping : THREE.NoToneMapping;
renderer.toneMappingExposure = 1.15;

  if (soft) { scene.environment = null; rim.visible = inside.visible = false; key.castShadow = false; scene.add(new THREE.HemisphereLight(0xaec4e0, 0x1a1c20, 0.9)); }
  let red = 0; let held = false; let shade = 0; let late = 0; let every = 0.16; let going = null; let quiet = 0; const seen = { p: new THREE.Vector3(), was: new THREE.Vector3(9, 9, 9), eye: new THREE.Vector3() };
  const low = small ? 60 : 26; const size = () => { const [w, h] = [el.clientWidth || 1, el.clientHeight || 1]; quiet = 0; renderer.setPixelRatio(ratio); renderer.setSize(w, h); picture?.size(w, h, ratio, low); camera.aspect = w / h; camera.setViewOffset(w, h, 0, low, w, h); camera.updateProjectionMatrix(); };
  /** How many points of the screen the picture has shifted since the last one. */
  const shift = () => { const p = seen.p.copy(controls.target).project(camera); const d = Math.hypot(p.x - seen.was.x, p.y - seen.was.y) * el.clientWidth * ratio * 0.5 + camera.position.distanceTo(seen.eye) * 160; seen.was.copy(p); seen.eye.copy(camera.position); return d; };
  /** Without a graphics card: coarse while it moves; at rest at full size, and gathered. */
  const plainly = () => {
    if (quiet < 2) { if (ratio !== 0.5) { ratio = 0.5; const q = quiet; size(); quiet = q; } renderer.render(scene, camera); return; }
    const n = quiet - 2; if (n >= 8) return; if (!n) { ratio = 1; size(); quiet = 2; }
    const [w, h] = [el.clientWidth, el.clientHeight]; const [x, y] = shiftOf(n); camera.setViewOffset(w, h, x, low + y, w, h); renderer.render(scene, camera); average.add(n); average.show(); camera.setViewOffset(w, h, 0, low, w, h);
  };
  const watch = new ResizeObserver(size); watch.observe(el); size();
  controls.addEventListener("start", () => { going = null; });
  return {
    THREE, renderer, scene, camera, controls, lamp, clock, soft, small, picture,
    /** The light of the whole stage turns red for a moment; ``stays``: a little of it is left while the thing says that it has cut. */
    redden(flash, stays) { if (flash) red = 1; held = Boolean(stays); },
    shadows() { renderer.shadowMap.needsUpdate = true; },
    /** To a place ([[camera], [target]]), at once or flown. A narrow window stands further back. */
    fly(to, now = false, at = performance.now()) { const [p, q] = to.map((v) => new THREE.Vector3(...v)); p.sub(q).multiplyScalar(Math.max(1, 1.62 / camera.aspect)).add(q); if (now) { going = null; camera.position.copy(p); controls.target.copy(q); } else going = { from: [camera.position.clone(), controls.target.clone()], to: [p, q], at }; },
    /** Something else than time or the eye has changed: a picture at rest is begun anew. */
    wake() { quiet = 0; renderer.shadowMap.needsUpdate = true; },
    /** One picture. ``drift``: nobody has touched it, so it turns a little by itself. ``held``: the clock stands, so the picture comes to rest and is gathered. */
    step(dt, now, drift, held_ = false) {
      clock.value += dt; red *= Math.exp(-dt * 0.75); alarm.intensity = 14 * red + (held ? 0.8 : 0);
      { const q = Math.min(1, red * 1.3); lamp.value.setRGB(0.55 + 0.85 * q, 0.85 - 0.72 * q, 1.15 - 1.05 * q); key.color.setRGB(1 - 0.35 * q, 0.925 - 0.66 * q, 0.823 - 0.64 * q); rim.color.setRGB(0.56 + 0.44 * q, 0.72 - 0.6 * q, 1 - 0.85 * q); }
      if (going) { const k = Math.min(1, (now - going.at) / 1100); const e = k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2; camera.position.lerpVectors(going.from[0], going.to[0], e); controls.target.lerpVectors(going.from[1], going.to[1], e); if (k === 1) going = null; }
      else if (drift) camera.position.sub(controls.target).applyAxisAngle(new THREE.Vector3(0, 1, 0), Math.cos(clock.value * 0.16) * 0.0011).add(controls.target);
      controls.update(); if ((shade += dt) > every) { shade = 0; renderer.shadowMap.needsUpdate = true; }
      const moved = shift(); quiet = held_ && moved < 0.01 ? quiet + 1 : 0;
      if (picture) picture.paint(moved, quiet > 1); else plainly();
    },
    /** The machine draws too slowly: the shadows follow less often. The sharpness is never touched. */
    ease(ms) { late = late * 0.95 + ms * 0.05; if (late > 30 && clock.value > 2) every = 0.5; },
    mat: () => mat(scene), dust: () => { if (!soft) dust(scene, clock, lamp); }, plain: (root, keep) => { if (soft) plain(root, keep); }, size,
    /** Where a place of the scene is in the window. */
    where(v) { const p = v.clone().project(camera); return [((p.x + 1) / 2) * el.clientWidth, ((1 - p.y) / 2) * el.clientHeight, p.z < 1]; },
    dispose() { watch.disconnect(); controls.dispose(); scene.traverse((o) => { o.geometry?.dispose?.(); for (const x of [o.material].flat()) { if (!x) continue; for (const v of Object.values(x)) if (v?.isTexture && v !== spotted) v.dispose(); x.dispose?.(); } }); picture?.dispose(); average?.dispose(); renderer.dispose(); renderer.forceContextLoss(); renderer.domElement.remove(); },
  };
}

/** The mat of a workbench under it: only for the look. */
function mat(scene) {
  const c = document.createElement("canvas"); c.width = c.height = 2048; const g = c.getContext("2d");
  g.fillStyle = "#0c2a2b"; g.fillRect(0, 0, 2048, 2048); const step = 2048 / 48;
  for (let i = 0; i <= 48; i += 1) { g.strokeStyle = i % 4 ? "rgba(120,190,185,.10)" : "rgba(150,215,205,.26)"; g.lineWidth = i % 4 ? 1.2 : 2.2; g.beginPath(); g.moveTo(i * step, 0); g.lineTo(i * step, 2048); g.moveTo(0, i * step); g.lineTo(2048, i * step); g.stroke(); }
  for (let i = 0; i < 260; i += 1) { g.strokeStyle = `rgba(200,230,225,${Math.random() * 0.06})`; g.lineWidth = 1; const x = Math.random() * 2048, y = Math.random() * 2048, a = Math.random() * 6.3, l = Math.random() * 160; g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.cos(a) * l, y + Math.sin(a) * l); g.stroke(); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  const shape = new THREE.Shape(); const [w, h, r] = [4.9, 3.75, 0.16]; shape.moveTo(-w / 2 + r, -h / 2); shape.lineTo(w / 2 - r, -h / 2); shape.absarc(w / 2 - r, -h / 2 + r, r, -Math.PI / 2, 0); shape.lineTo(w / 2, h / 2 - r); shape.absarc(w / 2 - r, h / 2 - r, r, 0, Math.PI / 2); shape.lineTo(-w / 2 + r, h / 2); shape.absarc(-w / 2 + r, h / 2 - r, r, Math.PI / 2, Math.PI); shape.lineTo(-w / 2, -h / 2 + r); shape.absarc(-w / 2 + r, -h / 2 + r, r, Math.PI, Math.PI * 1.5);
  const geo = new THREE.ExtrudeGeometry(shape, { depth: 0.035, bevelSize: 0.012, bevelThickness: 0.012, curveSegments: 10 }).rotateX(-Math.PI / 2); const uv = geo.attributes.uv; for (let i = 0; i < uv.count; i += 1) uv.setXY(i, geo.attributes.position.getX(i) / 4.9 + 0.5, geo.attributes.position.getZ(i) / 4.9 + 0.5);
  const sheet = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ map: t, roughness: 0.8, metalness: 0, envMapIntensity: 0.12 })); sheet.position.set(-0.12, -0.047, 0.36); sheet.receiveShadow = true; scene.add(sheet);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(16, 64).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x07080a, roughness: 0.95, metalness: 0, envMapIntensity: 0 })); floor.position.y = -0.062; floor.receiveShadow = true; scene.add(floor);
}

/** Dust in the light, only for the look. */
function dust(scene, clock, lamp) {
  const n = 420; const g = new THREE.BufferGeometry(); const at = new Float32Array(n * 3); const seed = new Float32Array(n); for (let i = 0; i < n; i += 1) { at.set([(Math.random() - 0.5) * 5, Math.random() * 2.4, (Math.random() - 0.4) * 4], i * 3); seed[i] = Math.random(); } g.setAttribute("position", new THREE.BufferAttribute(at, 3)); g.setAttribute("seed", new THREE.BufferAttribute(seed, 1));
  const m = new THREE.Points(g, new THREE.ShaderMaterial({ uniforms: { now: clock, lamp }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, vertexShader: "attribute float seed; uniform float now; varying float vA; void main() { vec3 p = position; p.x += sin(now * 0.11 + seed * 50.0) * 0.35; p.y = mod(p.y + now * (0.012 + 0.02 * seed), 2.4); p.z += cos(now * 0.09 + seed * 70.0) * 0.3; vec4 q = modelViewMatrix * vec4(p, 1.0); vA = (0.35 + 0.65 * sin(now * 0.7 + seed * 90.0)) * smoothstep(0.0, 0.3, p.y) * (1.0 - smoothstep(1.7, 2.4, p.y)) * (1.0 - smoothstep(1.0, 2.4, length(p.xz))); gl_PointSize = (4.0 + 7.0 * seed) * 3.0 / -q.z; gl_Position = projectionMatrix * q; }", fragmentShader: "uniform vec3 lamp; varying float vA; void main() { float d = length(gl_PointCoord - 0.5) * 2.0; gl_FragColor = vec4(mix(vec3(1.0, 0.86, 0.66), lamp, 0.25) * max(vA, 0.0) * 0.34 * exp(-d * d * 4.0) * step(d, 1.0), 1.0); }" })); m.frustumCulled = false; scene.add(m);
}
/** No graphics card: the processor draws every point itself. Simple surfaces and no sheen; the same story. ``keep``: meshes with a look of their own. */
function plain(root, keep = new Set()) {
  const was = new Map(); const easy = (m) => { if (!m.isMeshStandardMaterial) return m; if (!was.has(m)) { const metal = m.metalness > 0.5; was.set(m, new THREE.MeshLambertMaterial({ name: m.name, map: m.map, color: m.map ? 0xffffff : m.color.clone().multiplyScalar(metal ? 0.75 : 1), emissive: m.emissive, emissiveIntensity: m.emissiveIntensity })); } return was.get(m); };
  root.traverse((o) => { if (o.isMesh && !Array.isArray(o.material) && !keep.has(o)) o.material = easy(o.material); });
}
