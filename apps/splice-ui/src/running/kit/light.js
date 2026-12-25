/** Light that runs in a lead the way the current goes. It is always bound to the cable the model drew: moved with it, hidden with it. The same for every device. */
import * as THREE from "three";

/** Every way the model says it has (``runs``), as light bound to its cable: [{body, kind, says, on(want, speed, colour)...}]. It lies where the model drew the cable, and moves with the body it belongs to. */
export function ways(bodies, root, colours, soft = false) {
  const out = [];
  const vertex = "varying vec2 vAt; varying vec3 vN, vP; void main() { vAt = uv; vN = normalize(normalMatrix * normal); vec4 p = modelViewMatrix * vec4(position, 1.0); vP = -p.xyz; gl_Position = projectionMatrix * p; }";
  const fragment = "uniform vec3 colour; uniform float on, along, len, way; varying vec2 vAt; varying vec3 vN, vP; void main() { float f = pow(1.0 - abs(dot(normalize(vN), normalize(vP))), 1.4); float q = fract(vAt.x * len * way - along); float bead = smoothstep(0.80, 0.93, q) * (1.0 - smoothstep(0.985, 1.0, q)); float tail = pow(q, 5.0); gl_FragColor = vec4(colour * on * (0.30 + 0.55 * f + 0.65 * tail + 2.6 * bead), 1.0); }";
  bodies.forEach((b) => b.runs.forEach((r) => {
    if (!r.at?.length || !r.wire) return;
    const curve = new THREE.CatmullRomCurve3(r.at.map((p) => new THREE.Vector3(...p)), false, "centripetal"); const long = curve.getLength() * 1000;
    const u = { colour: { value: new THREE.Color(colours[r.wire] ?? 0xffffff) }, on: { value: 0 }, along: { value: 0 }, len: { value: Math.max(1, Math.round(long / 26)) }, way: { value: 1 } };
    const m = new THREE.Mesh(new THREE.TubeGeometry(curve, soft ? 24 : Math.min(420, Math.max(60, Math.round(long * 1.6))), (r.d / 2000) * (soft ? 1.22 : 1.05), soft ? 5 : 24), new THREE.ShaderMaterial({ uniforms: u, vertexShader: vertex, fragmentShader: fragment, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
    m.renderOrder = 6; root.add(m); out.push({ body: b.name, home: b.root, stood: b.root.position.clone(), kind: r.wire, says: r.is, u, mesh: m, curve, want: 0, speed: 0, base: new THREE.Color(colours[r.wire] ?? 0xffffff) });
  }));
  return out;
}
/** What the staging wants of some ways: how bright, how fast, in which colour. */
export const want = (list, on, speed, colour) => { for (const w of list) { w.want = on; w.speed = speed; w.u.colour.value.copy(colour ?? w.base); } };
/** One moment further: brightness follows what is wanted, the beads move, and the light stays in its cable. */
export function flow(list, dt, pace = 1) {
  for (const w of list) {
    const u = w.u; u.on.value += (w.want - u.on.value) * (1 - Math.exp(-dt * (w.want > u.on.value ? 16 : 7))); u.along.value += dt * w.speed * Math.min(1, pace * 2.2);
    w.mesh.position.subVectors(w.home.position, w.stood); w.mesh.visible = u.on.value > 0.012 && w.home.visible;
  }
}
