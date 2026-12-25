/** The shell of a device as clear glass: panes that mirror as one turns, and cut edges in which the light of the room gathers. The same for every device. */
import * as THREE from "three";

/** Which faces of a clear body are cut edges: small flat faces and roundings. Light that has run through the sheet comes out there. */
function cutFaces(geometry, most) {
  if (geometry.attributes.color) { const c = geometry.attributes.color; const cut = new Float32Array(c.count); for (let i = 0; i < c.count; i += 1) cut[i] = c.getX(i); geometry.setAttribute("cut", new THREE.BufferAttribute(cut, 1)); return geometry; } // the file says it itself
  const g = geometry.index ? geometry.toNonIndexed() : geometry; const p = g.attributes.position; const n = p.count / 3; const sum = new Map(); const keys = []; const [a, b, c, u, v] = [0, 0, 0, 0, 0].map(() => new THREE.Vector3());
  for (let i = 0; i < n; i += 1) { a.fromBufferAttribute(p, i * 3); b.fromBufferAttribute(p, i * 3 + 1); c.fromBufferAttribute(p, i * 3 + 2); u.subVectors(b, a).cross(v.subVectors(c, a)); const area = u.length() / 2; u.normalize(); const k = `${u.x.toFixed(2)},${u.y.toFixed(2)},${u.z.toFixed(2)},${u.dot(a).toFixed(3)}`; keys.push(k); sum.set(k, (sum.get(k) ?? 0) + area); }
  const cut = new Float32Array(p.count); for (let i = 0; i < n; i += 1) cut.fill(sum.get(keys[i]) < most ? 1 : 0, i * 3, i * 3 + 3);
  g.setAttribute("cut", new THREE.BufferAttribute(cut, 1)); return g;
}
/** The strips of light that glass mirrors, reckoned and not looked up: no lamp of the scene is asked, so that glass costs little however much of the picture it fills. */
export const STRIPS = `float strip(vec3 r, vec3 d, vec3 u, vec2 s){ float f=dot(r,d); if(f<=0.) return 0.; vec3 p=r/f-d; vec3 v=cross(d,u); vec2 q=abs(vec2(dot(p,v),dot(p,u))); vec2 e=smoothstep(s+.05,s-.05,q); return e.x*e.y; }
  vec3 strips(vec3 r){ return vec3(1.,.95,.88)*strip(r,normalize(vec3(-.64,.64,.42)),normalize(vec3(.3,.1,-.9)),vec2(.55,.12))*1.5 + vec3(.75,.86,1.)*strip(r,normalize(vec3(.2,.72,-.66)),vec3(1.,0.,0.),vec2(.05,.95))*1.2 + vec3(.62,.78,1.)*strip(r,normalize(vec3(.95,.24,-.2)),vec3(0.,1.,0.),vec2(.05,.6))*1.2 + vec3(1.,.86,.7)*strip(r,normalize(vec3(-.9,.24,-.35)),vec3(0.,1.,0.),vec2(.06,.55))*1.4; }`;
/** Wide soft panes of light, for walls one looks through: one for each way a wall can face, so that light lies across a whole face and wanders over it as one goes round. */
const PANES = `float pane(vec3 r, vec3 d, vec3 u, vec2 s, vec2 e){ float f=dot(r,d); if(f<=0.) return 0.; vec3 p=r/f-d; vec3 v=normalize(cross(d,u)); vec3 w=cross(v,d); vec2 q=abs(vec2(dot(p,v),dot(p,w))); vec2 g=smoothstep(s+e,s-e,q); float up=clamp(dot(p,w)/s.y*.5+.5,0.,1.); return g.x*g.y*(.22+.78*up*up); }
  vec3 panes(vec3 r){ return vec3(1.,.96,.91)*(pane(r,normalize(vec3(.42,-.28,.86)),vec3(.25,1.,0.),vec2(.09,1.1),vec2(.012,.6))*.3+pane(r,normalize(vec3(.58,-.26,.77)),vec3(.25,1.,0.),vec2(.022,1.1),vec2(.01,.6))*.6)
    + vec3(.80,.89,1.)*(pane(r,normalize(vec3(-.62,-.16,-.76)),vec3(.2,1.,0.),vec2(.20,1.1),vec2(.02,.6))*.7+pane(r,normalize(vec3(.34,.40,-.85)),vec3(1.,0.,.35),vec2(.13,1.3),vec2(.012,.6))*.5+pane(r,normalize(vec3(.30,.57,-.76)),vec3(1.,0.,.35),vec2(.03,1.3),vec2(.012,.5))*.9); }`;
/** The surface of a clear body. ``lamp``: what its cut edges glow with, ``dim``: how bright the room is. ``tint``: another clear thing, thinner, with no cut edges. */
export function clear({ lamp, dim }, tint = null) {
  return new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, forceSinglePass: true, uniforms: { lamp, dim, tint: { value: new THREE.Color(tint ?? 0) } },
    vertexShader: `#include <common>
      #include <morphtarget_pars_vertex>
      ${tint == null ? "attribute float cut;" : ""} varying float vCut; varying vec3 vN, vW; void main() { vCut = ${tint == null ? "cut" : "0.0"};
      #include <beginnormal_vertex>
      #include <morphinstance_vertex>
      #include <morphnormal_vertex>
      #include <begin_vertex>
      #include <morphtarget_vertex>
      vec4 w = modelMatrix * vec4(transformed, 1.0); vW = w.xyz; vN = mat3(modelMatrix) * objectNormal; gl_Position = projectionMatrix * viewMatrix * w; }`,
    fragmentShader: `uniform vec3 lamp, tint; uniform float dim; varying float vCut; varying vec3 vN, vW; ${STRIPS} ${tint == null ? "" : PANES}
      void main() { vec3 V = normalize(vW - cameraPosition); vec3 n = normalize(vN); if (dot(n, V) > 0.0) n = -n; float c = clamp(1.0 + dot(n, V), 0.0, 1.0); float f = pow(c, 3.0); vec3 L = strips(reflect(V, n)) * dim; float s = max(L.r, L.b); float much = 0.05 + 0.95 * pow(c, 4.0);
        ${tint == null ? `vec3 pane = (vec3(0.012, 0.016, 0.021) + vec3(0.26, 0.33, 0.41) * f) * dim + L * (0.34 + much); vec3 edge = lamp * dim * (0.26 + 0.5 * f) + L * (0.5 + much);
        gl_FragColor = vec4(mix(pane, edge, vCut), clamp(mix(0.02 + 0.26 * f + s * (0.09 + 0.7 * much), 0.20 + 0.42 * f + 0.4 * s, vCut), 0.0, 0.95)); }`
    : "vec3 P = panes(reflect(V, n)) * dim * 0.20 * smoothstep(0.6, 0.95, abs(n.y)); float a = clamp(0.045 + 0.34 * f + s * (0.08 + 0.6 * much), 0.0, 0.9); float all = clamp(a + P.r, 0.0, 0.95); gl_FragColor = vec4(((tint * (0.5 + 0.8 * f) * dim + L * (0.3 + much)) * a + P) / all, all); }"}` });
}
/** The near wall of the shell: what lies behind it is looked up a little to the side, blue further than red, and soft panes of light lie on it. The picture behind is taken once (``picture.js``, layer 1); of two walls the nearer one is seen. */
function thick({ lamp, dim, behind }) {
  return new THREE.ShaderMaterial({ side: THREE.FrontSide, uniforms: { lamp, dim, ...behind },
    vertexShader: `#include <common>
      #include <morphtarget_pars_vertex>
      attribute float cut; varying float vCut, vZ; varying vec3 vN, vW, vE; void main() { vCut = cut;
      #include <beginnormal_vertex>
      #include <morphinstance_vertex>
      #include <morphnormal_vertex>
      #include <begin_vertex>
      #include <morphtarget_vertex>
      vec4 w = modelMatrix * vec4(transformed, 1.0); vW = w.xyz; vN = mat3(modelMatrix) * objectNormal; vE = mat3(viewMatrix) * vN; vec4 e = viewMatrix * w; vZ = -e.z; gl_Position = projectionMatrix * e; }`,
    fragmentShader: `uniform sampler2D uBack; uniform vec2 uPx; uniform vec3 lamp; uniform float dim; varying float vCut, vZ; varying vec3 vN, vW, vE; ${STRIPS} ${PANES}
      void main() { vec3 V = normalize(vW - cameraPosition); vec3 n = normalize(vN); float c = clamp(1.0 + dot(n, V), 0.0, 1.0); vec3 r = reflect(V, n); float f = 0.045 + 0.955 * pow(c, 4.5);
        vec2 at = gl_FragCoord.xy * uPx; vec2 o = normalize(vE).xy * vec2(uPx.x / uPx.y, 1.0) * -(0.07 + 0.45 * c + 1.4 * vCut) * 0.105 / vZ; // a thin wall hardly shifts what is behind it, its rounded edge does
        vec3 b = vec3(texture2D(uBack, at + o * 0.9).r, texture2D(uBack, at + o).g, texture2D(uBack, at + o * 1.12).b); b = mix(b, texture2D(uBack, at - o * 2.4).rgb, pow(c, 3.0) * 0.55 * vCut);
        float sky = smoothstep(-0.1, 0.9, r.y); vec3 L = strips(r) + vec3(0.42, 0.50, 0.58) * sky * sky * 0.35; float side = 0.35 + 0.65 * max(0.0, dot(n, normalize(vec3(-0.55, 0.7, 0.45))));
        vec3 body = b * mix(vec3(0.90, 0.935, 0.965), vec3(0.62, 0.74, 0.83), min(1.0, 0.35 * vCut + c * c)) * (1.0 - 0.45 * pow(c, 3.0));
        vec3 edge = lamp * dim * vCut * side * (0.05 + 0.30 * pow(c, 1.5));
        gl_FragColor = vec4(body + edge + (L * (0.10 + f + 0.25 * vCut * side) + panes(r) * (0.16 + f)) * dim, 1.0); }` });
}
/** Coloured liquid behind clear walls: lit through, darker where one looks along it, a bright line at its surface. */
export function liquid({ dim, works = { value: new THREE.Vector3(0, -99, 0) } }, colour) { // ``works``: where the travelling lamp is; near it the colour is lit through
  return new THREE.ShaderMaterial({ transparent: true, depthWrite: true, side: THREE.FrontSide, uniforms: { dim, works, ink: { value: new THREE.Color(colour) } },
    vertexShader: "#include <common>\n#include <morphtarget_pars_vertex>\nvarying vec3 vN, vW; void main() {\n#include <beginnormal_vertex>\n#include <morphinstance_vertex>\n#include <morphnormal_vertex>\n#include <begin_vertex>\n#include <morphtarget_vertex>\nvec4 w = modelMatrix * vec4(transformed, 1.0); vW = w.xyz; vN = mat3(modelMatrix) * objectNormal; gl_Position = projectionMatrix * viewMatrix * w; }",
    fragmentShader: `uniform vec3 ink, works; uniform float dim; varying vec3 vN, vW; ${STRIPS}
      void main() { vec3 V = normalize(vW - cameraPosition); vec3 n = normalize(vN); float c = clamp(1.0 + dot(n, V), 0.0, 1.0); vec3 deep = pow(ink, vec3(1.35 + 1.6 * c)); float top = smoothstep(0.75, 0.95, n.y); float lit = 0.55 + 0.45 * max(0.0, dot(-n, normalize(vec3(0.5, -0.3, -0.8)))); vec3 L = strips(reflect(V, n));
        float near = 1.0 / (1.0 + 1.1 * dot(vW - works, vW - works)); gl_FragColor = vec4((deep * lit * (0.40 + 1.5 * near) + ink * top * 0.34 + L * (0.02 + 0.3 * pow(c, 4.0))) * dim, 0.97); }` });
}
/** Turns a body of the shell to glass: a near wall that bends what is behind it, and a far wall seen through it. ``behind`` is missing without a graphics card: then it is a thin pane with its edges drawn. */
export function glass(m, room) {
  const box = (m.geometry.computeBoundingBox(), m.geometry.boundingBox).getSize(new THREE.Vector3()); const wide = Math.max(box.x, box.y, box.z); m.geometry = cutFaces(m.geometry, wide * wide * 0.012);
  m.castShadow = m.receiveShadow = false; m.raycast = () => {};
  if (!room.behind) { m.material = clear(room); m.renderOrder = 20; const l = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 38), new THREE.LineBasicMaterial({ color: new THREE.Color(0.6, 0.85, 1.2), transparent: true, opacity: 0.1, blending: THREE.AdditiveBlending, depthWrite: false })); l.renderOrder = 21; l.raycast = () => {}; m.add(l); return m; }
  const far = new THREE.Mesh(m.geometry, clear(room)); far.material.side = THREE.BackSide; far.renderOrder = 20; far.raycast = () => {}; if (m.morphTargetInfluences) { far.morphTargetInfluences = m.morphTargetInfluences; far.morphTargetDictionary = m.morphTargetDictionary; }
  m.material = thick(room); m.layers.set(1); m.add(far); return m;
}
