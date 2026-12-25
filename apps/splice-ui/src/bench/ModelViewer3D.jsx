import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { arch, coversOf, partList, plainPart, pullApart, unitOf } from "./parts3d.js";
import { sceneTheme } from "./sceneTheme.js";
import { glassOf, studio } from "./studio.js";
import { canUseWebGL } from "./webgl.js";

const partName = (o) => { for (let n = o; n; n = n.parent) if (n.userData.part) return n.userData.part; return null; };

const PULLED = 0.6;
/** Plain colours for what runs in a lead; red is kept for what is refused. */
export const LEAD = { power: "#e08a1e", charge: "#2f9e63", data: "#2f74d0", signal: "#7a58c9", refused: "#d63b32", unknown: "#6f7883" };

const seconds = (from) => Math.round((Date.now() - from) / 1000);

/** What is going on while a model is not there yet. A CAD file is turned into a 3D view once, which takes up to a minute. */
function Waiting({ since }) {
  const [now, setNow] = useState(0);
  useEffect(() => { const t = setInterval(() => setNow(seconds(since)), 1000); return () => clearInterval(t); }, [since]);
  return <div className="bd-stage-note" role="status"><div className="bd-wait"><p>{now < 3 ? "Opening the model…" : "Turning the CAD file into a 3D view."}</p>
    {now >= 3 && <><progress aria-label="Working" /><p className="bd-quiet">Only the first time. It can take a minute; {now} seconds so far.</p></>}</div></div>;
}

/** One model of a design, free to turn, with its parts named under the pointer or finger. ``apart`` pulls the parts away from
    each other, a slider sets how far, and the names stand beside it: pressing one lights the part up. ``inside`` turns the covers to clear
    glass, draws the ``leads`` from contact to contact and lets a cut slide through. */
export default function ModelViewer3D({ url, zUp = true, title, onTouch, apart: pulled = false, still = false, inside = false, leads = null, onParts, paint, onPick, onUnits }) {
  const host = useRef(null);
  const api = useRef(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [apart, setApart] = useState(0);
  const [cut, setCut] = useState(0);
  const [hover, setHover] = useState(null);
  const [parts, setParts] = useState(0);
  const [names, setNames] = useState([]);
  const [chosen, setChosen] = useState(null); // the name pressed in the list or tapped on the model
  const [listed, setListed] = useState(null); // whether the names are shown; null until somebody decides
  const [since, setSince] = useState(() => Date.now());
  const told = useRef(onParts);
  told.current = onParts;
  const picks = useRef(onPick);
  picks.current = onPick;
  const tells = useRef(onUnits);
  tells.current = onUnits;
  const at = useRef(0);
  const lain = useRef(0); // how far it has laid itself open to be looked into
  const [laid, setLaid] = useState(0);

  useEffect(() => {
    const el = host.current;
    if (!el) return undefined;
    at.current = 0; lain.current = 0;
    setState("loading"); setApart(0); setCut(0); setHover(null); setParts(0); setNames([]); setChosen(null); setSince(Date.now());
    if (!canUseWebGL()) { setState("nogl"); return undefined; }
    const ctrl = new AbortController();
    const theme = sceneTheme(el);
    const stage = studio(el, theme, { plain: window.matchMedia?.("(max-width: 700px)").matches ?? false });
    const { renderer, scene, camera } = stage;
    renderer.domElement.setAttribute("role", "img");
    renderer.domElement.setAttribute("aria-label", `3D model of ${title}`);
    el.appendChild(renderer.domElement);
    const tags = document.createElement("div");
    tags.className = "bd-tags";
    el.appendChild(tags);
    const grid = new THREE.GridHelper(16, 32, theme.grid, theme.grid2);
    grid.material.transparent = true;
    grid.material.opacity = 0.45;
    grid.material.depthWrite = false;
    grid.visible = false;
    scene.add(grid);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.addEventListener("start", () => onTouch?.());
    controls.enableDamping = true;
    controls.dampingFactor = 0.1;

    let frame = 0;
    let dirty = 2;
    let moved = true; // the shadows are drawn again only when a part has moved
    let refit = () => {};
    const draw = () => { dirty = 2; };
    controls.addEventListener("change", draw);
    const wires = new THREE.Group();
    const place = () => { // the figures on the leads stay on them, and out of each other's way
      const { clientWidth: w, clientHeight: h } = el;
      const taken = [];
      for (const t of tags.children) {
        const p = t.where.clone().applyMatrix4(wires.matrixWorld).project(camera);
        let [x, y] = [((p.x + 1) / 2) * w, ((1 - p.y) / 2) * h];
        for (const o of taken) if (Math.abs(o[0] - x) < (o[2] + t.offsetWidth) / 2 + 4 && Math.abs(o[1] - y) < 24) y = o[1] + (y >= o[1] ? 25 : -25);
        taken.push([x, y, t.offsetWidth]);
        t.style.transform = `translate(-50%, -50%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
        t.style.visibility = p.z < 1 ? "visible" : "hidden";
      }
    };
    const tick = () => {
      frame = requestAnimationFrame(tick);
      controls.update();
      if (dirty > 0) {
        dirty -= 1;
        if (moved) { moved = false; stage.shadows([grid, wires]); }
        stage.render();
        if (tags.childElementCount) place();
      }
    };
    const resize = () => {
      const { clientWidth: w, clientHeight: h } = el;
      if (!w || !h) return;
      stage.resize(w, h);
      draw();
    };
    const seen = new ResizeObserver(resize);
    seen.observe(el);
    resize();
    tick();

    const pieces = [];
    const holder = new THREE.Group();
    scene.add(holder);
    const knife = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 1e6);
    let lit = null;
    let kept = new Set(); // what the list has chosen stays lit
    const light = (unit) => {
      if (unit === lit) return;
      lit = unit;
      for (const p of pieces) { const on = (unit && p.unit === unit) || kept.has(p.unit); const m = p.mesh.material; if (m.emissive && !m.emissiveMap) m.emissive.set(on ? theme.accent : 0x000000).multiplyScalar(on ? 0.35 : 0); }
      draw();
    };
    /** A cut body shows a flat face where the knife went through. */
    const cuttable = (m) => {
      const was = m.onBeforeCompile;
      m.onBeforeCompile = (s, r) => { was?.call(m, s, r); s.fragmentShader = s.fragmentShader.replace("#include <opaque_fragment>", "#include <opaque_fragment>\n#ifdef HS_CUT\nif (!gl_FrontFacing) gl_FragColor.rgb = mix(diffuseColor.rgb, vec3(0.5), 0.25) * 0.75;\n#endif"); };
      return m;
    };
    fetch(url, { signal: ctrl.signal }).then(async (res) => {
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail || `The model could not be loaded (${res.status}).`);
      const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(await res.arrayBuffer(), "");
      if (ctrl.signal.aborted) return;
      const model = gltf.scene;
      if (zUp) model.rotation.x = -Math.PI / 2;
      model.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(model);
      const span = Math.max(...box.getSize(new THREE.Vector3()).toArray()) || 1;
      const centre = box.getCenter(new THREE.Vector3());
      // the file's own names: the loader strips the characters part names use, and "world" is only the root
      const nodes = gltf.parser.json.nodes || [];
      const own = (o) => {
        for (let n = o; n && n !== model; n = n.parent) {
          const node = nodes[gltf.parser.associations.get(n)?.nodes];
          if (node?.name && node.name !== "world") return node;
        }
        return null;
      };
      const meshes = [];
      let painted = false;
      const finish = renderer.capabilities.getMaxAnisotropy();
      model.traverse((o) => { if (o.isMesh) meshes.push(o); });
      const facts = new Map(); // what the model says of a body: {says, source, layer, axis, cover, runs}
      for (const mesh of meshes) {
        const node = own(mesh);
        const name = node?.name || mesh.name;
        const known = mesh.material.name.startsWith("hs-part"); // the CAD file's own colour for this part
        const plain = !known && !mesh.material.map && !mesh.geometry.attributes.color && zUp;
        const was = mesh.material;
        mesh.material = cuttable(plain ? new THREE.MeshStandardMaterial({ color: theme.part, roughness: 0.6, metalness: 0 })
          : known && !was.isMeshPhysicalMaterial && /glass|screen/.test(was.name) ? new THREE.MeshPhysicalMaterial({ color: was.color, roughness: 0.05, clearcoat: 1, clearcoatRoughness: 0.03 }) : was.clone());
        for (const k of ["map", "normalMap", "roughnessMap", "emissiveMap"]) if (mesh.material[k]) mesh.material[k].anisotropy = Math.min(8, finish);
        mesh.material.clippingPlanes = [knife];
        mesh.material.clipShadows = true;
        mesh.castShadow = mesh.receiveShadow = true;
        if (known) painted = true;
        mesh.userData.part = unitOf(name) || `part ${meshes.indexOf(mesh)}`;
        if (node?.extras?.layer != null || node?.extras?.says) facts.set(mesh.userData.part, node.extras);
        if (!known && (mesh.geometry.index ? mesh.geometry.index.count < 240000 : true)) {
          const lines = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry, 32), new THREE.LineBasicMaterial({ color: theme.edge, transparent: true, opacity: 0.35, clippingPlanes: [knife] }));
          lines.raycast = () => {};
          mesh.add(lines);
        }
        pieces.push({ mesh, unit: mesh.userData.part, look: mesh.material, home: mesh.position.clone(), turned: mesh.quaternion.clone(), size: mesh.scale.clone(), box: new THREE.Box3().setFromObject(mesh) });
      }
      const boxes = new Map();
      for (const p of pieces) boxes.set(p.unit, (boxes.get(p.unit) ?? new THREE.Box3()).union(p.box));
      const units = [...boxes].map(([key, b]) => ({ key, name: key, box: { min: b.min.toArray(), max: b.max.toArray() }, ...(({ layer = null, axis = null, cover = null } = {}) => ({ layer, axis, cover }))(facts.get(key)) }));
      const moves = pullApart(units, span);
      const covers = coversOf(units, span);
      for (const p of pieces) {
        const world = p.mesh.parent.getWorldQuaternion(new THREE.Quaternion()).invert();
        p.away = new THREE.Vector3(...moves.get(p.unit)).applyQuaternion(world).divide(p.mesh.parent.getWorldScale(new THREE.Vector3()));
        p.under = p.mesh.parent.matrixWorld.clone(); // a packed file hangs a body's pieces below a parent of its own size
      }
      holder.add(model, wires);
      holder.scale.setScalar(7 / span);
      holder.position.copy(centre).multiplyScalar(-7 / span);
      const ground = (y) => { grid.position.y = y; stage.floorAt(y); };
      ground((box.min.y - centre.y) * (7 / span) - 0.01);
      grid.visible = !painted;
      const looking = new THREE.Vector3(...(painted ? [-0.5, 0.62, 1] : [0.52, 0.42, 0.74])).normalize(); // a finished thing starts where its picture was taken
      const tall = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
      const whole = () => { const b = new THREE.Box3(); for (const p of pieces) b.expandByObject(p.mesh); return b; };
      /** As close as the whole of it still shows, whatever its shape and the shape of the window, seen from ``from``. */
      const fit = (from) => {
        const b = whole();
        const mid = b.getCenter(new THREE.Vector3());
        const half = b.getSize(new THREE.Vector3()).multiplyScalar(0.5);
        const right = new THREE.Vector3(0, 1, 0).cross(from).normalize();
        const up = from.clone().cross(right);
        const room = camera.aspect * (camera.view?.enabled ? 1 - (2 * Math.abs(camera.view.offsetX)) / camera.view.fullWidth : 1);
        let far = 0;
        for (const x of [-1, 1]) for (const y of [-1, 1]) for (const z of [-1, 1]) {
          const p = new THREE.Vector3(x * half.x, y * half.y, z * half.z);
          far = Math.max(far, p.dot(from) + Math.max(Math.abs(p.dot(up)) / tall, Math.abs(p.dot(right)) / (tall * room)));
        }
        controls.target.copy(mid);
        camera.position.copy(from).multiplyScalar(far * 1.04).add(mid);
        draw();
      };
      const home = () => fit(looking);
      refit = () => fit(camera.position.clone().sub(controls.target).normalize());
      home();
      controls.minDistance = 0.9;
      controls.maxDistance = 80;
      let open = false;
      const wear = () => { for (const p of pieces) { const clear = open && covers.has(p.unit); if (clear && !p.glass) { p.glass = facts.get(p.unit)?.layer > 0 ? glassOf(0.001, 0.2) : glassOf(0.012, 0.4); p.glass.clippingPlanes = [knife]; } p.mesh.material = clear ? p.glass : p.look; p.mesh.castShadow = !clear; p.mesh.renderOrder = clear ? 3 : 0; } moved = true; draw(); };
      // a thing with a hinge may say how it lies so that one can look into it: {turn: {units: ending of their names, at, dir, deg}, over: turned onto its face}
      const lies = gltf.parser.json.asset?.extras?.inside ?? null;
      let laid = 0;
      const about = (point, dir, deg) => new THREE.Matrix4().makeTranslation(...point).multiply(new THREE.Matrix4().makeRotationAxis(new THREE.Vector3(...dir).normalize(), THREE.MathUtils.degToRad(deg))).multiply(new THREE.Matrix4().makeTranslation(...point.map((v) => -v)));
      const bends = new Set(lies?.turn ? pieces.filter((p) => p.unit.endsWith(lies.turn.units) || lies.turn.also?.includes(p.unit)) : []);
      const put = (k) => {
        const bend = laid && lies?.turn ? about(lies.turn.at, lies.turn.dir, lies.turn.deg * laid) : null;
        for (const p of pieces) {
          p.mesh.position.copy(p.home).addScaledVector(p.away, k); p.mesh.quaternion.copy(p.turned); p.mesh.scale.copy(p.size);
          if (bend && bends.has(p)) { p.mesh.updateMatrix(); p.mesh.matrix.premultiply(p.under).premultiply(bend).premultiply(p.under.clone().invert()).decompose(p.mesh.position, p.mesh.quaternion, p.mesh.scale); }
        }
        holder.rotation.x = lies?.over ? Math.PI * laid : 0;
        wires.userData.bend = bend;
        ground(whole().min.y - 0.01); // the floor goes down with the lowest part
        moved = true;
      };
      api.current = { apart: (k) => { put(k); refit(); }, reset: home, covers: covers.size,
        lies: Boolean(lies), lay: (k, apart_) => { laid = k; put(apart_); fit(k > 0.5 && lies?.from ? new THREE.Vector3(...lies.from).normalize() : looking); },
        inside: (on) => { open = on; const k = lit; wear(); lit = undefined; light(k ?? null); },
        cut: (k) => { // from the far end of its longest side
          const b = whole(); const size = b.getSize(new THREE.Vector3()); const i = size.x >= size.z ? "x" : "z";
          knife.normal.set(i === "x" ? -1 : 0, 0, i === "z" ? -1 : 0);
          knife.constant = k > 0 ? b.max[i] - k * size[i] : 1e6;
          for (const p of pieces) { const on = k > 0; if (p.look.defines?.HS_CUT !== (on ? "" : undefined)) { p.look.defines = { ...p.look.defines }; if (on) p.look.defines.HS_CUT = ""; else delete p.look.defines.HS_CUT; p.sides ??= p.look.side; p.look.side = on ? THREE.DoubleSide : p.sides; p.look.needsUpdate = true; } }
          moved = true; draw();
        },
        /** [{key, units: [a, b], via, kind, state, label}]: along the cable the model has for it, else over the top of what lies between. */
        leads: (list) => {
          wires.traverse((o) => { o.geometry?.dispose?.(); o.material?.dispose?.(); }); wires.clear(); tags.replaceChildren();
          const thick = span * 0.0026;
          for (const l of list ?? []) {
            const run = (l.via && facts.get(l.via)?.runs?.find((r) => !l.run || r.is === l.run)) || null;
            const [a, b] = l.units.map((u) => units.find((x) => x.key === u));
            const bent = (p) => (wires.userData.bend && l.units.some((u) => u?.endsWith(lies.turn.units)) ? p.applyMatrix4(wires.userData.bend) : p);
            const line = run ? run.at.map((p) => bent(new THREE.Vector3(...p))) : a && b ? arch(a, b, a.axis ?? [0, 1, 0], span * 0.05).map((p) => bent(new THREE.Vector3(...p))) : null;
            if (!line) continue;
            const curve = new THREE.CatmullRomCurve3(line, false, "centripetal");
            const colour = new THREE.Color(l.state === "refused" ? LEAD.refused : l.state === "not_known" ? LEAD.unknown : LEAD[l.kind] ?? LEAD.unknown);
            const body = new THREE.MeshStandardMaterial({ color: colour, emissive: colour, emissiveIntensity: 0.55, roughness: 0.4 });
            const ghost = new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.3, depthTest: false, depthWrite: false });
            const add = (g, shape) => { const m = new THREE.Mesh(shape, body); const s = new THREE.Mesh(shape, ghost); s.renderOrder = 8; m.raycast = s.raycast = () => {}; g.add(m, s); };
            const dashes = l.state === "not_known" ? Math.max(6, Math.round(curve.getLength() / (thick * 9))) : 1;
            for (let i = 0; i < dashes; i += 1) { const part = dashes === 1 ? curve : new THREE.CatmullRomCurve3(curve.getPoints(dashes * 6).slice(i * 6, i * 6 + 4)); add(wires, new THREE.TubeGeometry(part, dashes === 1 ? 90 : 6, thick / 2, 8)); }
            for (const e of [line[0], line.at(-1)]) { const dot = new THREE.SphereGeometry(thick * 1.05, 16, 12); dot.translate(e.x, e.y, e.z); add(wires, dot); }
            if (l.label) { const t = document.createElement("span"); t.className = "bd-tag"; t.dataset.kind = l.state === "refused" ? "refused" : l.state === "not_known" ? "unknown" : l.kind; t.textContent = l.label; t.where = curve.getPoint(run?.tag ?? 0.5); tags.append(t); }
          }
          draw();
        },
        paint: (how) => { // {colourOf, chosen: Set, bad: Set, pale: Set|null}: where each part comes from, and what is being looked at
        const any = how?.chosen?.size > 0 || how?.bad?.size > 0;
        for (const p of pieces) {
          const m = p.look;
          p.own ??= { color: m.color.clone(), map: m.map ?? null, metalness: m.metalness, roughness: m.roughness, rough: m.roughnessMap ?? null, metal: m.metalnessMap ?? null };
          const colour = how?.colourOf?.(p.unit);
          const screen = Boolean(m.emissiveMap); // what stands on a screen stays readable
          const edge = how?.chosen?.has(p.unit) ? theme.accent : how?.bad?.has(p.unit) ? theme.failed : null;
          const flat = Boolean(colour) && !screen;
          if (Boolean(m.map) !== Boolean(!flat && p.own.map)) m.needsUpdate = true;
          m.map = flat ? null : p.own.map; m.roughnessMap = flat ? null : p.own.rough; m.metalnessMap = flat ? null : p.own.metal;
          m.color.set(flat ? colour : p.own.color);
          m.metalness = flat ? 0 : p.own.metalness;
          m.roughness = flat ? 0.75 : p.own.roughness;
          const later = how?.later?.has(p.unit); // not mounted yet at the step that stands open
          if (!edge && (later || any && !screen && !how.inside)) m.color.lerp(theme.bg, later ? 0.82 : 0.35); // the rest steps back, and nothing is painted over
          for (const x of [m, p.glass]) if (x) { x.stencilWrite = Boolean(edge); x.stencilRef = 1; x.stencilZPass = x.stencilZFail = edge ? THREE.ReplaceStencilOp : THREE.KeepStencilOp; }
          if (edge && !p.outline) {
            const width = 0.022 / (holder.scale.x * p.mesh.getWorldScale(new THREE.Vector3()).x / holder.scale.x);
            const line = new THREE.MeshBasicMaterial({ transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide, stencilWrite: true, stencilRef: 1, stencilFunc: THREE.NotEqualStencilFunc, clippingPlanes: [knife] });
            line.onBeforeCompile = (shader) => { shader.vertexShader = shader.vertexShader.replace("#include <begin_vertex>", `vec3 transformed = position + normalize(normal) * ${width.toFixed(6)};`); };
            line.customProgramCacheKey = () => `edge${width.toFixed(6)}`;
            let shell = new THREE.BufferGeometry(); // corners joined and normals of its own: a CAD file has flat faces, and often no normals at all
            shell.setAttribute("position", p.mesh.geometry.attributes.position.clone());
            if (p.mesh.geometry.index) shell.setIndex(p.mesh.geometry.index);
            shell = mergeVertices(shell);
            shell.computeVertexNormals();
            p.outline = new THREE.Mesh(shell, line);
            p.outline.raycast = () => {};
            p.outline.renderOrder = 10;
            p.mesh.add(p.outline);
          }
          if (p.outline) { p.outline.visible = Boolean(edge); if (edge) p.outline.material.color.set(edge); }
        }
        kept = new Set(); lit = undefined; light(null);
      }, light: (keys) => { kept = new Set(keys); lit = undefined; light(null); }, room: (px) => {
        const { clientWidth: w, clientHeight: h } = el;
        if (px) camera.setViewOffset(w, h, -px / 2, 0, w, h); else camera.clearViewOffset();
        refit();
      } };
      const list = partList(units);
      setNames(list);
      const count = units.length;
      setParts(count);
      told.current?.(count, covers.size, facts.size > 0);
      const skin = ({ min, max }) => { const [x, y, z] = [0, 1, 2].map((i) => max[i] - min[i]); return 2 * (x * y + y * z + z * x); };
      tells.current?.(units.map((u) => u.key), Object.fromEntries(units.map((u) => [u.key, skin(u.box)])), Object.fromEntries(facts)); // how much of the picture each is, roughly, and what the model says of it
      setState("shown");
      draw();
    }).catch((err) => { if (!ctrl.signal.aborted) { setError(err.message); setState("error"); } });

    const ray = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    const at3d = (e) => {
      const r = renderer.domElement.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ndc, camera);
      const reach = ray.intersectObjects(pieces.map((p) => p.mesh), false).filter((x) => knife.distanceToPoint(x.point) >= 0);
      const hit = reach.find((x) => !x.object.material.transparent) ?? reach[0]; // through clear glass the finger means what lies behind it
      const unit = hit ? partName(hit.object) : null;
      light(unit);
      setHover(unit ? { name: plainPart(unit), x: Math.min(e.clientX - r.left, r.width - 150), y: e.clientY - r.top } : null);
    };
    const move = (e) => { if (!e.buttons && e.pointerType !== "touch") at3d(e); };
    let down = null;
    const press = (e) => { down = [e.clientX, e.clientY]; };
    const tap = (e) => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) >= 8) return;
      if (e.pointerType === "touch") at3d(e);
      if (picks.current && e.button === 0) { at3d(e); picks.current(lit ?? null); }
    }; // a finger names a part by touching it
    const leave = (e) => { if (e.pointerType === "touch") return; light(null); setHover(null); };
    renderer.domElement.addEventListener("pointermove", move);
    renderer.domElement.addEventListener("pointerleave", leave);
    renderer.domElement.addEventListener("pointerdown", press);
    renderer.domElement.addEventListener("pointerup", tap);
    return () => {
      ctrl.abort();
      api.current = null;
      cancelAnimationFrame(frame);
      seen.disconnect();
      controls.dispose();
      scene.traverse((o) => { o.geometry?.dispose?.(); (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m?.dispose?.()); });
      for (const p of pieces) { p.look.dispose(); p.glass?.dispose(); }
      tags.remove();
      stage.dispose();
    };
  }, [url, zUp, title, onTouch]);

  // The parts travel to where they are asked to be, so a person sees which part went where.
  useEffect(() => {
    if (state !== "shown" || parts < 2) return undefined;
    const from = at.current;
    const to = pulled && !still ? PULLED : 0;
    if (from === to) return undefined;
    const put = (k) => { at.current = k; setApart(k); api.current?.apart(k); };
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { put(to); return undefined; }
    const began = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const t = Math.min(1, Math.max(0, (now - began) / 700));
      put(from + (to - from) * (1 - (1 - t) ** 4));
      if (t < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [pulled, still, state, parts]);

  // Looking inside, the covers turn to glass, and a thing that says how it lies open for that lays itself down.
  useEffect(() => {
    if (state !== "shown") return undefined;
    api.current?.inside(inside);
    if (!inside) setCut(0);
    const from = lain.current; const to = inside ? 1 : 0;
    if (from === to || !api.current?.lies) return undefined;
    const lay = (k) => { lain.current = k; api.current?.lay(k, at.current); };
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { lay(to); setLaid(to); return undefined; }
    setLaid(0);
    const began = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const t = Math.min(1, Math.max(0, (now - began) / 900));
      lay(from + (to - from) * (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2));
      if (t < 1) frame = requestAnimationFrame(step); else setLaid(to);
    });
    return () => cancelAnimationFrame(frame);
  }, [inside, state]);
  useEffect(() => { if (state === "shown" && paint) api.current?.paint({ ...paint, inside }); }, [paint, inside, state]);
  useEffect(() => { if (state === "shown") api.current?.leads(inside && !(apart > 0) ? leads : null); }, [leads, inside, state, apart > 0, laid]);
  useEffect(() => { if (state === "shown") api.current?.cut(cut); }, [cut, state]);
  const shown = !paint && pulled && state === "shown" && names.length > 1;
  const open = shown && (listed ?? (host.current?.clientWidth ?? 0) > 700);
  useEffect(() => { if (state === "shown") api.current?.room(open && (host.current?.clientWidth ?? 0) > 700 ? 230 : 0); }, [open, state]);
  useEffect(() => { if (state === "shown" && !paint) api.current?.light(shown && chosen ? names.find((n) => n.name === chosen)?.keys ?? [] : []); }, [chosen, shown, names, state]);

  return (
    <div className="bd-stage" data-model-state={state}>
      <div className="bd-canvas" ref={host} />
      {state === "loading" && <Waiting since={since} />}
      {state === "error" && <p className="bd-stage-note" role="alert">{error}</p>}
      {state === "nogl" && <p className="bd-stage-note">This browser cannot draw 3D. The model file is under Files.</p>}
      {hover && <span className="bd-tip" style={{ left: hover.x + 14, top: hover.y + 14 }}>{hover.name}</span>}
      {open && <ul className="bd-names" aria-label="Its parts">{names.map((n) => <li key={n.name}><button type="button" aria-pressed={chosen === n.name} onClick={() => setChosen((c) => (c === n.name ? null : n.name))}>
        <span>{n.name}</span>{n.keys.length > 1 && <small>{n.keys.length}</small>}</button></li>)}</ul>}
      {state === "shown" && (
        <div className="bd-stage-tools">
          {shown && <button type="button" className="wb-btn" aria-expanded={open} onClick={() => setListed(!open)}>Names</button>}
          {inside && parts > 1 && <label><span>Cut</span><input type="range" min="0" max="0.98" step="0.01" value={cut} onChange={(e) => setCut(Number(e.target.value))} /></label>}
          {pulled && parts > 1 && <label><span>How far</span><input type="range" min="0" max="1" step="0.02" value={apart}
            onChange={(e) => { const k = Number(e.target.value); at.current = k; setApart(k); api.current?.apart(k); }} /></label>}
          <button type="button" className="wb-btn" onClick={() => api.current?.reset()}>Reset view</button>
        </div>
      )}
    </div>
  );
}
