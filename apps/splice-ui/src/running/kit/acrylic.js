/** A casing of thick clear acrylic: tinted panes that mirror as one turns, and cut edges in which the light of the stage gathers. The same for every device. */
import * as THREE from "three";

/** Which faces of a clear body are cut edges: small flat faces and roundings. Light that has run through the sheet comes out there. */
function cutFaces(geometry, most) {
  const g = geometry.index ? geometry.toNonIndexed() : geometry; const p = g.attributes.position; const n = p.count / 3; const sum = new Map(); const keys = []; const [a, b, c, u, v] = [0, 0, 0, 0, 0].map(() => new THREE.Vector3());
  for (let i = 0; i < n; i += 1) { a.fromBufferAttribute(p, i * 3); b.fromBufferAttribute(p, i * 3 + 1); c.fromBufferAttribute(p, i * 3 + 2); u.subVectors(b, a).cross(v.subVectors(c, a)); const area = u.length() / 2; u.normalize(); const k = `${u.x.toFixed(2)},${u.y.toFixed(2)},${u.z.toFixed(2)},${u.dot(a).toFixed(3)}`; keys.push(k); sum.set(k, (sum.get(k) ?? 0) + area); }
  const cut = new Float32Array(p.count); for (let i = 0; i < n; i += 1) cut.fill(sum.get(keys[i]) < most ? 1 : 0, i * 3, i * 3 + 3);
  g.setAttribute("cut", new THREE.BufferAttribute(cut, 1)); return g;
}
/** The strips of light that glass mirrors, reckoned and not looked up: no lamp of the scene is asked, so that glass costs little however much of the picture it fills. */
export const STRIPS = `float strip(vec3 r, vec3 d, vec3 u, vec2 s){ float f=dot(r,d); if(f<=0.) return 0.; vec3 p=r/f-d; vec3 v=cross(d,u); vec2 q=abs(vec2(dot(p,v),dot(p,u))); vec2 e=smoothstep(s+.05,s-.05,q); return e.x*e.y; }
  vec3 strips(vec3 r){ return vec3(1.,.95,.88)*strip(r,normalize(vec3(-.64,.64,.42)),normalize(vec3(.3,.1,-.9)),vec2(.55,.12))*1.5 + vec3(.75,.86,1.)*strip(r,normalize(vec3(.2,.72,-.66)),vec3(1.,0.,0.),vec2(.05,.95))*1.2 + vec3(.62,.78,1.)*strip(r,normalize(vec3(.95,.24,-.2)),vec3(0.,1.,0.),vec2(.05,.6))*1.2 + vec3(1.,.86,.7)*strip(r,normalize(vec3(-.9,.24,-.35)),vec3(0.,1.,0.),vec2(.06,.55))*1.4; }`;
/** The surface of a clear body. ``lamp``: what its cut edges glow with. ``tint``: a coloured case instead, thinner, with no cut edges. */
export function clear(lamp, tint = null) {
  return new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, forceSinglePass: true, uniforms: { lamp, tint: { value: new THREE.Color(tint ?? 0) } },
    vertexShader: `${tint == null ? "attribute float cut;" : ""} varying float vCut; varying vec3 vN, vW; void main() { vCut = ${tint == null ? "cut" : "0.0"}; vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; vN = mat3(modelMatrix) * normal; gl_Position = projectionMatrix * viewMatrix * w; }`,
    fragmentShader: `uniform vec3 lamp, tint; varying float vCut; varying vec3 vN, vW; ${STRIPS}
      void main() { vec3 V = normalize(vW - cameraPosition); vec3 n = normalize(vN); if (dot(n, V) > 0.0) n = -n; float c = clamp(1.0 + dot(n, V), 0.0, 1.0); float f = pow(c, 3.0); vec3 L = strips(reflect(V, n)); float s = max(L.r, L.b); float much = 0.05 + 0.95 * pow(c, 4.0);
        ${tint == null ? `vec3 pane = vec3(0.10, 0.22, 0.34) * 0.35 + vec3(0.25, 0.4, 0.55) * f + L * (0.32 + much); vec3 edge = lamp * (0.34 + 0.30 * f) + L * (0.5 + much);
        gl_FragColor = vec4(mix(pane, edge, vCut), clamp(mix(0.055 + 0.30 * f + s * (0.10 + 0.7 * much), 0.42 + 0.3 * f + 0.3 * s, vCut), 0.0, 0.95)); }`
    : "gl_FragColor = vec4(tint * (0.5 + 0.8 * f) + L * (0.3 + much), clamp(0.08 + 0.34 * f + s * (0.08 + 0.6 * much), 0.0, 0.9)); }"}` });
}
/** Makes a body clear. ``lamp``: the light its edges glow with, shared by the whole stage. */
export function acrylic(m, lamp, soft = false) {
  if (soft) { m.material = new THREE.MeshBasicMaterial({ color: 0x5f8fb5, transparent: true, opacity: 0.07, depthWrite: false }); m.castShadow = m.receiveShadow = false; m.renderOrder = 20; m.add(new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 40), new THREE.LineBasicMaterial({ color: 0x8fb4d6, transparent: true, opacity: 0.4 }))); return m; }
  const size = m.geometry.boundingBox ?? (m.geometry.computeBoundingBox(), m.geometry.boundingBox); const whole = size.getSize(new THREE.Vector3()); m.geometry = cutFaces(m.geometry, whole.x * whole.x * 0.022);
  m.material = clear(lamp);
  m.castShadow = false; m.receiveShadow = false; m.renderOrder = 20;
  const l = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 40), new THREE.LineBasicMaterial({ color: new THREE.Color(0.6, 0.85, 1.2), transparent: true, opacity: 0.26, blending: THREE.AdditiveBlending, depthWrite: false })); l.renderOrder = 21; m.add(l);
  return m;
}
