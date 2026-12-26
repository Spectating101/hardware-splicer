import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

/** A shape as one piece for each of its colours. KiCad gives every pin a piece of its own, and a board has thousands of them, each of which the graphics card would have to be told of. */
export function joined(scene) {
  scene.updateMatrixWorld(true);
  const by = new Map();
  scene.traverse((o) => {
    if (!o.isMesh) return;
    const m = o.material; const key = [m.color?.getHex(), m.opacity, m.transparent, m.metalness, m.roughness].join(" ");
    const g = new THREE.BufferGeometry(); for (const k of ["position", "normal"]) if (o.geometry.attributes[k]) g.setAttribute(k, o.geometry.attributes[k].clone());
    if (!g.attributes.normal) g.computeVertexNormals();
    g.setIndex(o.geometry.index ? o.geometry.index.clone() : [...Array(g.attributes.position.count).keys()]);
    g.applyMatrix4(o.matrixWorld); g.normalizeNormals();
    if (!by.has(key)) by.set(key, [m, []]); by.get(key)[1].push(g);
  });
  const out = new THREE.Group();
  for (const [m, list] of by.values()) { const g = list.length > 1 ? mergeGeometries(list, false) : list[0]; if (g) out.add(new THREE.Mesh(g, m)); }
  return out;
}

/** The published shapes that lie beside the page, each fetched once: a function from a name to a copy of the shape, or null. ``none()``: whether not one was prepared. */
export function shapesAt(base, get = fetch) {
  const index = get(`${base}index.json`).then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
  const had = new Map();
  const load = async (name) => {
    if (!(await index)[name]) return null;
    const res = await get(`${base}${name.split("/").map(encodeURIComponent).join("/")}.glb.gz`);
    if (!res.ok) return null;
    const packed = await res.arrayBuffer(); // some servers unpack it on the way, by its name
    const data = new Uint8Array(packed, 0, 2)[0] === 0x1f ? await new Response(new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer() : packed;
    return joined((await new GLTFLoader().parseAsync(data, "")).scene);
  };
  return Object.assign(async (name) => { if (!had.has(name)) had.set(name, load(name)); const got = await had.get(name); if (!got) return null; const own = got.clone(true); own.traverse((o) => { o.name = ""; }); return own; }, { none: async () => !Object.keys(await index).length });
}
