/** A casing of thick clear acrylic: tinted panes that mirror as one turns, and cut edges in which the light of the stage gathers. The same for every device. */
import * as THREE from "three";

/** Which faces of a clear body are cut edges: small flat faces and roundings. Light that has run through the sheet comes out there. */
function cutFaces(geometry, most) {
  const g = geometry.index ? geometry.toNonIndexed() : geometry; const p = g.attributes.position; const n = p.count / 3; const sum = new Map(); const keys = []; const [a, b, c, u, v] = [0, 0, 0, 0, 0].map(() => new THREE.Vector3());
  for (let i = 0; i < n; i += 1) { a.fromBufferAttribute(p, i * 3); b.fromBufferAttribute(p, i * 3 + 1); c.fromBufferAttribute(p, i * 3 + 2); u.subVectors(b, a).cross(v.subVectors(c, a)); const area = u.length() / 2; u.normalize(); const k = `${u.x.toFixed(2)},${u.y.toFixed(2)},${u.z.toFixed(2)},${u.dot(a).toFixed(3)}`; keys.push(k); sum.set(k, (sum.get(k) ?? 0) + area); }
  const cut = new Float32Array(p.count); for (let i = 0; i < n; i += 1) cut.fill(sum.get(keys[i]) < most ? 1 : 0, i * 3, i * 3 + 3);
  g.setAttribute("cut", new THREE.BufferAttribute(cut, 1)); return g;
}
/** Makes a body clear. ``lamp``: the light its edges glow with, shared by the whole stage. */
export function acrylic(m, lamp, soft = false) {
  if (soft) { m.material = new THREE.MeshBasicMaterial({ color: 0x5f8fb5, transparent: true, opacity: 0.07, depthWrite: false }); m.castShadow = m.receiveShadow = false; m.renderOrder = 20; m.add(new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 40), new THREE.LineBasicMaterial({ color: 0x8fb4d6, transparent: true, opacity: 0.4 }))); return m; }
  const size = m.geometry.boundingBox ?? (m.geometry.computeBoundingBox(), m.geometry.boundingBox); const whole = size.getSize(new THREE.Vector3()); m.geometry = cutFaces(m.geometry, whole.x * whole.x * 0.022);
  m.material = new THREE.MeshPhysicalMaterial({ color: 0x0d2233, roughness: 0.05, metalness: 0, transparent: true, opacity: 1, depthWrite: false, side: THREE.DoubleSide, envMapIntensity: 1.8 });
  m.material.onBeforeCompile = (s) => { s.uniforms.lamp = lamp;
    s.vertexShader = s.vertexShader.replace("#include <common>", "#include <common>\nattribute float cut; varying float vCut; varying vec3 vPlace;").replace("#include <begin_vertex>", "#include <begin_vertex>\nvCut = cut; vPlace = (modelMatrix * vec4(position, 1.0)).xyz;");
    s.fragmentShader = "uniform vec3 lamp; varying float vCut; varying vec3 vPlace;\n" + s.fragmentShader.replace("#include <opaque_fragment>", `
      vec3 vw = normalize(vViewPosition); float facing = abs(dot(vw, normal)); float f = pow(1.0 - facing, 3.0);
      float slide = dot(vPlace, vec3(0.62, 0.9, -0.5)) + vw.x * 1.1 + vw.y * 0.6; float w = fract(slide * 0.8);
      float streak = smoothstep(0.30, 0.36, w) * (1.0 - smoothstep(0.50, 0.53, w)) + 0.45 * smoothstep(0.57, 0.585, w) * (1.0 - smoothstep(0.61, 0.62, w));
      vec3 pane = min(outgoingLight, vec3(0.5, 0.6, 0.75)) + vec3(0.10, 0.22, 0.34) * (0.35 + 0.8 * streak) + vec3(0.25, 0.4, 0.55) * f;
      vec3 edge = lamp * (0.34 + 0.30 * f + 0.26 * streak) + min(outgoingLight, vec3(0.9));
      outgoingLight = mix(pane, edge, vCut); diffuseColor.a = mix(0.055 + 0.07 * streak + 0.30 * f, 0.42 + 0.3 * f, vCut);
      #include <opaque_fragment>`); };
  m.castShadow = false; m.receiveShadow = false; m.renderOrder = 20;
  const l = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 40), new THREE.LineBasicMaterial({ color: new THREE.Color(0.6, 0.85, 1.2), transparent: true, opacity: 0.26, blending: THREE.AdditiveBlending, depthWrite: false })); l.renderOrder = 21; m.add(l);
  return m;
}
