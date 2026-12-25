// Where the light goes. Metres and degrees; the light's column stands at 0,0 and z is height above the floor.
// The projector looks straight up, one mirror 0.2 m above its lens turns the light level. "turn" is left-plus, "rise" is above level.
export const LENS = 0.2, RAD = Math.PI / 180;
const dot = (a, b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
const mul = (m, v) => [0, 1, 2].map(r => m[r]*v[0] + m[r+3]*v[1] + m[r+6]*v[2]);          // column-major, as WebGL wants it
const mulT = (m, v) => [0, 1, 2].map(c => m[3*c]*v[0] + m[3*c+1]*v[1] + m[3*c+2]*v[2]);

// A column never stands quite plumb. lean = {x, y, up}: degrees it tips about two level axes, and how far the zero of "rise" is out.
export const PLUMB = {x: 0, y: 0, up: 0};
const tip = (L, v) => { const a = L.x*RAD, b = L.y*RAD, y = v[1]-a*v[2], z = v[2]+a*v[1]; return [v[0]+b*z, y, z-b*v[0]]; };                      // light's axes to room's; the angles are small
const untip = (L, v) => { const a = L.x*RAD, b = L.y*RAD, k = 1+b*b, x = (v[0]-b*v[2])/k, z = (v[2]+b*v[0])/k, j = 1+a*a; return [x, (v[1]+a*z)/j, (z-a*v[1])/j]; };

// The lens as seen in the mirror (origin) and the turn from picture direction to room direction (m).
export function pose(turn, rise, hm, throwRatio, L = PLUMB) {
  const a = turn*RAD, e = (rise+L.up)*RAD, lean = Math.atan(.375/throwRatio), c = Math.cos(lean), s = Math.sin(lean);
  const o = [Math.cos(e)*Math.cos(a), Math.cos(e)*Math.sin(a), Math.sin(e)], l = Math.hypot(o[0], o[1], o[2]-1), n = [o[0]/l, o[1]/l, (o[2]-1)/l];
  const flip = v => { const k = 2*dot(v, n); return [v[0]-k*n[0], v[1]-k*n[1], v[2]-k*n[2]]; };
  const o2 = tip(L, flip([0, 0, -LENS]));
  return {origin: [o2[0], o2[1], o2[2]+hm], m: [[1, 0, 0], [0, c, s], [0, -s, c]].flatMap(v => tip(L, flip(v))), tr: throwRatio};
}
// picture point (u right, v up, both -0.5 to 0.5) to a direction in the room, and back
export const outOf = (p, u, v) => mul(p.m, [u/p.tr, (v+.5)*.75/p.tr, 1]);
export function into(p, P) {
  const d = mulT(p.m, [P[0]-p.origin[0], P[1]-p.origin[1], P[2]-p.origin[2]]);
  return d[2] > 0 ? [d[0]/d[2]*p.tr, d[1]/d[2]*p.tr/.75 - .5] : null;
}
export const aimAt = (P, hm, L = PLUMB) => { const v = untip(L, [P[0], P[1], P[2]-hm]); return {turn: Math.atan2(v[1], v[0])/RAD, rise: Math.atan2(v[2], Math.hypot(v[0], v[1]))/RAD - L.up}; };

// How much of the round picture the 240 mm glass catches (spec/glass.py), widest zoom and longest zoom.
const CATCH = [[20, 1, 1], [25, .92, 1], [30, .84, 1], [35, .76, 1], [40, .67, .97], [45, .57, .82], [50, .45, .65], [55, .33, .48], [60, .22, .32]];
export function caught(rise, tr) {
  if (rise <= 20) return 1;
  const i = Math.min(CATCH.length-2, Math.floor((rise-20)/5)), f = (rise-CATCH[i][0])/5, k = (tr-1.66)/.76, g = r => r[1] + (r[2]-r[1])*k;
  return g(CATCH[i])*(1-f) + g(CATCH[i+1])*f;
}

// ---- the room: its top corners, pointed at with the light from left to right, give every wall in metres
export function makeRoom(r) {
  const box = r.corners.length === 4 && r.square !== false ? rectangle(r) : null, lean = box?.lean || PLUMB;
  const up = r.hc - r.hm, pts = box?.pts || r.corners.map(([t, e]) => { const d = up/Math.tan(e*RAD); return [d*Math.cos(t*RAD), d*Math.sin(t*RAD)]; });
  const walls = []; let S = 0;
  for (let i = 0; i < (pts.length > 2 ? pts.length : pts.length-1); i++) {
    const a = pts[i], b = pts[(i+1) % pts.length], len = Math.hypot(b[0]-a[0], b[1]-a[1]); walls.push({a, b, len, s: S, d: [(b[0]-a[0])/len, (b[1]-a[1])/len]}); S += len;
  }
  return {...r, lean, off: box?.off ?? 0, pts, walls, round: pts.length > 2, length: S};
}
// Four corners give eight angles. A plain rectangle needs five numbers, so the other three tell how the column leans. Least squares;
// if no rectangle fits within half a degree the corners are taken as they are (off > 0.5) and the column has to be levelled by hand.
function rectangle(r) {
  const up = r.hc-r.hm, at = q => [[-1, 1], [1, 1], [1, -1], [-1, -1]].map(([i, j]) => { const c = Math.cos(q[2]), s = Math.sin(q[2]), x = i*q[3]/2, y = j*q[4]/2; return [q[0]+x*c-y*s, q[1]+x*s+y*c]; });
  const raw = r.corners.map(([t, e]) => { const d = up/Math.tan(e*RAD); return [d*Math.cos(t*RAD), d*Math.sin(t*RAD)]; }), mid = k => raw.reduce((a, p) => a+p[k], 0)/4, far = (a, b) => Math.hypot(raw[a][0]-raw[b][0], raw[a][1]-raw[b][1]);
  let q = [mid(0), mid(1), Math.atan2(raw[1][1]-raw[0][1], raw[1][0]-raw[0][0]), (far(0, 1)+far(2, 3))/2, (far(1, 2)+far(3, 0))/2, 0, 0, 0];
  const miss = q => { const L = {x: q[5], y: q[6], up: q[7]}; return [...at(q).flatMap((p, i) => { const a = aimAt([p[0], p[1], r.hc], r.hm, L), d = a.turn-r.corners[i][0]; return [(((d+180) % 360 + 360) % 360 - 180)*Math.cos(a.rise*RAD)/.08, (a.rise-r.corners[i][1])/.08]; }), q[5]/1.2, q[6]/1.2, q[7]/.4]; };
  const cost = f => f.reduce((a, v) => a+v*v, 0); let f = miss(q), damp = .01;
  for (let n = 0; n < 60; n++) {
    const J = q.map((v, k) => { const h = 1e-5, p = [...q]; p[k] += h; return miss(p).map((x, i) => (x-f[i])/h); }), A = J.map((a, i) => [...J.map((b, j) => a.reduce((s, x, k) => s+x*b[k], 0)*(i === j ? 1+damp : 1)), -a.reduce((s, x, k) => s+x*f[k], 0)]);
    for (let i = 0; i < 8; i++) { const m = A.slice(i).reduce((b, row, k) => Math.abs(row[i]) > Math.abs(A[b][i]) ? k+i : b, i); [A[i], A[m]] = [A[m], A[i]]; for (let j = 0; j < 8; j++) if (j !== i) { const k = A[j][i]/A[i][i]; for (let c = i; c < 9; c++) A[j][c] -= k*A[i][c]; } }
    const p = q.map((v, i) => v+A[i][8]/A[i][i]), g = miss(p); if (cost(g) < cost(f)) { const small = cost(f)-cost(g) < 1e-9; q = p; f = g; damp /= 5; if (small) break; } else damp *= 8;
  }
  const off = Math.max(...f.slice(0, 8).map(Math.abs))*.08; return off < .5 ? {pts: at(q), lean: {x: q[5], y: q[6], up: q[7]}, off} : {off};
}
export function wallPoint(room, s, z) {
  if (room.round) s = (s % room.length + room.length) % room.length;
  const w = room.walls.findLast(w => w.s <= s) || room.walls[0], k = s - w.s; return [w.a[0]+w.d[0]*k, w.a[1]+w.d[1]*k, z];
}
// What a ray meets: {on: "wall" | "ceiling", s, z, x, y}
export function meets(room, o, r) {
  let best = Infinity, hit = null;
  for (const w of room.walls) {
    const D = r[0]*w.d[1] - r[1]*w.d[0]; if (Math.abs(D) < 1e-9) continue;
    const dx = w.a[0]-o[0], dy = w.a[1]-o[1], t = (dx*w.d[1]-dy*w.d[0])/D, k = (dx*r[1]-dy*r[0])/D;
    if (t > 0 && t < best && k >= -1e-6 && k <= w.len+1e-6) { best = t; hit = {on: "wall", s: w.s+k, z: o[2]+r[2]*t}; }
  }
  if (r[2] > 0) { const t = (room.hc-o[2])/r[2]; if (t < best) hit = {on: "ceiling", x: o[0]+r[0]*t, y: o[1]+r[1]*t, z: room.hc}; }
  return hit;
}
export const dirOf = (turn, rise, L = PLUMB) => { const e = (rise+L.up)*RAD; return tip(L, [Math.cos(e)*Math.cos(turn*RAD), Math.cos(e)*Math.sin(turn*RAD), Math.sin(e)]); };

// A place's middle, and any point of the picture on it (x right, y up, in metres on the surface), as a point in the room.
export function placePoint(room, p, x = 0, y = 0) {
  const c = Math.cos(p.rot*RAD), s = Math.sin(p.rot*RAD), X = x*c - y*s, Y = x*s + y*c;
  if (p.on === "wall") return wallPoint(room, p.s+X, p.z+Y);
  if (p.on === "ceiling") { const l = Math.hypot(p.x, p.y) || 1, ux = -p.x/l, uy = -p.y/l; return [p.x - X*uy + Y*ux, p.y + X*ux + Y*uy, room.hc]; }     // its top is towards the light
  const t = p.turn*RAD; return [p.far*Math.cos(t) + X*Math.sin(t), p.far*Math.sin(t) - X*Math.cos(t), p.z+Y];                                        // a low thing, facing the light
}
// The widest a picture of this shape (height / width) can be there: inside the round picture, between face line and ceiling.
export function widest(room, p, shape, tr, tall = 1) {
  const at = aimAt(placePoint(room, p), room.hm, room.lean), q = pose(at.turn, at.rise, room.hm, tr, room.lean), R = .5*Math.min(tall, caught(at.rise, tr))*.97; let lo = .05, hi = 6;
  const fits = w => [[-1, -1], [1, -1], [-1, 1], [1, 1]].every(([i, j]) => {
    const P = placePoint(room, p, i*w/2, j*w/2*shape), g = into(q, P); if (!g || Math.hypot(g[0]*4/3, g[1]) > R) return false;
    return p.on !== "wall" || (P[2] >= room.line+.03 && P[2] <= room.hc-.02);
  });
  for (let i = 0; i < 24; i++) { const m = (lo+hi)/2; if (fits(m)) lo = m; else hi = m; }
  return lo;
}
// Light on the wall, lux: 2700 lm measured on a sister model, 10 % lost at the mirror (DESIGN.md)
export function lux(room, p, tr) {
  const at = aimAt(placePoint(room, p), room.hm), P = placePoint(room, p), r = Math.hypot(P[0], P[1], P[2]-room.hm)+LENS, a = (r/tr)**2*.75;
  const n = p.on === "ceiling" ? Math.sin(at.rise*RAD) : p.on === "wall" ? wallFacing(room, p.s, at) : Math.cos(at.rise*RAD);
  return 2700*.9/a*n;
}
function wallFacing(room, s, at) { if (room.round) s = (s % room.length + room.length) % room.length; const w = room.walls.findLast(w => w.s <= s) || room.walls[0], d = dirOf(at.turn, at.rise); return Math.abs(d[0]*w.d[1] - d[1]*w.d[0]); }
