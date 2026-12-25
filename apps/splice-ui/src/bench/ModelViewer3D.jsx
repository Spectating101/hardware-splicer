import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { partList, plainPart, pullApart, unitOf } from "./parts3d.js";
import { sceneTheme } from "./sceneTheme.js";
import { canUseWebGL } from "./webgl.js";

const partName = (o) => { for (let n = o; n; n = n.parent) if (n.userData.part) return n.userData.part; return null; };

const PULLED = 0.6;

const seconds = (from) => Math.round((Date.now() - from) / 1000);

/** What is going on while a model is not there yet. A CAD file is turned into a 3D view once, which takes up to a minute. */
function Waiting({ since }) {
  const [now, setNow] = useState(0);
  useEffect(() => { const t = setInterval(() => setNow(seconds(since)), 1000); return () => clearInterval(t); }, [since]);
  return <div className="bd-stage-note" role="status"><div className="bd-wait"><p>{now < 3 ? "Opening the model…" : "Turning the CAD file into a 3D view."}</p>
    {now >= 3 && <><progress aria-label="Working" /><p className="bd-quiet">Only the first time. It can take a minute; {now} seconds so far.</p></>}</div></div>;
}

/** One model of a design, free to turn, with its parts named under the pointer or finger. ``apart`` pulls the parts away from
    each other, a slider sets how far, and the names stand beside it: pressing one lights the part up. */
export default function ModelViewer3D({ url, zUp = true, title, onTouch, apart: pulled = false, still = false, onParts, paint, onPick, onUnits }) {
  const host = useRef(null);
  const api = useRef(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [apart, setApart] = useState(0);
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

  useEffect(() => {
    const el = host.current;
    if (!el) return undefined;
    at.current = 0;
    setState("loading"); setApart(0); setHover(null); setParts(0); setNames([]); setChosen(null); setSince(Date.now());
    if (!canUseWebGL()) { setState("nogl"); return undefined; }
    const ctrl = new AbortController();
    const theme = sceneTheme(el);
    const renderer = new THREE.WebGLRenderer({ antialias: true, stencil: true });
    renderer.setPixelRatio(Math.min(Math.max(window.devicePixelRatio || 1, 1.5), 2)); // drawn only when something moves, so smooth edges are cheap
    renderer.setClearColor(theme.bg, 1);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.setAttribute("role", "img");
    renderer.domElement.setAttribute("aria-label", `3D model of ${title}`);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    const room = new RoomEnvironment();
    const env = pmrem.fromScene(room, 0.04).texture;
    room.dispose();
    scene.environment = env;
    scene.environmentIntensity = 0.5;
    scene.add(new THREE.HemisphereLight(theme.hemiSky, theme.bg, 0.35));
    const lamps = [];
    for (const [colour, power, x, y, z] of [[0xffffff, 2, 6, 12, 8], [0xa9bdd1, 0.9, -8, 5, -6], [0xffe6cc, 0.35, 2, 3, 10]]) {
      const light = new THREE.DirectionalLight(colour, power);
      light.position.set(x, y, z);
      lamps.push(light);
      scene.add(light);
    }
    const grid = new THREE.GridHelper(16, 32, theme.grid, theme.grid2);
    grid.material.transparent = true;
    grid.material.opacity = 0.45;
    grid.material.depthWrite = false;
    grid.visible = false;
    scene.add(grid);
    const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 200);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.addEventListener("start", () => onTouch?.());
    controls.enableDamping = true;
    controls.dampingFactor = 0.1;

    let frame = 0;
    let dirty = 2;
    let refit = () => {};
    const draw = () => { dirty = 2; };
    controls.addEventListener("change", draw);
    const tick = () => {
      frame = requestAnimationFrame(tick);
      controls.update();
      if (dirty > 0) { dirty -= 1; renderer.render(scene, camera); }
    };
    const resize = () => {
      const { clientWidth: w, clientHeight: h } = el;
      if (!w || !h) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      draw();
    };
    const seen = new ResizeObserver(resize);
    seen.observe(el);
    resize();
    tick();

    const pieces = [];
    const holder = new THREE.Group();
    scene.add(holder);
    let lit = null;
    let kept = new Set(); // what the list has chosen stays lit
    const light = (unit) => {
      if (unit === lit) return;
      lit = unit;
      for (const p of pieces) { const on = (unit && p.unit === unit) || kept.has(p.unit); for (const m of p.materials) m.emissive?.set(on ? theme.accent : 0x000000).multiplyScalar(on ? 0.5 : 0); }
      draw();
    };
    fetch(url, { signal: ctrl.signal }).then(async (res) => {
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail || `The model could not be loaded (${res.status}).`);
      const gltf = await new GLTFLoader().parseAsync(await res.arrayBuffer(), "");
      if (ctrl.signal.aborted) return;
      const model = gltf.scene;
      if (zUp) model.rotation.x = -Math.PI / 2;
      model.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(model);
      const span = Math.max(...box.getSize(new THREE.Vector3()).toArray()) || 1;
      const centre = box.getCenter(new THREE.Vector3());
      // the file's own names: the loader strips the characters part names use, and "world" is only the root
      const nodes = gltf.parser.json.nodes || [];
      const named = (o) => {
        for (let n = o; n && n !== model; n = n.parent) {
          const own = nodes[gltf.parser.associations.get(n)?.nodes]?.name;
          if (own && own !== "world") return own;
        }
        return "";
      };
      const meshes = [];
      let floor = null;
      let painted = false;
      model.traverse((o) => { if (o.isMesh) meshes.push(o); });
      for (const mesh of meshes) {
        const name = named(mesh) || mesh.name;
        const own = mesh.material.name.startsWith("hs-part"); // the CAD file's own colour for this part
        const plain = !own && !mesh.material.map && !mesh.geometry.attributes.color && zUp;
        const was = mesh.material;
        mesh.material = plain ? new THREE.MeshStandardMaterial({ color: theme.part, roughness: 0.6, metalness: 0 })
          : own && /glass|screen/.test(was.name) ? new THREE.MeshPhysicalMaterial({ color: was.color, roughness: 0.05, clearcoat: 1, clearcoatRoughness: 0.03 }) : was.clone();
        if (own) { mesh.castShadow = mesh.receiveShadow = true; painted = true; }
        mesh.userData.part = unitOf(name) || `part ${meshes.indexOf(mesh)}`;
        if (!own && (mesh.geometry.index ? mesh.geometry.index.count < 240000 : true)) {
          const lines = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry, 32), new THREE.LineBasicMaterial({ color: theme.edge, transparent: true, opacity: 0.45 }));
          lines.raycast = () => {};
          mesh.add(lines);
        }
        pieces.push({ mesh, unit: mesh.userData.part, materials: [mesh.material], home: mesh.position.clone(), box: new THREE.Box3().setFromObject(mesh) });
      }
      const boxes = new Map();
      for (const p of pieces) boxes.set(p.unit, (boxes.get(p.unit) ?? new THREE.Box3()).union(p.box));
      const units = [...boxes].map(([key, b]) => ({ key, name: key, box: { min: b.min.toArray(), max: b.max.toArray() } }));
      const moves = pullApart(units, span);
      for (const p of pieces) {
        const world = p.mesh.parent.getWorldQuaternion(new THREE.Quaternion()).invert();
        p.away = new THREE.Vector3(...moves.get(p.unit)).applyQuaternion(world).divide(p.mesh.parent.getWorldScale(new THREE.Vector3()));
      }
      holder.add(model);
      holder.scale.setScalar(7 / span);
      holder.position.copy(centre).multiplyScalar(-7 / span);
      grid.position.y = (box.min.y - centre.y) * (7 / span) - 0.01;
      grid.visible = !painted;
      if (painted) { // a finished product: a soft room and a shadow on the floor, not a drawing on a grid
        renderer.toneMapping = THREE.NeutralToneMapping; // keeps a part's own colour, as the picture does
        scene.environmentIntensity = 0.95; // a black part still shows its shape
        const [key, rim, fill] = lamps;
        key.position.set(-6, 9, 3.5); // the picture's light: from the left, so the shadow falls where it can be seen
        key.intensity = 1.7;
        rim.position.set(8, 5, -6);
        rim.intensity = 0.9;
        fill.intensity = 0.5;
        renderer.shadowMap.enabled = true;
        renderer.shadowMap.type = THREE.PCFShadowMap;
        key.castShadow = true;
        key.shadow.mapSize.set(2048, 2048);
        key.shadow.radius = 9;
        key.shadow.normalBias = 0.03;
        Object.assign(key.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: 1, far: 40 });
        floor = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.ShadowMaterial({ opacity: 0.28 }));
        floor.rotation.x = -Math.PI / 2;
        floor.position.y = grid.position.y;
        floor.receiveShadow = true;
        scene.add(floor);
      }
      const looking = new THREE.Vector3(...(painted ? [-0.5, 0.62, 1] : [0.52, 0.42, 0.74])).normalize(); // a finished thing starts where its picture was taken
      const tall = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
      /** As close as the whole of it still shows, whatever its shape and the shape of the window, seen from ``from``. */
      const frame = (from) => {
        const b = new THREE.Box3().setFromObject(holder);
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
        camera.position.copy(from).multiplyScalar(far * 1.08).add(mid);
        draw();
      };
      const home = () => frame(looking);
      refit = () => frame(camera.position.clone().sub(controls.target).normalize());
      home();
      controls.minDistance = 1.5;
      controls.maxDistance = 80;
      api.current = { apart: (k) => {
        for (const p of pieces) p.mesh.position.copy(p.home).addScaledVector(p.away, k);
        const low = new THREE.Box3().setFromObject(holder).min.y - 0.01; // the floor goes down with the lowest part
        grid.position.y = low;
        if (floor) floor.position.y = low;
        refit();
      }, reset: home, paint: (how) => { // {colourOf, chosen: Set, bad: Set, pale: Set|null}: where each part comes from, and what is being looked at
        const any = how?.chosen?.size > 0 || how?.bad?.size > 0;
        for (const p of pieces) {
          const m = p.materials[0];
          p.own ??= { color: m.color.clone(), map: m.map ?? null, metalness: m.metalness, roughness: m.roughness, glow: m.emissive?.clone() };
          const colour = how?.colourOf?.(p.unit);
          const screen = Boolean(p.own.map); // what stands on a screen stays readable
          const edge = how?.chosen?.has(p.unit) ? theme.accent : how?.bad?.has(p.unit) ? theme.failed : null;
          m.color.set(colour && !screen ? colour : p.own.color);
          m.metalness = colour && !screen ? 0 : p.own.metalness;
          m.roughness = colour && !screen ? 0.75 : p.own.roughness;
          const later = how?.later?.has(p.unit); // not mounted yet at the step that stands open
          if (!edge && (later || any && !screen)) m.color.lerp(theme.bg, later ? 0.82 : 0.35); // the rest steps back, and nothing is painted over
          m.stencilWrite = Boolean(edge); m.stencilRef = 1; m.stencilZPass = m.stencilZFail = edge ? THREE.ReplaceStencilOp : THREE.KeepStencilOp;
          if (edge && !p.outline) {
            const width = 0.03 / (holder.scale.x * p.mesh.getWorldScale(new THREE.Vector3()).x / holder.scale.x);
            const line = new THREE.MeshBasicMaterial({ transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide, stencilWrite: true, stencilRef: 1, stencilFunc: THREE.NotEqualStencilFunc });
            line.onBeforeCompile = (shader) => { shader.vertexShader = shader.vertexShader.replace("#include <begin_vertex>", `vec3 transformed = position + normalize(normal) * ${width.toFixed(6)};`); };
            line.customProgramCacheKey = () => `edge${width.toFixed(6)}`;
            let shell = new THREE.BufferGeometry(); // corners joined and normals of its own: a CAD file has flat faces, and often no normals at all
            shell.setAttribute("position", p.mesh.geometry.attributes.position);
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
      told.current?.(count);
      const skin = ({ min, max }) => { const [x, y, z] = [0, 1, 2].map((i) => max[i] - min[i]); return 2 * (x * y + y * z + z * x); };
      tells.current?.(units.map((u) => u.key), Object.fromEntries(units.map((u) => [u.key, skin(u.box)]))); // how much of the picture each is, roughly
      setState("shown");
      draw();
    }).catch((err) => { if (!ctrl.signal.aborted) { setError(err.message); setState("error"); } });

    const ray = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    const at3d = (e) => {
      const r = renderer.domElement.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ndc, camera);
      const hit = ray.intersectObjects(pieces.map((p) => p.mesh), false)[0];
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
      env.dispose();
      pmrem.dispose();
      renderer.dispose();
      renderer.domElement.remove();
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

  useEffect(() => { if (state === "shown" && paint) api.current?.paint(paint); }, [paint, state]);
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
          {pulled && parts > 1 && <label><span>How far</span><input type="range" min="0" max="1" step="0.02" value={apart}
            onChange={(e) => { const k = Number(e.target.value); at.current = k; setApart(k); api.current?.apart(k); }} /></label>}
          <button type="button" className="wb-btn" onClick={() => api.current?.reset()}>Reset view</button>
        </div>
      )}
    </div>
  );
}
