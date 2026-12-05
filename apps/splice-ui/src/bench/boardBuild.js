import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

/**
 * The recorded board, built in front of the viewer as the run passes each spine step. Everything drawn comes from the
 * run's own files: the parts, pads, silkscreen and mask from KiCad's GLB export, and every track, via and filled pour
 * from the .kicad_pcb (GET /v1/bench/board). Nothing is invented: a step that changes nothing on the board (decoupling,
 * not recorded) changes nothing here.
 */

// Which spine step reveals what, in run order. update(key, frac) maps a step and its progress to the board's state.
const STAGES = ["design", "pin_coverage", "schematic", "readback", "erc", "placement", "freerouting", "krt", "copper",
  "finish", "drc", "track_current", "decoupling", "fab"];
const at = (key) => STAGES.indexOf(key);

const COPPER = 0xc9935a; // the board's own material, not interface chrome
const COPPER_DIM = 0x8a6a44;
const ACCENT = 0x3ebd86;
const POWER_MIN_MM = 1.0; // tracks this wide or wider are the board's power paths (widths as routed)

const ease = (t) => 1 - (1 - Math.min(1, Math.max(0, t))) ** 3;

/** Flat ribbons along each track, merged into one geometry in drawing order so a draw range can grow them. */
function ribbonGeometry(tracks, map, y) {
  const pos = [];
  for (const t of tracks) {
    const half = (t.width * map.s) / 2;
    for (let i = 0; i < t.points.length - 1; i++) {
      const [ax, az] = map.p(t.points[i]);
      const [bx, bz] = map.p(t.points[i + 1]);
      const dx = bx - ax;
      const dz = bz - az;
      const len = Math.hypot(dx, dz) || 1;
      const nx = (-dz / len) * half;
      const nz = (dx / len) * half;
      pos.push(ax + nx, y, az + nz, ax - nx, y, az - nz, bx + nx, y, bz + nz);
      pos.push(ax - nx, y, az - nz, bx - nx, y, bz - nz, bx + nx, y, bz + nz);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.computeVertexNormals();
  return g;
}

function viaGeometry(vias, map, y) {
  const g = new THREE.CylinderGeometry(1, 1, 1, 12, 1, true);
  const out = [];
  const pos = g.attributes.position;
  for (const v of vias) {
    const [x, z] = map.p(v.at);
    const r = (v.size * map.s) / 2;
    for (let i = 0; i < pos.count; i++) {
      out.push(x + pos.getX(i) * r, y + pos.getY(i) * map.thick * 1.2, z + pos.getZ(i) * r);
    }
  }
  const idx = g.index.array;
  const merged = new THREE.BufferGeometry();
  merged.setAttribute("position", new THREE.Float32BufferAttribute(out, 3));
  const indices = [];
  for (let n = 0; n < vias.length; n++) for (const i of idx) indices.push(i + n * pos.count);
  merged.setIndex(indices);
  merged.computeVertexNormals();
  g.dispose();
  return merged;
}

function pourMeshes(pours, map, yTop, yBottom, material) {
  const group = new THREE.Group();
  for (const p of pours) {
    const shape = new THREE.Shape(p.points.map((pt) => {
      const [x, z] = map.p(pt);
      return new THREE.Vector2(x, -z);
    }));
    const geo = new THREE.ShapeGeometry(shape);
    geo.rotateX(-Math.PI / 2);
    const mesh = new THREE.Mesh(geo, material);
    mesh.position.y = p.layer === "B.Cu" ? yBottom : yTop;
    group.add(mesh);
  }
  return group;
}

/**
 * Build the board group. size: board width in scene units. Returns { group, ready, update, complete, dispose }.
 * ready resolves when the GLB has loaded (or failed; the copper and outline still draw without it).
 */
export function createBoardBuild({ geometry, modelUrl, size = 5.6, flowColours, accent }) {
  const accentColor = accent ?? ACCENT;
  const { bbox } = geometry;
  const s = size / bbox.w;
  const cx = bbox.x + bbox.w / 2;
  const cy = bbox.y + bbox.h / 2;
  const thick = 1.6 * s; // KiCad's default 1.6 mm stack, as exported
  const map = { s, thick, p: ([x, y]) => [(x - cx) * s, (y - cy) * s] };

  const group = new THREE.Group();
  const disposables = [];
  const keep = (x) => { disposables.push(x); return x; };

  // Board outline, visible from the first step
  const outlineGeo = keep(new THREE.EdgesGeometry(new THREE.BoxGeometry(bbox.w * s, thick, bbox.h * s)));
  const outline = new THREE.LineSegments(outlineGeo, keep(new THREE.LineBasicMaterial({ color: 0x98a1ac, transparent: true })));
  outline.position.y = thick / 2;
  group.add(outline);

  // Copper from the .kicad_pcb, top and bottom
  const yTop = thick + 0.004;
  const yBottom = -0.004;
  const byLayer = (layer) => geometry.tracks.filter((t) => t.layer === layer);
  const copperMat = keep(new THREE.MeshStandardMaterial({ color: COPPER, roughness: 0.35, metalness: 0.65, side: THREE.DoubleSide }));
  const copperBackMat = keep(new THREE.MeshStandardMaterial({ color: COPPER_DIM, roughness: 0.5, metalness: 0.5, side: THREE.DoubleSide }));
  const topTracks = new THREE.Mesh(keep(ribbonGeometry(byLayer("F.Cu"), map, yTop)), copperMat);
  const bottomTracks = new THREE.Mesh(keep(ribbonGeometry(byLayer("B.Cu"), map, yBottom)), copperBackMat);
  const viaMesh = new THREE.Mesh(keep(viaGeometry(geometry.vias, map, thick / 2)), copperMat);
  const power = geometry.tracks.filter((t) => t.width >= POWER_MIN_MM);
  const glowMat = keep(new THREE.MeshBasicMaterial({ color: accentColor, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide }));
  const powerGlow = new THREE.Mesh(keep(ribbonGeometry(power.map((t) => ({ ...t, width: t.width * 1.8 })), map, yTop + 0.006)), glowMat);
  const pourMat = keep(new THREE.MeshStandardMaterial({ color: COPPER_DIM, roughness: 0.6, metalness: 0.4, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
  const pours = pourMeshes(geometry.pours, map, yTop - 0.002, yBottom + 0.002, pourMat);
  pours.children.forEach((m) => keep(m.geometry));
  const copper = new THREE.Group();
  copper.add(pours, topTracks, bottomTracks, viaMesh, powerGlow);
  group.add(copper);

  // DRC scan: a thin accent bar sweeping across the board
  const scanMat = keep(new THREE.MeshBasicMaterial({ color: accentColor, transparent: true, opacity: 0, depthWrite: false }));
  const scan = new THREE.Mesh(keep(new THREE.BoxGeometry(0.03, thick * 6, bbox.h * s * 1.04)), scanMat);
  scan.position.y = thick * 2;
  group.add(scan);

  // Parts, pads, silkscreen and mask from the GLB (metres, KiCad x and y on the XZ plane)
  const model = new THREE.Group();
  model.scale.setScalar(1000 * s);
  model.position.set(-cx * s, 0, -cy * s);
  group.add(model);
  const layers = { body: [], mask: [], silk: [], pads: [] };
  const parts = [];

  const ready = new Promise((resolve) => {
    if (!modelUrl) { resolve(false); return; }
    new GLTFLoader().load(modelUrl, (gltf) => {
      model.add(gltf.scene);
      // KiCad names each part's node by its reference (D3, U1...) and puts the board-level meshes on unnamed
      // "=>[...]" nodes whose mesh names end in _PCB, _soldermask, _silkscreen or _pad.
      const json = gltf.parser.json;
      const meshNameOf = (o) => {
        const ref = gltf.parser.associations.get(o);
        const node = ref && ref.nodes !== undefined ? json.nodes[ref.nodes] : null;
        return node && node.mesh !== undefined ? json.meshes[node.mesh].name || "" : "";
      };
      const root = gltf.scene.children[0];
      for (const node of root ? root.children : []) {
        const name = node.name || "";
        if (name && !name.startsWith("=>")) { parts.push({ node, home: node.position.clone() }); continue; }
        let kind = null;
        node.traverse((o) => {
          const n = meshNameOf(o);
          if (/_PCB$/.test(n)) kind = "body";
          else if (/soldermask/i.test(n)) kind = "mask";
          else if (/silkscreen/i.test(n)) kind = "silk";
          else if (/_pad$/i.test(n)) kind = "pads";
        });
        if (kind) layers[kind].push(node);
      }
      gltf.scene.traverse((o) => {
        if (!o.isMesh) return;
        disposables.push(o.geometry);
        (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => disposables.push(m));
      });
      parts.forEach((p) => {
        p.mats = [];
        p.node.traverse((o) => {
          if (!o.isMesh) return;
          o.material = Array.isArray(o.material) ? o.material.map((m) => m.clone()) : o.material.clone();
          (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => { p.mats.push(m); disposables.push(m); });
        });
      });
      parts.sort((a, b) => a.home.x - b.home.x || a.home.z - b.home.z);
      resolve(true);
    }, undefined, () => resolve(false));
  });

  const setOpacity = (nodes, value) => {
    for (const n of nodes) {
      n.visible = value > 0.01;
      n.traverse((o) => {
        if (!o.isMesh) return;
        (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => {
          m.transparent = value < 0.99;
          m.opacity = value;
          m.depthWrite = value >= 0.99;
        });
      });
    }
  };
  const lift = 1.6 / (1000 * s); // GLB units for 1.6 scene units

  /** Board state at spine step `key`, `frac` (0..1) of the way through it. */
  const update = (key, frac = 1) => {
    const i = at(key);
    const done = (k) => i > at(k);
    const here = (k) => i === at(k);
    const f = Math.min(1, Math.max(0, frac));

    // Body and mask fade in through the schematic checks; outline is there from the start.
    const bodyT = done("erc") ? 1 : i >= at("schematic") ? ease((i - at("schematic") + f) / 3) : 0.15;
    setOpacity(layers.body, bodyT);
    setOpacity(layers.mask, bodyT * 0.95);
    setOpacity(layers.pads, done("erc") ? 1 : here("erc") ? f : 0);
    outline.material.opacity = 1 - bodyT * 0.6;

    // Placement: each part drops into its spot in turn; pours fill in.
    const placeT = done("placement") ? 1 : here("placement") ? f : 0;
    parts.forEach((p, n) => {
      const start = n / Math.max(1, parts.length) * 0.75;
      const t = ease((placeT - start) / 0.25);
      p.node.visible = t > 0;
      p.node.position.set(p.home.x, p.home.y + (1 - t) * lift, p.home.z);
    });
    pourMat.opacity = 0.55 * ease((placeT - 0.5) / 0.5);

    // Routing: tracks grow in file order on both layers, vias with them.
    const routeT = done("freerouting") ? 1 : here("freerouting") ? f : 0;
    const grow = (mesh) => {
      const n = mesh.geometry.attributes.position.count;
      mesh.geometry.setDrawRange(0, Math.floor((n / 3) * routeT) * 3);
      mesh.visible = routeT > 0;
    };
    grow(topTracks);
    grow(bottomTracks);
    viaMesh.visible = routeT > 0.98;

    // Finish: silkscreen labels appear.
    setOpacity(layers.silk, done("finish") ? 1 : here("finish") ? f : 0);

    // DRC: one sweep across the board.
    scanMat.opacity = here("drc") ? 0.85 * Math.sin(Math.PI * f) : 0;
    scan.position.x = (f - 0.5) * bbox.w * s;

    // Track current: the power paths (tracks 1 mm and wider, as routed) light up.
    glowMat.opacity = here("track_current") ? 0.95 * Math.min(1, 2.2 * Math.sin(Math.PI * f)) : 0;

    // Fab: the stack lifts apart into its layers and settles back.
    const ex = here("fab") ? Math.sin(Math.PI * f) : 0;
    spreadLayers(1.25 * ex, placeT >= 1);
  };

  /** Lift the layers apart by `spread` scene units: parts highest, then silkscreen, mask, top copper; bottom copper down. */
  function spreadLayers(spread, partsPlaced = true) {
    copper.position.y = spread * 0.5;
    bottomTracks.position.y = -spread * 0.6;
    layers.silk.forEach((n) => { n.position.y = (spread * 1.0) / (1000 * s); });
    layers.mask.forEach((n) => { n.position.y = (spread * 0.75) / (1000 * s); });
    if (partsPlaced) parts.forEach((p) => { p.node.position.y = p.home.y + (spread * 1.6) / (1000 * s); });
  }

  /** Viewer controls on a finished board: show or hide each layer, and lift the stack apart (0..1). */
  const setLayers = (show) => {
    const on = (k) => show[k] !== false;
    parts.forEach((p) => { p.node.visible = on("parts"); });
    layers.silk.forEach((n) => { n.visible = on("silk"); });
    layers.mask.forEach((n) => { n.visible = on("mask"); });
    layers.body.forEach((n) => { n.visible = on("body"); });
    layers.pads.forEach((n) => { n.visible = on("topCopper"); });
    topTracks.visible = on("topCopper");
    viaMesh.visible = on("topCopper") || on("bottomCopper");
    bottomTracks.visible = on("bottomCopper");
    pours.children.forEach((m) => { m.visible = m.position.y > 0 ? on("topCopper") : on("bottomCopper"); });
  };
  const setExplode = (v) => spreadLayers(1.8 * Math.min(1, Math.max(0, v)));
  /** Which part a ray hits, by reference (D3, U1...). */
  const partAt = (raycaster) => {
    const hit = raycaster.intersectObjects(parts.map((p) => p.node), true)[0];
    if (!hit) return null;
    let o = hit.object;
    while (o && !parts.some((p) => p.node === o)) o = o.parent;
    return o ? o.name : null;
  };

  /** Finished board, nothing moving (reduced motion, paused, or no run). */
  const complete = () => {
    update("decoupling", 1);
    glowMat.opacity = 0;
    scanMat.opacity = 0;
  };

  const dispose = () => {
    disposables.forEach((d) => d?.dispose?.());
  };

  update("design", 0);
  // ------------------------------------------------------------------ tour: light chosen nets, dim the rest
  const FLOW_COLOUR = {
    data: flowColours?.data ?? 0x3ebd86,
    power: flowColours?.power ?? 0xe0a43e,
    usb: flowColours?.usb ?? 0x7fd6d1,
    none: flowColours?.none ?? 0xe4e7eb,
  };
  const lit = new THREE.Group();
  group.add(lit);
  let pulses = null;

  /** Polylines of a net's copper, in scene units, with their lengths (both layers). */
  const netPaths = (net) => geometry.tracks.filter((t) => t.net === net || t.net === "/" + net || t.net?.replace(/^\//, "") === net)
    .map((t) => {
      const pts = t.points.map((pt) => { const [x, z] = map.p(pt); return new THREE.Vector3(x, t.layer === "B.Cu" ? yBottom - 0.006 : yTop + 0.008, z); });
      let len = 0;
      const cum = [0];
      for (let i = 1; i < pts.length; i++) { len += pts[i].distanceTo(pts[i - 1]); cum.push(len); }
      return { pts, cum, len, width: t.width };
    });

  const clearHighlight = () => {
    lit.children.slice().forEach((m) => { lit.remove(m); m.geometry?.dispose(); m.material?.dispose(); });
    pulses = null;
    copperMat.opacity = 1; copperMat.transparent = false;
    copperBackMat.opacity = 1; copperBackMat.transparent = false;
    parts.forEach((p) => p.mats?.forEach((m) => { m.transparent = false; m.opacity = 1; m.depthWrite = true; }));
    setOpacity(layers.body, 1);
    setOpacity(layers.mask, 0.95);
  };

  /** Light `nets` in the flow's colour with pulses running along their copper, and dim every part not in `refs`. */
  const highlight = ({ refs = [], nets = [], flow = "none" } = {}) => {
    clearHighlight();
    const colour = FLOW_COLOUR[flow] ?? FLOW_COLOUR.none;
    const keepRefs = new Set(refs);
    if (refs.length || nets.length) {
      copperMat.transparent = true; copperMat.opacity = 0.28;
      copperBackMat.transparent = true; copperBackMat.opacity = 0.2;
      // Let bottom-layer copper show through the board while a block is lit.
      setOpacity(layers.body, 0.42);
      setOpacity(layers.mask, 0.42);
      parts.forEach((p) => {
        if (keepRefs.has(p.node.name)) return;
        p.mats?.forEach((m) => { m.transparent = true; m.opacity = 0.16; m.depthWrite = false; });
      });
    }
    const paths = nets.flatMap(netPaths);
    const tracksOf = nets.flatMap((n) => geometry.tracks.filter((t) => t.net === n || t.net === "/" + n));
    if (tracksOf.length) {
      const glow = new THREE.Mesh(ribbonGeometry(tracksOf.map((t) => ({ ...t, width: Math.max(t.width * 1.4, 0.5) })), map, yTop + 0.01),
        new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.85, depthWrite: false, side: THREE.DoubleSide }));
      lit.add(glow);
      const bottom = tracksOf.filter((t) => t.layer === "B.Cu");
      if (bottom.length) {
        const g2 = new THREE.Mesh(ribbonGeometry(bottom.map((t) => ({ ...t, width: Math.max(t.width * 1.4, 0.5) })), map, yBottom - 0.01),
          new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.85, depthWrite: false, side: THREE.DoubleSide }));
        lit.add(g2);
      }
    }
    if (flow !== "none" && paths.length) {
      const spacing = 0.42;
      const slots = [];
      paths.forEach((path, pi) => { for (let d = 0; d < path.len; d += spacing) slots.push({ pi, d }); });
      const count = Math.min(slots.length, 1500);
      const dot = new THREE.SphereGeometry(0.05, 10, 8);
      const mat = new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.95, depthWrite: false });
      const inst = new THREE.InstancedMesh(dot, mat, count);
      lit.add(inst);
      pulses = { inst, slots: slots.slice(0, count), paths, spacing, t: 0 };
      tickPulses(0);
    }
  };

  const tmpM = new THREE.Matrix4();
  const tmpP = new THREE.Vector3();
  function tickPulses(dt) {
    if (!pulses) return;
    pulses.t = (pulses.t + dt * 0.9) % pulses.spacing;
    pulses.slots.forEach((slot, i) => {
      const path = pulses.paths[slot.pi];
      const d = Math.min(path.len, slot.d + pulses.t);
      let k = 1;
      while (k < path.cum.length - 1 && path.cum[k] < d) k += 1;
      const a = path.pts[k - 1];
      const b = path.pts[k];
      const seg = path.cum[k] - path.cum[k - 1] || 1;
      tmpP.copy(a).lerp(b, (d - path.cum[k - 1]) / seg);
      tmpM.makeTranslation(tmpP.x, tmpP.y, tmpP.z);
      pulses.inst.setMatrixAt(i, tmpM);
    });
    pulses.inst.instanceMatrix.needsUpdate = true;
  }

  /** Centre and size, in scene units, of the box around `refs` (from the board file's part positions). */
  const frameOf = (refs = []) => {
    const pts = geometry.parts.filter((p) => refs.includes(p.ref)).map((p) => map.p(p.at));
    if (!pts.length) return { x: 0, z: 0, size: bbox.w * s };
    const xs = pts.map((p) => p[0]);
    const zs = pts.map((p) => p[1]);
    const size = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs), 1.2);
    return { x: (Math.max(...xs) + Math.min(...xs)) / 2, z: (Math.max(...zs) + Math.min(...zs)) / 2, size };
  };

  return { group, ready, update, complete, dispose, setLayers, setExplode, partAt, highlight, clearHighlight, tickPulses, frameOf,
    counts: geometry.counts };
}
