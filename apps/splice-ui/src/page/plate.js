import * as THREE from "three";
import { GLTFExporter } from "three/examples/jsm/exporters/GLTFExporter.js";

const THICK = 0.0016; // metres: what nearly every board is
const near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.02;

/** The lines of a board's edge put end to end: every closed line, the longest way round first. */
export function loopsOf(edges) {
  const left = edges.map((e) => [...e]); const loops = [];
  while (left.length) {
    const line = left.shift();
    while (!near(line[0], line.at(-1))) {
      const i = left.findIndex((e) => near(e[0], line.at(-1)) || near(e.at(-1), line.at(-1)));
      if (i < 0) break; // it stays open: drawn closed by a straight line
      const [next] = left.splice(i, 1);
      line.push(...(near(next[0], line.at(-1)) ? next : next.reverse()).slice(1));
    }
    if (line.length > 2) loops.push(near(line[0], line.at(-1)) ? line.slice(0, -1) : line);
  }
  const area = (l) => Math.abs(l.reduce((s, [x, y], i) => { const [u, v] = l[(i + 1) % l.length]; return s + x * v - u * y; }, 0)) / 2;
  return loops.map((l) => [area(l), l]).filter(([a]) => a > 0.05).sort((a, b) => b[0] - a[0]).map(([, l]) => l);
}

/** Puts a published shape where its part stands, as KiCad does: moved and turned on its footprint, then with the footprint; under the board it is turned over. Millimetres and degrees in, metres out. */
export function stand(shape, how, part) {
  const [ox, oy, oz] = how.offset; const [rx, ry, rz] = how.rotate.map((v) => -THREE.MathUtils.degToRad(v)); const [sx, sy, sz] = how.scale;
  const up = new THREE.Matrix4().makeRotationX(-Math.PI / 2); // KiCad thinks with z up, a GLB with y up
  const own = new THREE.Matrix4().makeTranslation(ox / 1000, oy / 1000, oz / 1000)
    .multiply(new THREE.Matrix4().makeRotationZ(rz)).multiply(new THREE.Matrix4().makeRotationY(ry)).multiply(new THREE.Matrix4().makeRotationX(rx)).multiply(new THREE.Matrix4().makeScale(sx, sy, sz));
  const under = part.layer === "B.Cu";
  const place = new THREE.Matrix4().makeTranslation(part.at[0] / 1000, -part.at[1] / 1000, under ? -THICK : 0).multiply(new THREE.Matrix4().makeRotationZ(THREE.MathUtils.degToRad(part.rotation)));
  if (under) place.multiply(new THREE.Matrix4().makeRotationX(Math.PI));
  shape.applyMatrix4(new THREE.Matrix4().multiply(up).multiply(place).multiply(own).multiply(up.clone().invert()));
  return shape;
}

/** Every part that has published shapes, by its reference. ``shapeOf(name)`` gives an Object3D of its own, or null where there is none; such a part is left to be drawn as a block. */
export async function partsOf(geometry, shapeOf) {
  const all = await Promise.all(geometry.parts.map(async (part) => {
    const got = (await Promise.all((part.shapes ?? []).map(async (how) => { const o = await shapeOf(how.name).catch(() => null); return o && stand(o, how, part); }))).filter(Boolean);
    if (!got.length) return null;
    const group = new THREE.Group(); group.name = part.ref; group.add(...got); return group;
  }));
  return all.filter(Boolean);
}

/** The bare board as a model, where no KiCad is at hand to draw it: its edge, its cut-outs and its holes, and the ``parts`` that stand on it. The address of a GLB. */
export async function plateOf(geometry, parts = []) {
  const [edge, ...holes] = loopsOf(geometry.edges ?? []);
  const { x, y, w, h } = geometry.bbox;
  const to = ([a, b]) => new THREE.Vector2(a / 1000, b / 1000);
  const shape = new THREE.Shape((edge ?? [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]).map(to));
  shape.holes = holes.map((l) => new THREE.Path(l.map(to)));
  const body = new THREE.ExtrudeGeometry(shape, { depth: THICK, bevelEnabled: false, curveSegments: 6 });
  body.rotateX(Math.PI / 2); // KiCad counts down the page: that is towards the viewer
  const mesh = new THREE.Mesh(body, new THREE.MeshStandardMaterial({ color: 0x2f5d46, roughness: 0.7, metalness: 0 }));
  mesh.name = "board_PCB";
  const scene = new THREE.Scene(); scene.add(mesh, ...parts);
  const data = await new GLTFExporter().parseAsync(scene, { binary: true });
  return URL.createObjectURL(new Blob([data], { type: "model/gltf-binary" }));
}
