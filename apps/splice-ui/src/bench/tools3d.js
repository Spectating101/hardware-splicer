/** What the tools over a 3D model reckon with. People are told millimetres. */
import * as THREE from "three";

/** Where one stands to see a side of it square on. The model stands upright: x across, y high, z towards the person. */
export const VIEWS = { front: [0, 0, 1], side: [1, 0, 0], top: [0, 1, 0.0005] };
/** The three ways through a thing, by the letters of the axes. */
export const AXES = [["x", "Across"], ["z", "Deep"], ["y", "High"]];

/** A length in metres as a person reads it: 14.3 mm, 3.05 mm, 1,240 mm. */
export function said(metres) {
  const mm = Math.abs(metres) * 1000; if (mm < 0.005) return "0 mm";
  return `${mm.toLocaleString("en-US", { minimumFractionDigits: mm < 10 ? 2 : mm < 1000 ? 1 : 0, maximumFractionDigits: mm < 10 ? 2 : mm < 1000 ? 1 : 0 })} mm`;
}

/** How many metres one step of a file is. The format says metres; some programs write their millimetres straight into it. Nothing on a bench is 6 m long, and no design is as small as 6 mm. */
export const stepOf = (span) => (span > 6 ? 0.001 : 1);

/** The plane that leaves what is behind it: ``k`` of the box is taken away along ``axis``, from its far end or, turned round, from its near one. */
export function planeOf(box, { axis, k, flip = false }) {
  const normal = new THREE.Vector3(); normal[axis] = flip ? 1 : -1;
  const at = flip ? box.min[axis] + k * (box.max[axis] - box.min[axis]) : box.max[axis] - k * (box.max[axis] - box.min[axis]);
  return new THREE.Plane(normal, k > 0 ? (flip ? -at : at) : 1e6);
}

/** The corner of the touched triangle that lies nearest to the finger, or null where none is near. ``corners`` and ``finger``: places on the screen. */
export function cornerNear(corners, finger, near = 11) {
  const far = corners.map(([x, y]) => Math.hypot(x - finger[0], y - finger[1]));
  const least = Math.min(...far);
  return least <= near ? far.indexOf(least) : null;
}

/** Between two places of a file, in metres: straight, and along each way. */
export const between = (a, b, step = 1) => ({ whole: a.distanceTo(b) * step, x: Math.abs(a.x - b.x) * step, y: Math.abs(a.y - b.y) * step, z: Math.abs(a.z - b.z) * step });

/** The three edges of a box that are measured along: those towards the person, on the floor and up the side. ``from``: where the person stands. */
export function edgesOf(box, from) {
  const { min, max } = box; const mid = box.getCenter(new THREE.Vector3()); const air = Math.max(max.x - min.x, max.y - min.y, max.z - min.z) * 0.05;
  const front = from.z >= mid.z ? max.z + air : min.z - air; const right = from.x >= mid.x ? max.x + air : min.x - air;
  const other = from.x >= mid.x ? min.x - air : max.x + air; const v = (x, y, z) => new THREE.Vector3(x, y, z);
  return [["x", v(min.x, min.y, front), v(max.x, min.y, front)], ["z", v(right, min.y, min.z), v(right, min.y, max.z)], ["y", v(other, min.y, front), v(other, max.y, front)]];
}

/** Names come out of files by strangers; here they are written into a drawing as text, never as part of it. */
export const plainText = (t) => String(t).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
