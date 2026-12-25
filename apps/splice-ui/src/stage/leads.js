/** Light that runs in a lead the way the current goes, and the lead one draws oneself from one device to another. No device is known here. */
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

/** A soft point of light: where something is asked for. */
export function spark(scene, colour) {
  const c = document.createElement("canvas"); c.width = c.height = 64; const g = c.getContext("2d"); if (g) { const d = g.createRadialGradient(32, 32, 0, 32, 32, 32); d.addColorStop(0, "#fff"); d.addColorStop(0.16, "rgba(255,255,255,.75)"); d.addColorStop(0.4, "rgba(255,255,255,.16)"); d.addColorStop(1, "rgba(255,255,255,0)"); g.fillStyle = d; g.fillRect(0, 0, 64, 64); }
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), color: new THREE.Color(colour).multiplyScalar(2.6), blending: THREE.AdditiveBlending, transparent: true, depthWrite: false, depthTest: false })); s.renderOrder = 30; s.visible = false; s.raycast = () => {}; scene.add(s); return s;
}

/** Four colours and no more: what feeds, what charges, what is said, what is refused. */
export const COLOUR = { supply: 0xff8a1c, motor: 0xff8a1c, power: 0xff8a1c, charge: 0x2ee67f, data: 0x3f9bff, signal: 0x3f9bff, refused: 0xff2a1c };

const vertex = "varying vec2 vAt; varying vec3 vN, vP; void main() { vAt = uv; vN = normalize(normalMatrix * normal); vec4 p = modelViewMatrix * vec4(position, 1.0); vP = -p.xyz; gl_Position = projectionMatrix * p; }";
/** The same, a little nearer to the eye: light laid on a cable that is drawn must not dip under its skin where the two do not bend alike. */
const above = vertex.replace("vP = -p.xyz;", "vP = -p.xyz; p.xyz *= 1.0 - 0.02 / length(p.xyz);");
/** ``skin``: a cable of its own with the light in it; without it, only the light, laid on a cable that is there. */
const inside = (skin) => `uniform vec3 colour; uniform float on, along, len, reach, dim, gap; varying vec2 vAt; varying vec3 vN, vP; void main() { if (vAt.x > reach || abs(vAt.x - 0.52) < gap) discard; float f = pow(1.0 - abs(dot(normalize(vN), normalize(vP))), 1.4); float q = fract(vAt.x * len - along);
  float bead = smoothstep(0.80, 0.93, q) * (1.0 - smoothstep(0.985, 1.0, q)); float tail = pow(q, 5.0) * (1.0 - smoothstep(0.96, 1.0, q)); vec3 light = colour * on * ${skin ? "1.0" : "1.7"} * (0.5 + 0.7 * f + 1.1 * tail + 4.5 * bead);
  ${skin ? "vec3 n = normalize(vN); float up = max(0.0, dot(n, normalize(vec3(-0.4, 0.8, 0.5)))); vec3 body = colour * (0.03 + 0.10 * up) + vec3(0.35) * pow(up, 30.0); gl_FragColor = vec4(body + light, 1.0);" : "gl_FragColor = vec4(light * dim, 1.0);"} }`;
const lightOf = (colour, len, dim, skin) => new THREE.ShaderMaterial({ uniforms: { colour: { value: new THREE.Color(colour) }, on: { value: 0 }, along: { value: 0 }, len: { value: len }, reach: { value: 1 }, gap: { value: 0 }, dim }, vertexShader: skin ? vertex : above, fragmentShader: inside(skin), ...(skin ? {} : { transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }) });

/** The leads a file names, each with its light: it lies on the cable that is drawn and moves with it. */
export function ways(runs, dim) {
  return runs.map((r) => {
    const wide = r.is === "data" ? Math.min(r.d / 2, 0.0011) : r.d / 2 + 0.0005; // in a flat cable the light is one wire of it, not the whole band
    const curve = new THREE.CatmullRomCurve3(r.at, false, "centripetal"); const mm = curve.getLength() * 1000;
    const m = new THREE.Mesh(new THREE.TubeGeometry(curve, Math.min(1000, Math.max(40, Math.round(mm * 1.2))), wide, 10), lightOf(COLOUR[r.is] ?? COLOUR[r.wire] ?? COLOUR.supply, Math.max(1, Math.round(mm / 34)), dim, false));
    const glow = new THREE.Mesh(new THREE.TubeGeometry(curve, Math.min(1000, Math.max(30, Math.round(mm * 1.2))), wide + 0.0037, 8), new THREE.ShaderMaterial({ uniforms: m.material.uniforms, vertexShader: above, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
      fragmentShader: "uniform vec3 colour; uniform float on, along, len, dim; varying vec2 vAt; varying vec3 vN, vP; void main() { float mid = pow(abs(dot(normalize(vN), normalize(vP))), 3.0); float q = fract(vAt.x * len - along); gl_FragColor = vec4(colour * on * dim * mid * (0.22 + 0.7 * pow(q, 4.0) * (1.0 - smoothstep(0.93, 1.0, q))), 1.0); }" })); // the air round a lead that carries something
    glow.renderOrder = 6; glow.raycast = () => {}; m.add(glow);
    m.renderOrder = 6; m.raycast = () => {}; m.matrixAutoUpdate = false; m.matrix.copy(r.frame); r.node.add(m);
    return { ...r, mesh: m, u: m.material.uniforms, want: 0, speed: r.is === "data" ? 1.6 : 0.8 };
  });
}
export function flow(list, dt) {
  for (const w of list) { const { u } = w; u.on.value += (w.want - u.on.value) * (1 - Math.exp(-dt * (w.want > u.on.value ? 9 : 6))); u.along.value += dt * w.speed * Math.min(1, u.on.value * 1.5); w.mesh.visible = u.on.value > 0.01; }
}

/**
 * A piece that belongs between two devices, as a board with screw terminals at both ends and a chip: that much every driver board has; HS knows its figures, not its look.
 * Missing, the same board stands there as an amber ghost.
 */
function pieceOf(there, drawn) {
  const on = { value: 1 };
  const ghost = () => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { on, colour: { value: new THREE.Color(COLOUR.supply) } }, vertexShader: vertex, fragmentShader: "uniform vec3 colour; uniform float on; varying vec2 vAt; varying vec3 vN, vP; void main() { float f = pow(1.0 - abs(dot(normalize(vN), normalize(vP))), 1.6); gl_FragColor = vec4(colour * on * (0.03 + 0.55 * f), 1.0); }" });
  if (drawn) { // somebody drew it: its long side lies along the lead
    const board = new THREE.Group(); const body = drawn.clone(); body.scale.multiplyScalar(15); board.add(body); board.userData = { on, half: new THREE.Box3().setFromObject(body).getSize(new THREE.Vector3()).x / 2 };
    body.traverse((o) => { if (!o.isMesh) return; o.raycast = () => {}; o.castShadow = there; o.material = there ? o.material : ghost(); o.renderOrder = there ? 0 : 8; o.userData.shared = true; }); return board;
  }
  const part = (w, h, d, x, y, z, colour, metalness = 0.1) => {
    const p = new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 3, Math.min(w, h, d) * 0.18), there ? new THREE.MeshStandardMaterial({ color: colour, roughness: 0.42, metalness }) : ghost());
    p.position.set(x, y, z); p.castShadow = there; p.raycast = () => {}; p.renderOrder = there ? 0 : 8; return p;
  };
  const board = part(0.4, 0.018, 0.28, 0, 0, 0, 0x16402c); board.userData = { on, half: 0.2 };
  board.add(part(0.06, 0.09, 0.16, -0.16, 0.054, 0, 0x2a5fa8), part(0.06, 0.09, 0.16, 0.16, 0.054, 0, 0x2a5fa8), part(0.1, 0.03, 0.1, 0.01, 0.024, 0.01, 0x111316), part(0.05, 0.06, 0.05, -0.07, 0.04, -0.09, 0x23262b, 0.5));
  for (const z of [-0.04, 0.04]) for (const x of [-0.16, 0.16]) board.add(part(0.03, 0.01, 0.03, x, 0.1, z, 0xb9c0c8, 0.9));
  return board;
}

/** A lead across: from what gives to what needs, hanging as a cable hangs. ``refused``: it turns red and stops before it touches. */
export function across(scene, dim, refused, flare, between = null) { // ``flare``: a light that is there from the start, for a new one would make the card learn everything again
  const m = new THREE.Mesh(new THREE.BufferGeometry(), lightOf(refused ? COLOUR.refused : COLOUR.supply, 8, dim, true)); m.castShadow = true; m.raycast = () => {}; scene.add(m); const u = m.material.uniforms; u.reach.value = 0;
  const stub = new THREE.Mesh(new THREE.CapsuleGeometry(0.03, 0.09, 6, 20), new THREE.MeshStandardMaterial({ color: 0x15171a, roughness: 0.5 })); stub.castShadow = true; stub.raycast = () => {}; scene.add(stub);
  flare.color.set(refused ? COLOUR.refused : COLOUR.supply);
  const piece = between && !refused ? pieceOf(between.there, between.drawn) : null; if (piece) scene.add(piece);
  // the way back: a second wire beside the first, for one wire carries nothing
  const back = refused ? null : new THREE.Mesh(new THREE.BufferGeometry(), lightOf(0x9aa7b4, 8, dim, true)); if (back) { back.castShadow = true; back.raycast = () => {}; scene.add(back); }
  const last = { a: new THREE.Vector3(1e9, 0, 0), b: new THREE.Vector3(1e9, 0, 0) }; let age = 0; const up = new THREE.Vector3(0, 1, 0);
  return {
    refused, get piece() { return piece && age > 0.9 ? piece.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(0, 0.1, 0)) : null; }, get there() { return !refused && age > 1.15; },
    /** ``a``, ``b``: {at, dir} in the room. ``amps``: the current HS gives for this moment; the light follows it. */
    step(dt, a, b, amps = null) {
      age += dt; const most = refused ? 0.9 : 1; const k = Math.min(1, age / 1.1); u.reach.value = most * (1 - (1 - k) ** 3);
      if (last.a.distanceTo(a.at) > 0.002 || last.b.distanceTo(b.at) > 0.002) {
        last.a.copy(a.at); last.b.copy(b.at); const far = a.at.distanceTo(b.at); const out = (e, n) => e.at.clone().addScaledVector(e.dir, Math.min(0.42, far * n));
        const [p, q] = [out(a, 0.16), out(b, 0.12)]; const mid = p.clone().lerp(q, 0.5); mid.y = Math.max(0.05, mid.y - far * 0.16);
        this.curve = new THREE.CatmullRomCurve3(new THREE.CatmullRomCurve3([a.at, p, mid, q, b.at], false, "centripetal").getPoints(28).map((v) => v.setY(Math.max(0.03, v.y))), false, "centripetal"); // what would hang below the floor lies on it
         m.geometry.dispose(); m.geometry = new THREE.TubeGeometry(this.curve, 160, 0.024, 16); u.len.value = Math.max(2, Math.round(far * 2.6));
        if (back) { const n = 40; const beside = this.curve.getPoints(n).map((v, i) => { const w = this.curve.getTangentAt(Math.min(1, i / n)); const side = new THREE.Vector3(-w.z, 0, w.x).normalize().multiplyScalar(0.062 * Math.min(1, i / 5, (n - i) / 5)); return v.add(side); }); back.geometry.dispose(); back.geometry = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(beside, false, "centripetal"), 160, 0.022, 14); back.material.uniforms.len.value = u.len.value; }
      }
      const tip = this.curve.getPointAt(Math.min(1, u.reach.value)); const way = this.curve.getTangentAt(Math.min(1, u.reach.value)); stub.position.copy(tip); stub.quaternion.setFromUnitVectors(up, way); flare.position.copy(tip);
      u.on.value += ((refused ? 0.9 + 0.5 * Math.sin(age * 9) * Math.exp(-Math.max(0, age - 1.1)) : this.there ? (amps == null ? 0.35 : 0.25 + Math.min(1.6, amps * 2.2)) : 0.35) - u.on.value) * Math.min(1, dt * 7); u.along.value += dt * (this.there ? Math.min(2.4, (amps ?? 0) * 4) : refused ? 0 : 0.6);
      if (piece) { const at = this.curve.getPointAt(0.52); piece.visible = age > 0.9; piece.position.copy(at); piece.rotation.y = Math.atan2(-this.curve.getTangentAt(0.52).z, this.curve.getTangentAt(0.52).x); if (!between.there) piece.userData.on.value = 0.7 + 0.3 * Math.sin(age * 4.2); }
      u.gap.value = piece?.visible && between.there ? (piece.userData.half * 0.86) / Math.max(1, last.a.distanceTo(last.b)) : 0; // the wires end in its terminals
      if (back) { const v = back.material.uniforms; v.gap.value = u.gap.value; v.reach.value = u.reach.value; v.on.value = u.on.value * 0.5; v.along.value = -u.along.value; }
      flare.intensity = refused ? 0.9 * u.on.value * (k === 1 ? 1 : 0.3) : 0.12 * u.on.value;
    },
    dispose() { for (const o of [m, stub, ...(back ? [back] : []), ...(piece ? [piece] : [])]) { o.traverse((x) => { if (x.userData.shared) return; x.geometry?.dispose(); x.material?.dispose(); }); o.removeFromParent(); } flare.intensity = 0; },
  };
}

/** The two probes of a meter: a metal tip, a grip and the beginning of its wire, a pale one and a dark one. They come up to where they are put, and stand there while the part moves. */
export function probes(scene) {
  const one = (colour, side) => {
    const g = new THREE.Group(); const add = (geometry, color, metalness, y) => { const m = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color, roughness: metalness ? 0.25 : 0.5, metalness })); m.position.y = y; m.castShadow = true; m.raycast = () => {}; g.add(m); };
    add(new THREE.CylinderGeometry(0.007, 0.0015, 0.1, 14), 0xd5dbe1, 0.95, 0.05); add(new THREE.CylinderGeometry(0.026, 0.012, 0.05, 20), colour, 0, 0.12); add(new THREE.CapsuleGeometry(0.022, 0.26, 6, 20), colour, 0, 0.28);
    add(new THREE.TubeGeometry(new THREE.CatmullRomCurve3([[0, 0, 0], [0, 0.14, 0], [side * 0.12, 0.34, -0.06], [side * 0.5, 0.42, -0.3], [side * 1.1, 0.1, -0.9]].map((p) => new THREE.Vector3(...p))), 60, 0.011, 10), colour, 0, 0.42);
    g.visible = false; scene.add(g); return g;
  };
  const both = [one(0xdfe5ea, 1), one(0x23272c, -1)]; const up = new THREE.Vector3(0, 1, 0); let near = 0;
  return {
    /** ``at``: the two places in the room, ``right``: across the window, ``to``: towards whoever looks. One comes from each side. null takes them away. */
    step(dt, at, right, to) {
      near = at ? Math.min(1, near + dt / 0.6) : 0; const k = 1 - (1 - near) ** 3;
      both.forEach((g, i) => { g.visible = Boolean(at); if (!at) return; const lean = to.clone().multiplyScalar(0.55).addScaledVector(up, 0.12).addScaledVector(right, i ? -0.8 : 0.8).normalize(); g.quaternion.setFromUnitVectors(up, lean); g.position.copy(at[i]).addScaledVector(lean, (1 - k) * 0.5); });
    },
    /** Where its name may stand: at the end of the grip. */
    names: () => both.map((g) => g.localToWorld(new THREE.Vector3(0, 0.46, 0))),
    dispose() { for (const g of both) { g.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); }); g.removeFromParent(); } },
  };
}
