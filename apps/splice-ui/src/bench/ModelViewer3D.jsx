import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { arch, coversOf, partList, plainPart, pullApart, unitOf } from "./parts3d.js";
import { blocksOf } from "./circuit.js";
import { between, cornerNear, edgesOf, plainText, planeOf, said, stepOf, VIEWS } from "./tools3d.js";
import { Readout, Toolbar } from "./Tools3D.jsx";
import { sceneTheme } from "./sceneTheme.js";
import { glassOf, studio } from "./studio.js";
import { canUseWebGL } from "./webgl.js";

const partName = (o) => { for (let n = o; n; n = n.parent) if (n.userData.part) return n.userData.part; return null; };

const PULLED = 0.6;

const WAYS = []; // 26 directions: the outermost points of a body along them stand for the whole of it, however it is turned
for (const x of [-1, 0, 1]) for (const y of [-1, 0, 1]) for (const z of [-1, 0, 1]) if (x || y || z) WAYS.push([x, y, z]);
function hull(geometry) {
  const at = geometry.attributes.position; const best = WAYS.map(() => [-Infinity, 0]);
  const [xs, ys, zs] = [[], [], []];
  for (let i = 0; i < at.count; i += 1) { xs.push(at.getX(i)); ys.push(at.getY(i)); zs.push(at.getZ(i)); }
  for (let w = 0; w < WAYS.length; w += 1) { const [a, b, c] = WAYS[w]; for (let i = 0; i < at.count; i += 1) { const d = a * xs[i] + b * ys[i] + c * zs[i]; if (d > best[w][0]) best[w] = [d, i]; } }
  return [...new Set(best.map((x) => x[1]))].map((i) => new THREE.Vector3(xs[i], ys[i], zs[i]));
}
/** Plain colours for what runs in a lead; red is kept for what is refused. */
export const LEAD = { power: "#ff9a1f", charge: "#22c36f", data: "#2f8bff", signal: "#9a6cf0", radio: "#28b7d8", low: "#ffd02e", ground: "#7b8794", refused: "#ff3b30", unknown: "#b9c2cc" };
const MOST_TAGS = 4;
const WIDE = 1250; // from here on the figures of the leads stand at both sides of the picture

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
export default function ModelViewer3D({ url, zUp = true, title, onTouch, apart: pulled = false, still = false, inside = false, drawn = false, leads = null, onParts, paint, onPick, onUnits, wide = false, onWide, tools = null, copper = null, labels = null, board = null }) {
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
  const [tool, setTool] = useState(null); // the ruler or the knife in hand
  const [found, setFound] = useState(null); // what the ruler shows
  const [sized, setSized] = useState(false);
  const [gone, setGone] = useState(() => new Set()); // the bodies put out of sight
  const [slice, setSlice] = useState({ axis: "x", k: 0.35, flip: false });
  const finds = useRef(setFound);
  const boards = useRef(board);
  boards.current = board;
  const told = useRef(onParts);
  told.current = onParts;
  const picks = useRef(onPick);
  picks.current = onPick;
  const tells = useRef(onUnits);
  tells.current = onUnits;
  const at = useRef(0);
  const lain = useRef(0); // how far it has laid itself open to be looked into
  const [laid, setLaid] = useState(0);
  const begun = useRef(false);

  useEffect(() => {
    const el = host.current;
    if (!el) return undefined;
    at.current = 0; lain.current = 0; begun.current = false;
    setState("loading"); setApart(0); setCut(0); setHover(null); setParts(0); setNames([]); setChosen(null); setSince(Date.now()); setTool(null); setFound(null); setSized(false); setGone(new Set());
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
    controls.enableDamping = !stage.slow;
    controls.dampingFactor = 0.1;
    controls.zoomToCursor = true; // one goes to what one points at

    let frame = 0;
    let dirty = 2;
    let moved = true; // the shadows are drawn again only when a part has moved
    let refit = () => {};
    const draw = () => { dirty = 2; };
    controls.addEventListener("change", draw);
    const wires = new THREE.Group();
    const shade = new THREE.Group(); // the shadows of the parts on their board, for the drawn look
    const metal = new THREE.Group(); // the copper of the wire that was asked for
    const knife = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 1e6);
    const lines = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    lines.setAttribute("class", "bd-tag-lines");
    el.insertBefore(lines, tags);
    const marks = document.createElementNS("http://www.w3.org/2000/svg", "svg"); // what was measured, drawn over it
    marks.setAttribute("class", "bd-marks");
    el.appendChild(marks);
    let mark = () => {};
    const place = () => { // the figures stand at the edge of the picture, each with a thin line to its lead; never on the thing itself
      const { clientWidth: w, clientHeight: h } = el;
      const small = w < 640; // a phone: the figures stand in a row over the picture, told apart by the colour of their lead
      el.parentElement.toggleAttribute("data-narrow", small);
      if (small) { lines.innerHTML = ""; for (const t of tags.children) { t.style.top = ""; t.hidden = false; } return; }
      const spot = (v) => { const p = v.clone().project(camera); return [((p.x + 1) / 2) * w, ((1 - p.y) / 2) * h]; };
      const shown = [];
      for (const t of tags.children) { // what the knife has taken away is no longer spoken of
        const ends = t.where.map((v) => v.clone().applyMatrix4(wires.matrixWorld)).filter((v) => knife.distanceToPoint(v) >= 0).map(spot);
        t.hidden = !ends.length;
        if (ends.length) shown.push({ t, ends });
      }
      let paths = "";
      const lineTo = (t, x, y, [ex, ey]) => { paths += `<path class="bd-tag-line" data-kind="${t.dataset.kind}" d="M${x.toFixed(1)} ${y.toFixed(1)} L${ex.toFixed(1)} ${ey.toFixed(1)}"/><circle data-kind="${t.dataset.kind}" cx="${ex.toFixed(1)}" cy="${ey.toFixed(1)}" r="3.2"/>`; };
      const keep = el.closest(".ide-bay") ? 112 : 0; // the ways to look at it stand at the right edge there
      tags.style.width = `calc(100% - ${keep}px)`;
      const row = w < WIDE; // too narrow for figures at both sides: they stand in one row over the thing, which then keeps the width
      tags.toggleAttribute("data-row", row);
      if (row) {
        const most = Math.floor((w - keep - 24 - 10 * (shown.length - 1)) / Math.max(1, shown.length)); // together never wider than the picture
        for (const x of shown) { x.t.style.top = ""; x.t.style.maxWidth = `${Math.min(200, most)}px`; x.near = x.ends.reduce((m, e) => (e[1] < m[1] ? e : m)); x.wide = x.t.offsetWidth; }
        shown.sort((p, q) => p.near[0] - q.near[0]);
        const gap = 10;
        shown.forEach((x, i) => { x.x = Math.max(i ? shown[i - 1].x + shown[i - 1].wide + gap : 12, x.near[0] - x.wide / 2); });
        for (let i = shown.length - 1; i >= 0; i -= 1) shown[i].x = Math.max(12, Math.min(shown[i].x, (i < shown.length - 1 ? shown[i + 1].x - gap : w - keep - 12) - shown[i].wide));
        for (const { t, x, wide, near } of shown) { t.style.left = `${x.toFixed(1)}px`; lineTo(t, Math.max(x + 8, Math.min(x + wide - 8, near[0])), 12 + t.offsetHeight, near); }
        lines.innerHTML = paths;
        return;
      }
      for (const x of shown) x.mid = x.ends.reduce((m, e) => m + e[0], 0) / x.ends.length;
      shown.sort((p, q) => p.mid - q.mid);
      const half = Math.ceil(shown.length / 2);
      for (const [side, list] of [["left", shown.slice(0, half)], ["right", shown.slice(half)]]) {
        for (const x of list) x.near = x.ends.reduce((m, e) => ((side === "left" ? e[0] < m[0] : e[0] > m[0]) ? e : m));
        list.sort((p, q) => p.near[1] - q.near[1]);
        for (const x of list) x.high = x.t.offsetHeight;
        const apart = (i) => (list[i].high + list[i - 1].high) / 2 + 10;
        list.forEach((x, i) => { x.y = Math.max(34, Math.min(h - 90, x.near[1])); if (i) x.y = Math.max(x.y, list[i - 1].y + apart(i)); });
        for (let i = list.length - 1, low = h - 90; i >= 0; i -= 1) { list[i].y = Math.min(list[i].y, low); if (i) low = list[i].y - apart(i); }
        for (const { t, near, y } of list) {
          t.dataset.side = side; t.style.left = ""; t.style.maxWidth = ""; t.style.top = `${y.toFixed(1)}px`;
          const x = side === "left" ? 14 + t.offsetWidth : w - keep - 14 - t.offsetWidth;
          lineTo(t, x, y, near);
        }
      }
      lines.innerHTML = paths;
    };
    const pulses = [];
    const calm = stage.slow || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    let gathered = false; let rested = 0; let flowUntil = 0; let again = 0; // at rest the picture is gathered
    let late = 0; let before = 0; // pictures in a row that came too slowly
    let last = 0;
    const tick = (now = 0) => {
      frame = requestAnimationFrame(tick);
      if (!el.clientWidth) return; // a table lies over it: nothing is drawn that nobody sees
      controls.update();
      const flows = pulses.length > 0 && !calm && now < flowUntil && !document.hidden; // the current is seen to flow for a while; then the picture comes to rest
      if (flows && now - last > 33) { last = now; for (const p of pulses) p.uniforms.now.value = now / 1000; dirty = Math.max(dirty, 1); }
      if (dirty > 0) {
        dirty -= 1;
        gathered = false;
        late = before && now - before > 40 && now - before < 2000 ? late + 1 : 0;
        before = now;
        if (late > 10) { stage.lighten(); late = 0; }
        rested = now;
        if (moved) { moved = false; stage.shadows([grid, wires]); }
        stage.render();
        if (tags.childElementCount) place();
        mark();
      } else { before = 0; if (!flows && !document.hidden && !gathered && now - rested > 150 && now > again) { const from = performance.now(); gathered = stage.gather(); if (stage.slow) again = performance.now() + Math.max(60, performance.now() - from); } }
    };
    let seenAt = 0;
    const resize = () => {
      const { clientWidth: w, clientHeight: h } = el;
      if (!w || !h) return;
      const grown = seenAt && Math.abs(w / seenAt - 1) > 0.12;
      seenAt = w;
      stage.resize(w, h);
      if (grown) refit(); // given more or less room, the thing fills it again
      draw();
    };
    const seen = new ResizeObserver(resize);
    seen.observe(el);
    resize();
    tick();

    let ruler = false; let ends = []; let near = null; let sizing = null; let names_ = null; let touch = null; // the ruler in hand, its two ends, the point under the finger; whose sizes are shown
    const pieces = [];
    const holder = new THREE.Group();
    scene.add(holder);
    stage.cutBy(knife);
    let lit = null;
    let kept = new Set(); // what the list has chosen stays lit
    const light = (unit) => {
      if (unit === lit) return;
      lit = unit; stage.ink?.hover(unit);
      for (const p of pieces) { const on = (unit && p.unit === unit) || kept.has(p.unit); const m = p.mesh.material; if (m.emissive && !m.emissiveMap) m.emissive.set(on ? theme.accent : 0x000000).multiplyScalar(on ? (kept.has(p.unit) ? 0.3 : 0.1) : 0); }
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
        pieces.push({ mesh, unit: mesh.userData.part, look: mesh.material, hull: hull(mesh.geometry), home: mesh.position.clone(), turned: mesh.quaternion.clone(), size: mesh.scale.clone(), box: new THREE.Box3().setFromObject(mesh) });
      }
      // a part without a published shape stands there as a plain block of its own size, or it would seem to be missing
      const flat0 = pieces.filter((p) => /_PCB(?:_\d+)?$/i.test(p.mesh.name)); const plate0 = new THREE.Box3(); for (const p of flat0) plate0.union(p.box);
      if (!zUp && flat0.length && boards.current) {
        const got = await boards.current().catch(() => null); if (ctrl.signal.aborted) return;
        const known = new Set(pieces.map((p) => p.unit));
        for (const b of blocksOf(got).filter((x) => !known.has(x.ref))) {
          const [w, d, h] = [(b.box[2] - b.box[0]) / 1000, (b.box[3] - b.box[1]) / 1000, b.high / 1000];
          const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), cuttable(new THREE.MeshStandardMaterial({ color: 0x9a9d9b, roughness: 0.8, metalness: 0 })));
          mesh.position.set((b.box[0] + b.box[2]) / 2000, b.under ? plate0.min.y - h / 2 : plate0.max.y + h / 2, (b.box[1] + b.box[3]) / 2000);
          mesh.material.clippingPlanes = [knife]; mesh.castShadow = mesh.receiveShadow = true; mesh.name = b.ref; mesh.userData.part = b.ref; mesh.userData.block = true;
          model.add(mesh); mesh.updateMatrixWorld(true);
          pieces.push({ mesh, unit: b.ref, look: mesh.material, hull: hull(mesh.geometry), home: mesh.position.clone(), turned: mesh.quaternion.clone(), size: mesh.scale.clone(), box: new THREE.Box3().setFromObject(mesh) });
        }
      }
      stage.ink?.bodies(pieces); stage.ink?.leads([shade, wires, metal]); stage.ink?.cutBy(knife);
      const boxes = new Map();
      for (const p of pieces) boxes.set(p.unit, (boxes.get(p.unit) ?? new THREE.Box3()).union(p.box));
      const units = [...boxes].map(([key, b]) => ({ key, name: key, box: { min: b.min.toArray(), max: b.max.toArray() }, ...(({ layer = null, axis = null, cover = null } = {}) => ({ layer, axis, cover }))(facts.get(key)) }));
      const moves = pullApart(units, span);
      const covers = zUp || facts.size ? coversOf(units, span) : new Set(); // a bare circuit board has nothing over it
      for (const p of pieces) {
        const world = p.mesh.parent.getWorldQuaternion(new THREE.Quaternion()).invert();
        p.away = new THREE.Vector3(...moves.get(p.unit)).applyQuaternion(world).divide(p.mesh.parent.getWorldScale(new THREE.Vector3()));
        p.under = p.mesh.parent.matrixWorld.clone(); // a packed file hangs a body's pieces below a parent of its own size
      }
      holder.add(model, shade, wires, metal);
      holder.scale.setScalar(7 / span);
      holder.position.copy(centre).multiplyScalar(-7 / span);
      const ground = (y) => { grid.position.y = y; stage.floorAt(y); };
      ground((box.min.y - centre.y) * (7 / span) - 0.01);
      grid.visible = !painted;
      const looking = new THREE.Vector3(...(painted ? [-0.5, 0.62, 1] : [0.52, 0.42, 0.74])).normalize(); // a finished thing starts where its picture was taken
      const tall = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
      // a thing with a hinge may say how it lies so that one can look into it: {turn: {units: ending of their names, at, dir, deg}, over: turned onto its face}
      const lies = gltf.parser.json.asset?.extras?.inside ?? null;
      let laid = 0;
      const reach = () => { holder.updateMatrixWorld(true); return pieces.filter((p) => p.mesh.visible).flatMap((p) => p.hull.map((v) => v.clone().applyMatrix4(p.mesh.matrixWorld))); };
      const whole = () => new THREE.Box3().setFromPoints(reach());
      /** The whole of it fills most of the picture, whatever its shape and the shape of the window, seen from ``from``. */
      const fit = (from, points = reach()) => {
        const [w, h] = [el.clientWidth, el.clientHeight];
        const beside = laid > 0 && w >= WIDE ? 1 - 400 / w : sizing ? 0.66 : 0.88; // the figures of the leads stand beside it,
        const [over, under] = laid > 0 && w < WIDE ? w < 640 ? [76, 72] : [84, 58] : sizing ? [h * 0.1, h * 0.2] : [h * 0.07, Math.min(66, h * 0.16)]; // or over it; the controls stand under it
        const right = new THREE.Vector3(0, 1, 0).cross(from).normalize();
        const up = from.clone().cross(right);
        const room = camera.aspect * (camera.view?.enabled ? 1 - (2 * Math.abs(camera.view.offsetX)) / camera.view.fullWidth : 1);
        const target = new THREE.Box3().setFromPoints(points).getCenter(new THREE.Vector3());
        let far = 10;
        for (let turn = 0; turn < 7; turn += 1) { // what stands nearer looks larger: the middle of the picture is found in a few steps
          let [l, r, b, t, need] = [Infinity, -Infinity, Infinity, -Infinity, 0];
          for (const q of points) {
            const p = q.clone().sub(target); const deep = p.dot(from); const [x, y] = [p.dot(right), p.dot(up)];
            const d = Math.max(0.1, far - deep);
            l = Math.min(l, x / d); r = Math.max(r, x / d); b = Math.min(b, y / d); t = Math.max(t, y / d);
          }
          target.addScaledVector(right, ((l + r) / 2) * far).addScaledVector(up, ((b + t) / 2) * far);
          for (const q of points) { const p = q.clone().sub(target); need = Math.max(need, p.dot(from) + Math.max(Math.abs(p.dot(up)) / (tall * (1 - (over + under) / h)), Math.abs(p.dot(right)) / (tall * room * beside))); }
          far = need;
        }
        target.addScaledVector(up, ((over - under) / h) * tall * far);
        controls.target.copy(target);
        camera.position.copy(from).multiplyScalar(far).add(target);
        draw();
      };
      const home = () => fit(looking);
      refit = () => fit(camera.position.clone().sub(controls.target).normalize());
      { const { x, y, z } = whole().getSize(new THREE.Vector3()); stage.lamp(y / Math.max(x, z)); }
      home();
      controls.minDistance = 0.25;
      controls.maxDistance = 80;
      let open = false;
      let looked = new Set(); // the bodies of the part a person has chosen
      let hung = null; // the leads as they were given
      const outmost = Math.min(...[...covers].map((u) => facts.get(u)?.layer ?? 0)); // the covers over the covers are glass to be seen, those under them only edges
      const inner = (unit) => (facts.get(unit)?.layer ?? 0) > outmost;
      const wear = () => { for (const p of pieces) { const clear = open && covers.has(p.unit); if (clear && !p.glass) { p.glass = inner(p.unit) ? glassOf(0.001, 0.2) : glassOf(0.02, 0.4); p.glass.clippingPlanes = [knife]; p.thin = p.glass.userData.body.value;
        if (!inner(p.unit)) { p.rim = new THREE.LineSegments(new THREE.EdgesGeometry(p.mesh.geometry, 40), new THREE.LineBasicMaterial({ color: 0x74808e, transparent: true, opacity: 0.4, depthWrite: false, clippingPlanes: [knife] })); p.rim.raycast = () => {}; p.rim.renderOrder = 4; p.mesh.add(p.rim); } }
        if (p.rim) p.rim.visible = clear; p.clear = clear; p.wears = clear ? p.glass : p.look; p.mesh.material = p.wears; p.mesh.castShadow = p.mesh.receiveShadow = !clear; /* with soft shadows whatever receives one also casts one */ p.mesh.renderOrder = clear ? 3 : 0; } moved = true; draw(); };
      const about = (point, dir, deg) => new THREE.Matrix4().makeTranslation(...point).multiply(new THREE.Matrix4().makeRotationAxis(new THREE.Vector3(...dir).normalize(), THREE.MathUtils.degToRad(deg))).multiply(new THREE.Matrix4().makeTranslation(...point.map((v) => -v)));
      const turns = (unit) => Boolean(lies?.turn && unit && (unit.endsWith(lies.turn.units) || lies.turn.also?.includes(unit)));
      const bends = new Set(pieces.filter((p) => turns(p.unit)));
      const only = new Set(pieces.filter((p) => facts.get(p.unit)?.when === "open")); // what lies otherwise as soon as the thing is shut: wires over the edge of an opened lid
      const around = new Set(pieces.filter((p) => facts.get(p.unit)?.around)); // what stands beside it
      let away = new Set(); // the bodies a person has put out of sight
      // a circuit board: its edge is dark as it is, and every part throws its shadow on it, or small parts seem to lie flat
      const plate = pieces.filter((p) => /_PCB(?:_\d+)?$/i.test(p.mesh.name)); const slab = new THREE.Box3(); for (const p of plate) slab.union(p.box);
      let drawn_ = false; let pulled_ = 0; let shadows = [];
      if (!zUp && plate.length) {
        stage.ink?.small(true);
        for (const p of plate) p.look.color.set(0x4c5a48);
        const top = slab.max.y + span * 0.0011; const [kx, kz] = [-0.95, -0.55]; // the lamp stands behind on the left; a shadow is about as long as the part is high
        const flat_ = new THREE.Matrix4().set(1, -kx, 0, kx * top, 0, 0, 0, top, 0, -kz, 1, kz * top, 0, 0, 0, 1);
        holder.updateMatrixWorld(true);
        const side = (n, at) => new THREE.Plane().setFromNormalAndCoplanarPoint(new THREE.Vector3(...n), new THREE.Vector3(...at).applyMatrix4(holder.matrixWorld));
        const within = [side([1, 0, 0], slab.min.toArray()), side([0, 0, 1], slab.min.toArray()), side([-1, 0, 0], slab.max.toArray()), side([0, 0, -1], slab.max.toArray()), knife]; // no shadow beside the board
        const dark = new THREE.MeshBasicMaterial({ color: 0x0c1512, transparent: true, opacity: 0.38, depthWrite: false, side: THREE.DoubleSide, toneMapped: false, clippingPlanes: within, stencilWrite: true, stencilRef: 4, stencilFunc: THREE.NotEqualStencilFunc, stencilZPass: THREE.ReplaceStencilOp });
        shadows = pieces.filter((p) => !plate.includes(p) && p.box.max.y > slab.max.y + 0.0002 && !/^(?:board_|=>)/.test(p.unit) && !/board_(?:pad|copper|via|silkscreen|soldermask)/.test(p.mesh.name)).map((p) => { const m = new THREE.Mesh(p.mesh.geometry, dark); m.matrixAutoUpdate = false; m.renderOrder = 5; m.raycast = () => {}; m.of = p; shade.add(m); return m; });
        shade.lie = () => { for (const m of shadows) { m.of.mesh.updateMatrix(); m.matrix.copy(flat_).multiply(m.of.under).multiply(m.of.mesh.matrix); m.matrixWorldNeedsUpdate = true; m.visible = m.of.mesh.visible; } };
      }
      const cast = () => { shade.visible = drawn_ && pulled_ < 0.02; if (shade.visible) shade.lie?.(); };
      const veil = () => { for (const p of pieces) p.mesh.visible = !away.has(p.unit) && (!only.has(p) || laid > 0.97); };
      veil();
      const put = (k) => {
        const bend = laid && lies?.turn ? about(lies.turn.at, lies.turn.dir, laid > 0 ? lies.turn.deg * laid : -laid * (lies.turn.shut ?? 0)) : null;
        for (const p of pieces) {
          p.mesh.position.copy(p.home).addScaledVector(p.away, k); p.mesh.quaternion.copy(p.turned); p.mesh.scale.copy(p.size);
          if (bend && bends.has(p)) { p.mesh.updateMatrix(); p.mesh.matrix.premultiply(p.under).premultiply(bend).premultiply(p.under.clone().invert()).decompose(p.mesh.position, p.mesh.quaternion, p.mesh.scale); }
        }
        holder.rotation.x = lies?.over ? Math.PI * Math.max(0, laid) : 0;
        veil();
        pulled_ = k; cast();
        wires.userData.bend = bend;
        ground(whole().min.y - 0.01); // the floor goes down with the lowest part
        moved = true;
      };
      /** The middle of a body on the side that looks up when the thing lies open. */
      const contactOf = (u) => {
        const points = pieces.filter((p) => p.unit === u.key).flatMap((p) => p.hull.map((v) => v.clone().applyMatrix4(new THREE.Matrix4().compose(p.home, p.turned, p.size)).applyMatrix4(p.under)));
        const mid = points.reduce((m, v) => m.add(v), new THREE.Vector3()).divideScalar(points.length);
        const up = new THREE.Vector3(...(u.axis ?? [0, 1, 0]));
        return mid.addScaledVector(up, Math.max(...points.map((v) => v.dot(up))) - mid.dot(up)).toArray();
      };
      api.current = { apart: (k) => { put(k); for (const p of pieces) if (p.glass) p.glass.userData.body.value = p.thin + (inner(p.unit) ? 0 : 0.045 * Math.min(1, k / PULLED)); refit(); }, reset: () => (laid > 0.5 ? fit(new THREE.Vector3(...(lies.from ?? looking.toArray())).normalize()) : home()), covers: covers.size,
        lies: Boolean(lies), shuts: Boolean(lies?.turn?.shut), lay: (k, apart_) => { laid = k; put(apart_); const t = Math.max(0, k); fit(looking.clone().lerp(lies?.from ? new THREE.Vector3(...lies.from).normalize() : looking, t).normalize()); },
        inside: (on) => { open = on; const k = lit; wear(); lit = undefined; light(k ?? null); },
        drawn: (on) => { stage.asDrawing(on); drawn_ = on; cast(); moved = true; draw(); },
        hide: (units, look) => { away = units; veil(); cast(); ground(whole().min.y - 0.01); moved = true; if (look) refit(); draw(); },
        zoom: (units) => { const points = pieces.filter((p) => units.has(p.unit) && p.mesh.visible).flatMap((p) => p.hull.map((v) => v.clone().applyMatrix4(p.mesh.matrixWorld))); if (points.length) fit(camera.position.clone().sub(controls.target).normalize(), points); },
        view: (name) => (VIEWS[name] ? fit(new THREE.Vector3(...VIEWS[name]).normalize()) : fit(laid > 0.5 && lies?.from ? new THREE.Vector3(...lies.from).normalize() : looking)),
        ruler: (on) => { ruler = on; ends = []; near = null; finds.current(null); renderer.domElement.style.cursor = on ? "crosshair" : ""; draw(); },
        sizes: (units) => { const was = Boolean(sizing); sizing = units; if (was !== Boolean(units)) refit(); draw(); }, // null: none; an empty set: of the whole; else of these bodies
        shot: (name) => { // the picture as it stands, with what was measured in it
          stage.render(); const gl = renderer.domElement; const sheet = document.createElement("canvas"); sheet.width = gl.width; sheet.height = gl.height;
          const pen = sheet.getContext("2d"); pen.fillStyle = `#${theme.paper.getHexString()}`; pen.fillRect(0, 0, gl.width, gl.height); pen.drawImage(gl, 0, 0);
          const save = () => sheet.toBlob((b) => { const a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = `${name}.png`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); });
          const over = marks.cloneNode(true); over.setAttribute("xmlns", "http://www.w3.org/2000/svg"); over.setAttribute("width", el.clientWidth); over.setAttribute("height", el.clientHeight);
          const img = new Image(); img.onload = () => { pen.drawImage(img, 0, 0, gl.width, gl.height); save(); }; img.onerror = save; img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(over))}`;
        },
        cut: (how) => { // a share of it, from the far end of its longest side; or {axis, k, flip}
          const b = whole(); const size = b.getSize(new THREE.Vector3()); const { k, ...way } = typeof how === "object" ? how : { k: how, axis: size.x >= size.z ? "x" : "z" };
          knife.copy(planeOf(b, { ...way, k }));
          for (const p of pieces) { const on = k > 0; if (p.look.defines?.HS_CUT !== (on ? "" : undefined)) { p.look.defines = { ...p.look.defines }; if (on) p.look.defines.HS_CUT = ""; else delete p.look.defines.HS_CUT; p.sides ??= p.look.side; p.look.side = on ? THREE.DoubleSide : p.sides; p.look.needsUpdate = true; } }
          moved = true; draw();
        },
        names: (list) => { names_ = list; draw(); }, // [{units, text, main}]
        /** {tracks: [{layer, width, points}], vias: [{at, size}], kind}, in the board's millimetres: laid over the board where that copper runs. */
        copper: (it) => {
          metal.traverse((o) => { o.geometry?.dispose?.(); o.material?.dispose?.(); }); metal.clear();
          if (it && !slab.isEmpty()) {
            const lift = span * 0.0012; const colour = { power: 0xd97a00, ground: 0x4d6a86, signal: 0x1f5fd6 }[it.kind] ?? 0x1f5fd6;
            for (const [on, y, sees] of [[(l) => l !== "F.Cu", slab.min.y - lift, false], [(l) => l === "F.Cu", slab.max.y + lift, true]]) {
              const at = []; const quad = (a, b, w) => { const [dx, dz] = [b[0] - a[0], b[1] - a[1]]; const long = Math.hypot(dx, dz) || 1; const [u, v] = [(-dz / long) * w, (dx / long) * w]; const p = [[a[0] + u, a[1] + v], [a[0] - u, a[1] - v], [b[0] - u, b[1] - v], [b[0] + u, b[1] + v]]; for (const i of [0, 1, 2, 0, 2, 3]) at.push(p[i][0] / 1000, y, p[i][1] / 1000); };
              const disc = (c, r) => { for (let k = 0; k < 14; k += 1) { const [a, b] = [(k / 14) * 2 * Math.PI, ((k + 1) / 14) * 2 * Math.PI]; at.push(c[0] / 1000, y, c[1] / 1000, (c[0] + r * Math.cos(a)) / 1000, y, (c[1] + r * Math.sin(a)) / 1000, (c[0] + r * Math.cos(b)) / 1000, y, (c[1] + r * Math.sin(b)) / 1000); } };
              for (const t of it.tracks.filter((x) => on(x.layer))) { const w = Math.max(t.width, 0.3) / 2; t.points.slice(1).forEach((p, i) => quad(t.points[i], p, w)); for (const p of t.points) disc(p, w); }
              if (sees) for (const v of it.vias) disc(v.at, v.size / 2 + 0.1);
              if (!at.length) continue;
              const shape = new THREE.BufferGeometry(); shape.setAttribute("position", new THREE.Float32BufferAttribute(at, 3));
              const m = new THREE.Mesh(shape, new THREE.MeshBasicMaterial({ color: colour, side: THREE.DoubleSide, transparent: !sees, opacity: sees ? 1 : 0.38, depthTest: sees, depthWrite: sees, toneMapped: false })); m.renderOrder = sees ? 7 : 6; m.raycast = () => {};
              metal.add(m);
            }
          }
          draw();
        },
        /** [{key, units: [a, b], via, kind, state, flows, label, name}]: along the cable the model has for it, else over the top of what lies between. */
        leads: (list) => {
          wires.traverse((o) => { o.geometry?.dispose?.(); o.material?.dispose?.(); }); wires.clear(); tags.replaceChildren(); lines.innerHTML = ""; pulses.length = 0;
          stage.dim(list?.length > 0);
          const usual = span * 0.0072;
          const said = new Map(); // two phones say the same thing once
          const overTop = (a, b, l) => { // in the place where it lies now, not where the file has it
            const [p, q] = [a, b].map((u) => bentBy(new THREE.Vector3(...contactOf(u)), u.key).toArray());
            const up = bentBy(new THREE.Vector3(...(a.axis ?? [0, 1, 0])), a.key, true).toArray();
            return arch(p, q, up, span * (l.kind === "radio" ? 0.13 : 0.035)).map((v) => new THREE.Vector3(...v));
          };
          const bentBy = (p, u, way) => { const m = wires.userData.bend; if (!m || !turns(u)) return p; return way ? p.transformDirection(m) : p.applyMatrix4(m); };
          const first = (l) => (l.state === "refused" ? 0 : l.kind === "radio" ? 1 : l.kind === "power" ? 2 : l.kind === "charge" ? 3 : l.state === "not_known" ? 4 : 5);
          hung = list;
          const touches = (l) => [...l.units, l.via].some((u) => looked.has(u));
          const asked = (list ?? []).filter(touches); // of a chosen part its own leads are shown, else those that carry the thing
          for (const l of (asked.length ? asked : (list ?? []).filter((x) => x.label && !x.quiet)).sort((p, q) => first(p) - first(q))) {
            const run = (l.via && facts.get(l.via)?.runs?.find((r) => !l.run || r.is === l.run)) || null;
            const [a, b] = l.units.map((u) => units.find((x) => x.key === u));
            const bent = (p, u) => (wires.userData.bend && turns(u) ? p.applyMatrix4(wires.userData.bend) : p);
            const line = run ? run.at.map((p) => bent(new THREE.Vector3(...p), l.via)) : a && b ? overTop(a, b, l) : null;
            if (!line) continue;
            const curve = new THREE.CatmullRomCurve3(line, false, "centripetal");
            const colour = new THREE.Color(l.state === "refused" ? LEAD.refused : l.kind === "radio" ? LEAD.radio : l.state === "not_known" ? LEAD.unknown : LEAD[l.kind] ?? LEAD.unknown);
            const long = curve.getLength() / span;
            const make = (alpha, test) => new THREE.ShaderMaterial({ transparent: alpha < 1, depthTest: test, depthWrite: test, clipping: true, clippingPlanes: [knife],
              uniforms: { colour: { value: colour }, now: { value: 0 }, alpha: { value: alpha }, beats: { value: Math.max(2, Math.round(long * 9)) }, flows: { value: l.flows ? 1 : 0 } },
              vertexShader: "varying vec2 vAt; varying vec3 vN; varying vec3 vP;\n#include <clipping_planes_pars_vertex>\nvoid main() { vAt = uv; vN = normalize(normalMatrix * normal);\n#include <begin_vertex>\n#include <project_vertex>\nvP = -mvPosition.xyz;\n#include <clipping_planes_vertex>\n}",
              fragmentShader: "uniform vec3 colour; uniform float now, alpha, beats, flows; varying vec2 vAt; varying vec3 vN; varying vec3 vP;\n#include <clipping_planes_pars_fragment>\nvoid main() {\n#include <clipping_planes_fragment>\nfloat lit = 0.62 + 0.38 * abs(dot(normalize(vN), normalize(vP))); float beat = flows * smoothstep(0.72, 1.0, 1.0 - abs(fract(vAt.x * beats - now * 0.9) - 0.5) * 2.0); vec3 c = colour * lit * (1.05 + 0.35 * flows * beat); c = mix(c, vec3(1.35), beat * 0.6); gl_FragColor = vec4(c, alpha); }" });
            const body = make(1, true);
            const ghost = make(0.62, false);
            const add = (shape) => { const m = new THREE.Mesh(shape, body); const s = new THREE.Mesh(shape, ghost); s.renderOrder = 8; m.renderOrder = 7; m.raycast = s.raycast = () => {}; wires.add(m, s); };
            const thick = run?.d ? Math.min(usual, (run.d / 1000) * 1.7) : usual; // a drawn wire glows a little thicker than it is
            const dashed = l.state === "not_known";
            const dashes = dashed ? Math.max(6, Math.round(curve.getLength() / (thick * 5.5))) : 1;
            const wide = dashed ? thick * 0.62 : thick;
            if (!dashed) add(new THREE.TubeGeometry(curve, 160, wide / 2, 14));
            else { const all = curve.getSpacedPoints(dashes * 6); for (let i = 0; i < dashes; i += 1) add(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(all.slice(i * 6, i * 6 + 4)), 6, wide / 2, 10)); }
            for (const e of [line[0], line.at(-1)]) { const dot = new THREE.SphereGeometry(wide * 0.95, 20, 14); dot.translate(e.x, e.y, e.z); add(dot); }
            if (l.flows) { pulses.push(body, ghost); flowUntil = performance.now() + 3500; }
            if (!l.label) continue;
            const kind = l.state === "refused" ? "refused" : l.kind === "radio" ? "radio" : dashed ? "unknown" : l.kind;
            const same = `${kind} ${l.label} ${l.name}`;
            const where = curve.getSpacedPoints(12).slice(1, -1); // the line goes to whichever of these lies nearest to its figure
            if (said.has(same)) { said.get(same).where.push(...where); continue; }
            if (said.size >= MOST_TAGS) continue; // four at most stand there; the others are told by a click on their part
            const t = document.createElement("div"); t.className = "bd-tag"; t.dataset.kind = kind; t.where = where;
            const figure = document.createElement("strong"); figure.textContent = l.label; t.append(figure);
            if (l.name) { const what = document.createElement("small"); what.textContent = l.name; t.append(what); }
            tags.append(t); said.set(same, t);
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
          p.ink = { chosen: edge && edge === theme.accent, bad: edge && edge === theme.failed };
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
        const now = how?.chosen ?? new Set();
        const same = now.size === looked.size && [...now].every((u) => looked.has(u));
        looked = now;
        if (!same && hung?.length) api.current?.leads(hung);
      }, light: (keys) => { kept = new Set(keys); lit = undefined; light(null); }, room: (px) => {
        const { clientWidth: w, clientHeight: h } = el;
        if (px) camera.setViewOffset(w, h, -px / 2, 0, w, h); else camera.clearViewOffset();
        refit();
      } };
      // the ruler and the sizes: reckoned in the file's own metres as the thing lies now, however far its parts are pulled away
      const restOf = (p) => { const m = new THREE.Matrix4().compose(p.home, p.turned, p.size).premultiply(p.under); const bend = wires.userData.bend; return bend && bends.has(p) ? m.premultiply(bend) : m; };
      const metres = stepOf(span);
      const flat = (v) => { const p = v.clone().project(camera); return [((p.x + 1) / 2) * el.clientWidth, ((1 - p.y) / 2) * el.clientHeight]; };
      const told_ = (x, y, text, way) => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${way}" dominant-baseline="middle" font-family="IBM Plex Sans, system-ui, sans-serif" font-size="13" font-weight="600" fill="#15171a" stroke="#fefefb" stroke-width="5" stroke-linejoin="round" paint-order="stroke">${plainText(text)}</text>`;
      const line = ([x1, y1], [x2, y2], colour) => { const long = Math.hypot(x2 - x1, y2 - y1) || 1; const [u, w] = [((y2 - y1) / long) * 5, (-(x2 - x1) / long) * 5]; const bar = (x, y) => `M${(x - u).toFixed(1)} ${(y - w).toFixed(1)}L${(x + u).toFixed(1)} ${(y + w).toFixed(1)}`; return `<path d="M${x1.toFixed(1)} ${y1.toFixed(1)}L${x2.toFixed(1)} ${y2.toFixed(1)}${bar(x1, y1)}${bar(x2, y2)}" fill="none" stroke="${colour}" stroke-width="1.6"/>`; };
      mark = () => {
        let out = "";
        if (sizing) {
          const these = pieces.filter((p) => p.mesh.visible && (!sizing.size || sizing.has(p.unit)));
          if (these.length) {
            const real = new THREE.Box3().setFromPoints(these.flatMap((p) => { const m = restOf(p); return p.hull.map((v) => v.clone().applyMatrix4(m)); }));
            const drawn_ = new THREE.Box3().setFromPoints(these.flatMap((p) => p.hull.map((v) => v.clone().applyMatrix4(p.mesh.matrixWorld))));
            for (const [way, a, b] of edgesOf(drawn_, camera.position)) { const [p, q] = [flat(a), flat(b)]; if (Math.hypot(p[0] - q[0], p[1] - q[1]) < 14) continue; const mid = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]; const heart = flat(drawn_.getCenter(new THREE.Vector3())); const right = mid[0] >= heart[0];
              out += line(p, q, "#15171a") + (way === "y" ? told_(mid[0] + (right ? 10 : -10), mid[1], said((real.max.y - real.min.y) * metres), right ? "start" : "end") : told_(mid[0] + (right ? 8 : -8), mid[1] + 14, said((real.max[way] - real.min[way]) * metres), right ? "start" : "end")); }
          }
        }
        for (const l of names_ ?? []) { // the reference beside a part that may lie hidden behind another
          const these = pieces.filter((p) => p.mesh.visible && l.units.includes(p.unit)); if (!these.length) continue;
          const [x, y] = flat(new THREE.Box3().setFromPoints(these.flatMap((p) => p.hull.map((v) => v.clone().applyMatrix4(p.mesh.matrixWorld)))).getCenter(new THREE.Vector3()));
          if (l.main) out += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="13" fill="none" stroke="#fefefb" stroke-width="5"/><circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="13" fill="none" stroke="#15171a" stroke-width="2"/><path d="M${(x + 10).toFixed(1)} ${(y - 10).toFixed(1)}l16 -16" stroke="#15171a" stroke-width="2"/>`;
          out += l.main ? told_(x + 30, y - 30, l.text, "start") : told_(x, y, l.text, "middle").replace('font-size="13"', 'font-size="11.5"');
        }
        if (ruler) {
          const places = ends.map((e) => flat(e.p.mesh.localToWorld(e.v.clone())));
          if (places.length === 2) { out += line(places[0], places[1], "#b8232b"); out += told_((places[0][0] + places[1][0]) / 2, (places[0][1] + places[1][1]) / 2 - 14, said(measured().whole), "middle"); }
          for (const [x, y] of places) out += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4" fill="#ffcf33" stroke="#15171a" stroke-width="1.5"/>`;
          if (near) { const [x, y] = flat(near.p.mesh.localToWorld(near.v.clone())); out += near.corner ? `<rect x="${(x - 5).toFixed(1)}" y="${(y - 5).toFixed(1)}" width="10" height="10" fill="none" stroke="#b8232b" stroke-width="2"/>` : `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4" fill="none" stroke="#b8232b" stroke-width="2"/>`; }
        }
        if (marks.innerHTML !== out) marks.innerHTML = out;
      };
      const measured = () => between(...ends.map((e) => e.v.clone().applyMatrix4(restOf(e.p))), metres);
      touch = (hit, finger, press_) => { // a point under the finger; a corner near it is meant
        const p = hit && pieces.find((x) => x.mesh === hit.object);
        if (!p) { near = null; draw(); return; }
        const corners = [hit.face.a, hit.face.b, hit.face.c].map((i) => p.mesh.getVertexPosition(i, new THREE.Vector3()));
        const i = cornerNear(corners.map((v) => flat(p.mesh.localToWorld(v.clone()))), finger);
        near = { p, v: i == null ? p.mesh.worldToLocal(hit.point.clone()) : corners[i], corner: i != null };
        if (press_) { ends = ends.length === 2 ? [near] : [...ends, near]; finds.current(ends.length === 2 ? measured() : {}); }
        draw();
      };
      const list = partList(units);
      setNames(list);
      const count = units.length;
      setParts(count);
      told.current?.(count, covers.size, facts.size > 0);
      const skin = ({ min, max }) => { const [x, y, z] = [0, 1, 2].map((i) => max[i] - min[i]); return 2 * (x * y + y * z + z * x); };
      tells.current?.(units.map((u) => u.key), Object.fromEntries(units.map((u) => [u.key, skin(u.box)])), Object.fromEntries(facts)); // how much of the picture each is, roughly, and what the model says of it
      if (lies?.turn?.shut && !calm) api.current.lay(-1, 0); // it is first seen shut, then opens
      setState("shown");
      draw();
    }).catch((err) => { if (!ctrl.signal.aborted) { setError(err.message); setState("error"); } });

    const ray = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    const at3d = (e, press_) => {
      const r = renderer.domElement.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ndc, camera);
      const reach = ray.intersectObjects(pieces.map((p) => p.mesh), false).filter((x) => knife.distanceToPoint(x.point) >= 0);
      const hit = reach.find((x) => !x.object.material.transparent) ?? reach[0]; // through clear glass the finger means what lies behind it
      if (ruler) { touch?.(hit, [e.clientX - r.left, e.clientY - r.top], press_); setHover(null); return; }
      const unit = hit ? partName(hit.object) : null;
      light(unit);
      setHover(unit ? { name: plainPart(unit), x: Math.min(e.clientX - r.left, r.width - 150), y: e.clientY - r.top } : null);
    };
    const move = (e) => { if (!e.buttons && e.pointerType !== "touch") at3d(e); };
    let down = null;
    const press = (e) => { down = [e.clientX, e.clientY]; };
    const tap = (e) => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) >= 8) return;
      if (ruler) { if (e.button === 0) at3d(e, true); return; }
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
      shade.clear(); scene.traverse((o) => { o.geometry?.dispose?.(); (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m?.dispose?.()); });
      for (const p of pieces) { p.look.dispose(); p.glass?.dispose(); }
      tags.remove(); lines.remove(); marks.remove();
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
    if (!api.current?.lies) return undefined;
    const first = !begun.current; begun.current = true;
    const to = inside || (pulled && !still) ? 1 : 0;
    const from = first && to === 0 && api.current.shuts ? -1 : lain.current; // it opens before the eyes of whoever comes in
    if (from === to) return undefined;
    const lay = (k) => { lain.current = k; api.current?.lay(k, at.current); };
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { lay(to); setLaid(to); return undefined; }
    setLaid(0);
    const began = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const t = Math.min(1, Math.max(0, (now - began) / (from < 0 ? 1500 : 1200)));
      lay(from + (to - from) * (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2));
      if (t < 1) frame = requestAnimationFrame(step); else setLaid(to);
    });
    return () => cancelAnimationFrame(frame);
  }, [inside, pulled && !still, state]);
  useEffect(() => { if (state === "shown" && paint) api.current?.paint({ ...paint, inside }); }, [paint, inside, state]);
  useEffect(() => { if (state === "shown") api.current?.leads(inside && !(apart > 0) && (laid === 1 || !api.current.lies) ? leads : null); }, [leads, inside, state, apart > 0, laid]);
  useEffect(() => { if (state === "shown") api.current?.cut(tool === "cut" ? slice : cut); }, [cut, state, tool, slice]);
  useEffect(() => { if (state === "shown") api.current?.copper(copper); }, [copper, state]);
  useEffect(() => { if (state === "shown") api.current?.names(labels); }, [labels, state]);
  useEffect(() => { if (state === "shown") api.current?.ruler(tool === "measure"); }, [tool, state]);
  const picked = paint?.chosen; // the bodies of the part that is chosen beside it
  useEffect(() => { if (state === "shown") api.current?.sizes(sized ? picked ?? new Set() : null); }, [sized, picked, state]);
  const veiled = (next, look) => { setGone(next); api.current?.hide(next, look); };
  const others = () => new Set(names.flatMap((n) => n.keys).filter((k) => !picked.has(k)));
  const act = { measure: () => setTool((t) => (t === "measure" ? null : "measure")), cut: () => setTool((t) => (t === "cut" ? null : "cut")), sizes: () => setSized((x) => !x), apart: tools?.onApart,
    hide: () => { veiled(new Set([...gone, ...picked])); onPick?.(null); }, only: () => veiled(others(), true), zoom: () => api.current?.zoom(picked), all: () => veiled(new Set(), true), view: (k) => api.current?.view(k), shot: () => api.current?.shot(title) };
  useEffect(() => { if (state === "shown") api.current?.drawn(drawn); }, [drawn, state]);
  const shown = !paint && pulled && state === "shown" && names.length > 1;
  const open = shown && (listed ?? (host.current?.clientWidth ?? 0) > 700);
  useEffect(() => { if (state === "shown") api.current?.room(open && (host.current?.clientWidth ?? 0) > 700 ? 230 : 0); }, [open, state]);
  useEffect(() => { if (state === "shown" && !paint) api.current?.light(shown && chosen ? names.find((n) => n.name === chosen)?.keys ?? [] : []); }, [chosen, shown, names, state]);

  return (
    <div className="bd-stage" data-model-state={state} data-tools={tools ? "" : undefined}>
      {tools && ["shown", "loading"].includes(state) && <Toolbar on={{ measure: tool === "measure", cut: tool === "cut", sizes: sized, apart: pulled }} chosen={picked?.size > 0} hidden={gone.size} act={state === "shown" ? act : null} />}
      {tools && state === "shown" && <Readout tool={tool} found={found} cut={slice} onCut={setSlice} onClear={() => { api.current?.ruler(true); }} onClose={() => setTool(null)} />}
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
          {inside && parts > 1 && !tools && <label><span>Cut</span><input type="range" min="0" max="0.98" step="0.01" value={cut} onChange={(e) => setCut(Number(e.target.value))} /></label>}
          {pulled && parts > 1 && <label><span>How far</span><input type="range" min="0" max="1" step="0.02" value={apart}
            onChange={(e) => { const k = Number(e.target.value); at.current = k; setApart(k); api.current?.apart(k); }} /></label>}
          {!tools && <button type="button" className="wb-btn" onClick={() => api.current?.reset()}>Reset view</button>}
          {onWide && <button type="button" className="wb-btn" aria-pressed={wide} title="Key F" onClick={() => onWide(!wide)}>{wide ? "Back to the lists" : "Whole window"}</button>}
        </div>
      )}
    </div>
  );
}
