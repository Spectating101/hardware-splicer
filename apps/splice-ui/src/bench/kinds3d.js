/**
 * What a part looks like, by what it gives: a motor is a motor, a board carries chips. No device is known here and no size: these are signs with a body, and the
 * picture says so. Each returns {group, plug}: the thing, standing on y = 0, about 1 to 2 across, and the point where its cable goes in.
 */
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

const std = (color, roughness = 0.6, metalness = 0, more = {}) => new THREE.MeshStandardMaterial({ color, roughness, metalness, ...more });
const M = {
  steel: std(0xc9cdd2, 0.28, 1), dark: std(0x3b4046, 0.45, 0.6), gold: std(0xd9ab4e, 0.3, 1), copper: std(0xc77b4a, 0.35, 1), black: std(0x1b1e22, 0.55), rubber: std(0x24272b, 0.85), white: std(0xeef0f1, 0.5), ivory: std(0xe4dfd2, 0.6),
  chip: std(0x202327, 0.5, 0.05), red: std(0xc23a32, 0.5), blue: std(0x2b63c4, 0.5), foil: std(0xb9bec6, 0.35, 0.7), brass: std(0xc9a24b, 0.3, 1), belt: std(0x2a2d31, 0.8), tan: std(0xb98a4a, 0.55), green: std(0x2a6a55, 0.55),
  lens: new THREE.MeshPhysicalMaterial({ color: 0x10151f, roughness: 0.05, clearcoat: 1, clearcoatRoughness: 0.03 }), clear: new THREE.MeshPhysicalMaterial({ color: 0xdfe9f0, roughness: 0.05, transparent: true, opacity: 0.28, depthWrite: false }),
};
const add = (g, geometry, material, x = 0, y = 0, z = 0, turn) => { const m = new THREE.Mesh(geometry, material); m.position.set(x, y, z); if (turn) m.rotation.set(...turn); m.castShadow = m.receiveShadow = true; g.add(m); return m; };
const box = (w, h, d, r = 0.02) => new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2.01, h / 2.01, d / 2.01));
const cyl = (r, h, n = 48, r2 = r) => new THREE.CylinderGeometry(r, r2, h, n);
const random = (seed) => { let s = seed; return () => { s = (s * 16807) % 2147483647; return s / 2147483647; }; };

/** Solder mask with traces, vias and white print, drawn once for each size. */
function boardFace(w, d, seed, tint = "#1f5d4b") {
  const c = document.createElement("canvas"); const k = 340; c.width = Math.round(w * k); c.height = Math.round(d * k);
  const x = c.getContext("2d"); const r = random(seed);
  x.fillStyle = tint; x.fillRect(0, 0, c.width, c.height);
  x.lineJoin = "round"; x.lineCap = "round";
  for (let i = 0; i < w * d * 42; i += 1) { // traces run along, turn by 45 degrees and end in a via
    let [px, py] = [r() * c.width, r() * c.height]; const flat = r() > 0.5; const wide = r() > 0.88 ? 7 : 2.6;
    x.strokeStyle = r() > 0.5 ? "rgba(92,170,140,0.5)" : "rgba(12,48,38,0.55)"; x.lineWidth = wide; x.beginPath(); x.moveTo(px, py);
    for (let j = 0; j < 3; j += 1) { const l = (0.08 + r() * 0.3) * k; const s = r() > 0.5 ? 1 : -1; if (j % 2) { px += s * l * 0.35; py += l * 0.35; } else if (flat) px += s * l; else py += s * l; x.lineTo(px, py); }
    x.stroke(); x.fillStyle = "#d8b25a"; x.beginPath(); x.arc(px, py, 4.2, 0, 7); x.fill(); x.fillStyle = "#123c30"; x.beginPath(); x.arc(px, py, 1.7, 0, 7); x.fill();
  }
  x.strokeStyle = "rgba(240,244,240,0.75)"; x.lineWidth = 2; x.fillStyle = "rgba(240,244,240,0.8)"; x.font = "15px monospace";
  for (let i = 0; i < w * d * 7; i += 1) { const [px, py] = [r() * c.width, r() * c.height]; x.strokeRect(px, py, 24 + r() * 34, 14 + r() * 20); x.fillText(["R", "C", "U", "L", "Q"][Math.floor(r() * 5)] + Math.floor(r() * 90), px, py - 4); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
function board(g, w, d, seed = 7, { parts = 1, tint } = {}) {
  const face = std(0xffffff, 0.42, 0.05, { map: boardFace(w, d, seed, tint) }); const edge = std(0x9a8a55, 0.7);
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, 0.05, d), [edge, edge, face, face, edge, edge]); m.position.y = 0.085; m.castShadow = m.receiveShadow = true; g.add(m);
  const r = random(seed + 3); const top = 0.11; const at = [];
  const free = (x, z, a, b) => { if (at.some((o) => Math.abs(o[0] - x) < (o[2] + a) / 2 + 0.03 && Math.abs(o[1] - z) < (o[3] + b) / 2 + 0.03)) return false; at.push([x, z, a, b]); return true; };
  const put = (a, b, f, tries = 30) => { for (let i = 0; i < tries; i += 1) { const [x, z] = [(r() - 0.5) * (w - a - 0.12), (r() - 0.5) * (d - b - 0.12)]; if (free(x, z, a, b)) { f(x, z); return; } } };
  const legs = (x, z, s) => { const n = Math.round(s / 0.055); const pin = new THREE.InstancedMesh(new THREE.BoxGeometry(0.022, 0.018, 0.075), M.steel, n * 4); const o = new THREE.Object3D(); let i = 0; for (const k of [0, 1, 2, 3]) for (let j = 0; j < n; j += 1) { const u = (j - (n - 1) / 2) * 0.052; o.position.set(k < 2 ? u : (k === 2 ? 1 : -1) * (s / 2 + 0.03), 0.01, k < 2 ? (k ? 1 : -1) * (s / 2 + 0.03) : u); o.rotation.y = k < 2 ? 0 : Math.PI / 2; o.updateMatrix(); pin.setMatrixAt(i, o.matrix); i += 1; } pin.position.set(x, top, z); pin.castShadow = true; g.add(pin); };
  put(0.5, 0.5, (x, z) => { add(g, box(0.42, 0.07, 0.42, 0.012), M.chip, x, top + 0.04, z); legs(x, z, 0.42); add(g, cyl(0.02, 0.003, 16), M.dark, x - 0.15, top + 0.077, z - 0.15); });
  for (let i = 0; i < 2 * parts; i += 1) put(0.32, 0.24, (x, z) => { add(g, box(0.26, 0.055, 0.16, 0.01), M.chip, x, top + 0.03, z); });
  for (let i = 0; i < 3 * parts; i += 1) put(0.2, 0.2, (x, z) => { const h = 0.16 + r() * 0.14; add(g, cyl(0.08, h, 32), M.blue, x, top + h / 2, z); add(g, cyl(0.078, 0.006, 32), M.foil, x, top + h + 0.002, z); });
  for (let i = 0; i < 2 * parts; i += 1) put(0.24, 0.24, (x, z) => { add(g, box(0.2, 0.11, 0.2, 0.02), M.dark, x, top + 0.055, z); add(g, cyl(0.075, 0.012, 32), M.copper, x, top + 0.112, z); });
  const small = Math.round(w * d * 26 * parts); const chips = new THREE.InstancedMesh(new THREE.BoxGeometry(0.05, 0.022, 0.028), M.tan, small); const o = new THREE.Object3D(); for (let i = 0; i < small; i += 1) { let [x, z, n] = [0, 0, 0]; do { x = (r() - 0.5) * (w - 0.12); z = (r() - 0.5) * (d - 0.12); n += 1; } while (n < 12 && !free(x, z, 0.06, 0.04)); o.position.set(x, top + 0.012, z); o.rotation.y = r() > 0.5 ? 0 : Math.PI / 2; o.updateMatrix(); chips.setMatrixAt(i, o.matrix); } chips.castShadow = true; g.add(chips);
}
const wires = (g, from, colours = [M.red, M.black]) => colours.forEach((m, i) => { const z = (i - (colours.length - 1) / 2) * 0.06; const c = new THREE.CatmullRomCurve3([new THREE.Vector3(from[0], from[1], from[2] + z), new THREE.Vector3(from[0] - 0.12, from[1] * 0.7, from[2] + z * 1.3), new THREE.Vector3(from[0] - 0.3, 0.05, from[2] + z * 1.2)]); add(g, new THREE.TubeGeometry(c, 20, 0.018, 8), m); });

export const KINDS = {
  chip: (g, n) => { board(g, 1.3, 0.95, 11 + n); return [-0.62, 0.14, 0]; },
  motor: (g) => { add(g, cyl(0.27, 0.72, 64), M.steel, 0, 0.3, 0, [0, 0, Math.PI / 2]); add(g, cyl(0.272, 0.06, 64), M.dark, -0.34, 0.3, 0, [0, 0, Math.PI / 2]); add(g, cyl(0.1, 0.06, 32), M.brass, 0.39, 0.3, 0, [0, 0, Math.PI / 2]); add(g, cyl(0.035, 0.34, 24), M.steel, 0.52, 0.3, 0, [0, 0, Math.PI / 2]);
    const teeth = 18; for (let i = 0; i < teeth; i += 1) { const a = (i / teeth) * Math.PI * 2; add(g, new THREE.BoxGeometry(0.13, 0.024, 0.024), M.brass, 0.58, 0.3 + Math.sin(a) * 0.1, Math.cos(a) * 0.1, [a, 0, 0]); } add(g, cyl(0.095, 0.13, 32), M.brass, 0.58, 0.3, 0, [0, 0, Math.PI / 2]); add(g, box(0.5, 0.06, 0.62), M.dark, 0, 0.03, 0); wires(g, [-0.36, 0.34, 0]); return [-0.66, 0.05, 0]; },
  screen: (g) => { add(g, box(1.5, 0.06, 0.95, 0.03), M.black, 0, 0.05, 0); const c = document.createElement("canvas"); c.width = 512; c.height = 320; const x = c.getContext("2d"); const s = x.createLinearGradient(0, 0, 512, 320); s.addColorStop(0, "#12315f"); s.addColorStop(1, "#2f86b8"); x.fillStyle = s; x.fillRect(0, 0, 512, 320); x.fillStyle = "rgba(255,255,255,.85)"; for (let i = 0; i < 8; i += 1) x.fillRect(38, 48 + i * 28, 90 + ((i * 73) % 250), 9); x.fillStyle = "#ffb347"; x.fillRect(360, 200, 110, 72); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; add(g, new THREE.PlaneGeometry(1.36, 0.82), new THREE.MeshStandardMaterial({ color: 0x050709, roughness: 0.12, emissive: 0xffffff, emissiveMap: t, emissiveIntensity: 0.75 }), 0, 0.084, 0, [-Math.PI / 2, 0, 0]); add(g, box(0.3, 0.012, 0.2), M.tan, -0.84, 0.03, 0); return [-0.98, 0.03, 0]; },
  battery: (g) => { add(g, box(1.15, 0.14, 0.72, 0.05), M.foil, 0, 0.09, 0); add(g, box(0.8, 0.145, 0.5, 0.01), M.white, 0.04, 0.092, 0); add(g, box(0.5, 0.147, 0.08, 0.01), M.black, 0.04, 0.094, -0.12); add(g, box(0.1, 0.09, 0.62), M.tan, -0.6, 0.07, 0); wires(g, [-0.62, 0.08, 0], [M.red, M.black, M.white]); return [-0.94, 0.05, 0]; },
  supply: (g) => { board(g, 1.2, 0.72, 29, { parts: 0.5, tint: "#8a6a35" }); add(g, box(0.36, 0.34, 0.34), M.dark, 0.1, 0.3, 0); add(g, box(0.38, 0.2, 0.28), std(0xe0b83c, 0.5), 0.1, 0.3, 0); add(g, cyl(0.13, 0.36), M.black, -0.32, 0.29, 0.1); add(g, cyl(0.128, 0.008), M.foil, -0.32, 0.472, 0.1); add(g, box(0.05, 0.36, 0.5), M.foil, 0.46, 0.29, 0); wires(g, [-0.58, 0.14, 0]); return [-0.88, 0.05, 0]; },
  camera: (g) => { add(g, box(0.56, 0.16, 0.56, 0.05), M.dark, 0, 0.1, 0); add(g, cyl(0.21, 0.12, 64), M.black, 0, 0.23, 0); add(g, cyl(0.17, 0.02, 64), M.steel, 0, 0.292, 0); add(g, new THREE.SphereGeometry(0.15, 48, 24, 0, 6.3, 0, 1.1), M.lens, 0, 0.225, 0); add(g, box(0.5, 0.012, 0.18), M.tan, -0.5, 0.03, 0); return [-0.74, 0.03, 0]; },
  air: (g) => { add(g, box(0.3, 0.06, 0.4), M.green, -0.1, 0.05, 0); add(g, box(0.2, 0.05, 0.26, 0.01), M.steel, -0.1, 0.1, 0); add(g, cyl(0.06, 0.12, 32), M.gold, 0.2, 0.09, 0, [0, 0, Math.PI / 2]); add(g, cyl(0.055, 0.9, 32, 0.075), M.rubber, 0.36, 0.5, 0); add(g, new THREE.SphereGeometry(0.075, 32, 16), M.rubber, 0.36, 0.08, 0); return [-0.28, 0.06, 0]; },
  sound: (g) => { add(g, cyl(0.42, 0.08, 72), M.steel, 0, 0.07, 0); add(g, new THREE.TorusGeometry(0.33, 0.045, 20, 72), M.rubber, 0, 0.12, 0, [Math.PI / 2, 0, 0]); add(g, new THREE.CylinderGeometry(0.31, 0.12, 0.09, 72, 1, true), std(0x3a3d42, 0.9, 0, { side: THREE.DoubleSide }), 0, 0.09, 0); add(g, new THREE.SphereGeometry(0.13, 48, 20, 0, 6.3, 0, 1.3), M.dark, 0, 0.04, 0); wires(g, [-0.4, 0.09, 0]); return [-0.7, 0.05, 0]; },
  light: (g) => { add(g, box(1.4, 0.05, 0.22), M.white, 0, 0.05, 0); for (let i = 0; i < 7; i += 1) { add(g, box(0.1, 0.03, 0.1), M.ivory, -0.57 + i * 0.19, 0.09, 0); add(g, box(0.07, 0.012, 0.07), new THREE.MeshStandardMaterial({ color: 0xfff2c8, emissive: 0xffdc86, emissiveIntensity: 1.6 }), -0.57 + i * 0.19, 0.107, 0); } wires(g, [-0.7, 0.06, 0]); return [-1, 0.05, 0]; },
  sense: (g) => { board(g, 0.62, 0.42, 51, { parts: 0.25 }); add(g, box(0.1, 0.34, 0.24), M.black, 0.08, 0.27, 0); add(g, box(0.1, 0.34, 0.24), M.black, 0.28, 0.27, 0); add(g, box(0.3, 0.08, 0.24), M.black, 0.18, 0.15, 0); add(g, new THREE.CylinderGeometry(0.5, 0.5, 0.008, 96, 1, false, -0.5, 1), M.clear, 0.18, 0.36, -0.3, [Math.PI / 2, 0, 0]); return [-0.3, 0.12, 0]; },
  keys: (g) => { add(g, box(1.1, 0.07, 0.5), M.green, 0, 0.06, 0); for (let i = 0; i < 10; i += 1) add(g, box(0.15, 0.09, 0.15, 0.03), i === 4 ? M.blue : M.ivory, -0.4 + (i % 5) * 0.2, 0.13, i < 5 ? -0.11 : 0.11); return [-0.55, 0.07, 0]; },
  store: (g) => { add(g, box(0.8, 0.05, 0.42), M.green, 0, 0.06, 0); for (const x of [-0.18, 0.18]) add(g, box(0.28, 0.05, 0.3, 0.01), M.chip, x, 0.105, 0); for (let i = 0; i < 12; i += 1) add(g, box(0.035, 0.052, 0.08, 0.004), M.gold, -0.36 + i * 0.065, 0.06, 0.19); return [-0.42, 0.06, 0]; },
  port: (g) => { board(g, 0.7, 0.5, 71, { parts: 0.25 }); for (const z of [-0.13, 0.13]) { add(g, box(0.34, 0.17, 0.2, 0.015), M.steel, 0.24, 0.2, z); add(g, box(0.02, 0.1, 0.14, 0.004), M.black, 0.405, 0.2, z); } return [-0.34, 0.12, 0]; },
  fan: (g) => { const f = 0.42; for (const [x, z, w, d] of [[0, f, 0.92, 0.08], [0, -f, 0.92, 0.08], [f, 0, 0.08, 0.92], [-f, 0, 0.08, 0.92]]) add(g, box(w, 0.22, d), M.black, x, 0.13, z); add(g, cyl(0.13, 0.16, 48), M.dark, 0, 0.13, 0); for (let i = 0; i < 9; i += 1) { const a = (i / 9) * Math.PI * 2; add(g, box(0.27, 0.016, 0.15), M.dark, Math.cos(a) * 0.24, 0.13, Math.sin(a) * 0.24, [0.5, -a, 0]); } wires(g, [-0.45, 0.12, 0]); return [-0.75, 0.05, 0]; },
  pump: (g) => { add(g, cyl(0.26, 0.4, 56), M.ivory, 0, 0.23, 0); add(g, cyl(0.2, 0.2, 48), M.steel, 0, 0.52, 0); for (const z of [-0.12, 0.12]) add(g, new THREE.TubeGeometry(new THREE.CatmullRomCurve3([new THREE.Vector3(0.2, 0.2, z), new THREE.Vector3(0.42, 0.22, z * 1.6), new THREE.Vector3(0.6, 0.06, z * 2.4)]), 24, 0.045, 14), M.clear); wires(g, [-0.2, 0.56, 0]); return [-0.5, 0.05, 0]; },
  gear: (g) => { for (const [r, x, z, n, h] of [[0.34, -0.12, 0, 30, 0.12], [0.17, 0.4, 0.05, 15, 0.12]]) { add(g, cyl(r, h, 64), M.ivory, x, 0.1, z); for (let i = 0; i < n; i += 1) { const a = (i / n) * Math.PI * 2; add(g, box(0.045, h, 0.035, 0.006), M.ivory, x + Math.cos(a) * (r + 0.015), 0.1, z + Math.sin(a) * (r + 0.015), [0, -a, 0]); } add(g, cyl(r * 0.3, 0.26, 32), M.steel, x, 0.14, z); } return [-0.46, 0.08, 0]; },
  case: (g) => { add(g, box(1.2, 0.05, 0.8, 0.02), M.ivory, 0, 0.04, 0); for (const [x, z, w, d] of [[0, 0.38, 1.2, 0.04], [0, -0.38, 1.2, 0.04], [0.58, 0, 0.04, 0.8], [-0.58, 0, 0.04, 0.8]]) add(g, box(w, 0.3, d, 0.015), M.ivory, x, 0.17, z); for (const x of [-0.46, 0.46]) for (const z of [-0.27, 0.27]) add(g, cyl(0.05, 0.16, 24), M.ivory, x, 0.13, z); return [-0.62, 0.1, 0]; },
};
/** The middle board, larger, with a socket for every cable that leaves it. ``sockets``: how many at the left and at the right. */
export function middle(kind, [left, right]) {
  const g = new THREE.Group(); const d = Math.max(1.5, Math.max(left, right) * 0.62); const w = 1.75;
  if (kind === "chip") board(g, w, d, 5, { parts: 1.7 }); else { add(g, box(w * 0.8, 0.3, d * 0.6, 0.06), M.foil, 0, 0.17, 0); const k = new THREE.Group(); (KINDS[kind] ?? KINDS.case)(k, 0); k.position.y = 0.3; g.add(k); }
  const at = (n, side) => Array.from({ length: n }, (_, i) => { const z = ((i + 0.5) / n - 0.5) * (d - 0.2); const x = side * (w / 2 - 0.08); if (kind === "chip") { add(g, box(0.16, 0.12, 0.3, 0.015), M.white, x, 0.17, z); add(g, box(0.08, 0.1, 0.22, 0.008), M.black, x + side * 0.045, 0.18, z); } return new THREE.Vector3(x + side * 0.08, 0.17, z); });
  return { group: g, sockets: [at(left, -1), at(right, 1)], size: [w, d] };
}
export function thing(kind, n = 0) { const g = new THREE.Group(); const plug = (KINDS[kind] ?? KINDS.case)(g, n); return { group: g, plug: new THREE.Vector3(...plug) }; }
