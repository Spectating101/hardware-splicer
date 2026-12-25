// Smooth outer forms: a rounded section carried round a rounded outline, with true normals, so that light runs along it without steps.
import * as T from 'three';

/** Section w wide and h high with corners of r, its outer face at u = 0: [[u, v, nu, nv], ...]. */
export function section(w, h, r, n = 7) {
  const p = []; for (const [cu, cv, a0] of [[-r, h / 2 - r, 0], [-w + r, h / 2 - r, 1], [-w + r, -h / 2 + r, 2], [-r, -h / 2 + r, 3]]) for (let k = 0; k <= n; k++) { const a = (a0 + k / n) * Math.PI / 2, c = Math.cos(a), s = Math.sin(a); p.push([cu + c * r, cv + s * r, c, s]); }
  return p;
}
/** Carries a section round the outline |x| <= x, z0 <= z <= z1 with corners of R. */
export function around(x, z0, z1, R, y, sec, n = 40) {
  const path = []; for (const [cx, cz, a0] of [[x - R, z1 - R, 0], [-x + R, z1 - R, 1], [-x + R, z0 + R, 2], [x - R, z0 + R, 3]]) for (let k = 0; k <= n; k++) { const a = (a0 + k / n) * Math.PI / 2; path.push([cx, cz, Math.cos(a), Math.sin(a)]); }
  const N = path.length, M = sec.length, pos = [], nor = [], idx = [];
  for (const [cx, cz, c, s] of path) for (const [u, v, nu, nv] of sec) { pos.push(cx + c * (R + u), y + v, cz + s * (R + u)); nor.push(c * nu, nv, s * nu); }
  for (let i = 0; i < N; i++) for (let j = 0; j < M; j++) { const a = i * M + j, b = i * M + (j + 1) % M, c = ((i + 1) % N) * M + j, d = ((i + 1) % N) * M + (j + 1) % M; idx.push(a, b, c, b, d, c); }
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); g.setAttribute('normal', new T.Float32BufferAttribute(nor, 3)); g.setIndex(idx); return g;
}
/** A flat pane with the same rounded outline, lying at height y. */
export function pane(x, z0, z1, R, y, n = 40) {
  const s = new T.Shape(); s.moveTo(-x + R, z0); s.lineTo(x - R, z0); s.absarc(x - R, z0 + R, R, -Math.PI / 2, 0); s.lineTo(x, z1 - R); s.absarc(x - R, z1 - R, R, 0, Math.PI / 2); s.lineTo(-x + R, z1); s.absarc(-x + R, z1 - R, R, Math.PI / 2, Math.PI); s.lineTo(-x, z0 + R); s.absarc(-x + R, z0 + R, R, Math.PI, Math.PI * 1.5);
  const g = new T.ShapeGeometry(s, n); g.rotateX(Math.PI / 2); g.translate(0, y, 0); return g;
}
/** A round bar along x with rounded ends. */
export function bar(x0, x1, r, e = .05, n = 72) {
  const p = [new T.Vector2(0, x0)]; for (let k = 0; k <= 8; k++) { const a = k / 8 * Math.PI / 2; p.push(new T.Vector2(r - e + Math.sin(a) * e, x0 + e - Math.cos(a) * e)); } for (let k = 0; k <= 8; k++) { const a = k / 8 * Math.PI / 2; p.push(new T.Vector2(r - e + Math.cos(a) * e, x1 - e + Math.sin(a) * e)); } p.push(new T.Vector2(0, x1));
  const g = new T.LatheGeometry(p, n); g.rotateZ(-Math.PI / 2); return g;
}
