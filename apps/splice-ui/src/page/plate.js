import * as THREE from "three";
import { GLTFExporter } from "three/examples/jsm/exporters/GLTFExporter.js";
import { NotDrawn, outlineOf } from "./edge.js";

const thick = (geometry) => (geometry.thickness > 0 ? geometry.thickness : 1.6) / 1000; // metres; 1.6 mm is what KiCad takes where a file does not say it
/** Puts a published shape where its part stands, as KiCad does: moved and turned on its footprint, then with the footprint; under a board of ``high`` metres it is turned over. Millimetres and degrees in, metres out. */
export function stand(shape, how, part, high) {
  const [ox, oy, oz] = how.offset; const [rx, ry, rz] = how.rotate.map((v) => -THREE.MathUtils.degToRad(v)); const [sx, sy, sz] = how.scale;
  const up = new THREE.Matrix4().makeRotationX(-Math.PI / 2); // KiCad thinks with z up, a GLB with y up
  const own = new THREE.Matrix4().makeTranslation(ox / 1000, oy / 1000, oz / 1000)
    .multiply(new THREE.Matrix4().makeRotationZ(rz)).multiply(new THREE.Matrix4().makeRotationY(ry)).multiply(new THREE.Matrix4().makeRotationX(rx)).multiply(new THREE.Matrix4().makeScale(sx, sy, sz));
  const under = part.layer === "B.Cu";
  const place = new THREE.Matrix4().makeTranslation(part.at[0] / 1000, -part.at[1] / 1000, under ? -high : 0).multiply(new THREE.Matrix4().makeRotationZ(THREE.MathUtils.degToRad(part.rotation)));
  if (under) place.multiply(new THREE.Matrix4().makeRotationX(Math.PI));
  shape.applyMatrix4(new THREE.Matrix4().multiply(up).multiply(place).multiply(own).multiply(up.clone().invert()));
  return shape;
}

/** Every part that has published shapes, by its reference. ``shapeOf(name)`` gives an Object3D of its own, or null where there is none; such a part is left to be drawn as a block. */
export async function partsOf(geometry, shapeOf) {
  const all = await Promise.all(geometry.parts.map(async (part) => {
    const got = (await Promise.all((part.shapes ?? []).map(async (how) => { const o = await shapeOf(how.name).catch(() => null); return o && stand(o, how, part, thick(geometry)); }))).filter(Boolean);
    if (!got.length) return null;
    const group = new THREE.Group(); group.name = part.ref; group.add(...got); return group;
  }));
  return all.filter(Boolean);
}

const FACE = { bare: "#64735f", copper: "#788872", ring: "#9aa58f", hole: "#39423a" }; // under the lacquer copper is the lighter green

/** One face of the board with its copper, as a picture over the board's rectangle; null where nothing can be painted. */
function faceOf({ bbox, tracks, vias, pours }, layer) {
  const canvas = document.createElement("canvas"); const long = Math.max(bbox.w, bbox.h); const fine = Math.min(3072, Math.max(2048, long * 16)) / long; // dots for a millimetre
  canvas.width = Math.max(1, Math.round(bbox.w * fine)); canvas.height = Math.max(1, Math.round(bbox.h * fine));
  const pen = canvas.getContext?.("2d", { willReadFrequently: true }); if (!pen) return null; // painted once and packed: the graphics card would only be in the way
  pen.fillStyle = FACE.bare; pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.scale(canvas.width / bbox.w, canvas.height / bbox.h); pen.translate(-bbox.x, -bbox.y); pen.lineCap = pen.lineJoin = "round"; pen.fillStyle = pen.strokeStyle = FACE.copper;
  const line = (points) => { pen.beginPath(); points.forEach(([x, y], i) => (i ? pen.lineTo(x, y) : pen.moveTo(x, y))); };
  for (const p of pours ?? []) if (p.layer === layer) { line(p.points); pen.fill(); }
  for (const t of tracks ?? []) if (t.layer === layer) { line(t.points); pen.lineWidth = t.width; pen.stroke(); }
  for (const [colour, wide] of [[FACE.ring, (v) => v.size], [FACE.hole, (v) => v.drill ?? v.size / 2]]) { pen.fillStyle = colour; for (const v of vias ?? []) { pen.beginPath(); pen.arc(v.at[0], v.at[1], wide(v) / 2, 0, 7); pen.fill(); } }
  return canvas;
}

/** The bare board as a model, where no KiCad is at hand to draw it: its edge, its cut-outs, its copper, and the ``parts`` that stand on it. The address of a GLB; NotDrawn where its edge does not make one board. */
export async function plateOf(geometry, parts = []) {
  const { edge, holes, why } = outlineOf(geometry.edges ?? []); if (why) throw new NotDrawn(why);
  const { x, y, w, h } = geometry.bbox; const high = thick(geometry);
  const to = ([a, b]) => new THREE.Vector2(a / 1000, b / 1000);
  const shape = new THREE.Shape(edge.map(to));
  shape.holes = holes.map((l) => new THREE.Path(l.map(to)));
  const body = new THREE.ExtrudeGeometry(shape, { depth: high, bevelEnabled: false, curveSegments: 6 });
  body.rotateX(Math.PI / 2); // KiCad counts down the page: that is towards the viewer
  const mesh = new THREE.Mesh(body, new THREE.MeshStandardMaterial({ color: 0x2f5d46, roughness: 0.7, metalness: 0 }));
  mesh.name = "board_PCB";
  const scene = new THREE.Scene(); scene.add(mesh, ...parts);
  for (const [layer, up] of [["F.Cu", true], ["B.Cu", false]]) {
    const picture = faceOf(geometry, layer); if (!picture) continue;
    const face = new THREE.ShapeGeometry(shape); const at = face.attributes.position; const uv = face.attributes.uv;
    for (let i = 0; i < at.count; i += 1) uv.setXY(i, (at.getX(i) * 1000 - x) / w, (at.getY(i) * 1000 - y) / h); // the picture counts down, as a GLB does
    if (up) { const n = face.index.array; for (let i = 0; i < n.length; i += 3) [n[i], n[i + 1]] = [n[i + 1], n[i]]; }
    face.rotateX(Math.PI / 2); face.translate(0, up ? 0.00002 : -high - 0.00002, 0); face.computeVertexNormals();
    const map = new THREE.CanvasTexture(picture); map.colorSpace = THREE.SRGBColorSpace; map.flipY = false; map.userData.mimeType = "image/jpeg";
    const on = new THREE.Mesh(face, new THREE.MeshStandardMaterial({ map, roughness: 0.6, metalness: 0 })); on.name = `board_copper_${layer[0]}`; scene.add(on);
  }
  const data = await new GLTFExporter().parseAsync(scene, { binary: true });
  return URL.createObjectURL(new Blob([data], { type: "model/gltf-binary" }));
}
