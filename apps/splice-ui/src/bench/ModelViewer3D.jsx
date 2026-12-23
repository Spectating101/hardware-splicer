import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { sceneTheme } from "./sceneTheme.js";
import { canUseWebGL } from "./webgl.js";

const partName = (o) => { for (let n = o; n; n = n.parent) if (n.userData.part) return n.userData.part; return null; };

const PULLED = 0.6;

/** One model of a design, free to turn, with its parts named under the pointer. ``apart`` pulls the parts away from each
    other, and a slider then sets how far. */
export default function ModelViewer3D({ url, zUp = true, title, onTouch, apart: pulled = false, onParts }) {
  const host = useRef(null);
  const api = useRef(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [apart, setApart] = useState(0);
  const [hover, setHover] = useState(null);
  const [parts, setParts] = useState(0);
  const told = useRef(onParts);
  told.current = onParts;
  const at = useRef(0);

  useEffect(() => {
    const el = host.current;
    if (!el) return undefined;
    at.current = 0;
    setState("loading"); setApart(0); setHover(null); setParts(0);
    if (!canUseWebGL()) { setState("nogl"); return undefined; }
    const ctrl = new AbortController();
    const theme = sceneTheme(el);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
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
    const light = (part) => {
      if (part === lit) return;
      lit = part;
      for (const p of pieces) for (const m of p.materials) m.emissive?.set(p.name === part ? theme.accent : 0x000000).multiplyScalar(p.name === part ? 0.35 : 0);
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
        mesh.userData.part = name.split("/").pop().replace(/_/g, " ");
        if (!own && (mesh.geometry.index ? mesh.geometry.index.count < 240000 : true)) {
          const lines = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry, 32), new THREE.LineBasicMaterial({ color: theme.edge, transparent: true, opacity: 0.45 }));
          lines.raycast = () => {};
          mesh.add(lines);
        }
        const mid = new THREE.Box3().setFromObject(mesh).getCenter(new THREE.Vector3()).sub(centre);
        const world = mesh.parent.getWorldQuaternion(new THREE.Quaternion()).invert();
        pieces.push({ mesh, name: mesh.userData.part, materials: [mesh.material], home: mesh.position.clone(),
          away: mid.applyQuaternion(world).divide(mesh.parent.getWorldScale(new THREE.Vector3())) });
      }
      holder.add(model);
      holder.scale.setScalar(7 / span);
      holder.position.copy(centre).multiplyScalar(-7 / span);
      grid.position.y = (box.min.y - centre.y) * (7 / span) - 0.01;
      grid.visible = !painted;
      if (painted) { // a finished product: a soft room and a shadow on the floor, not a drawing on a grid
        renderer.toneMapping = THREE.NeutralToneMapping; // keeps a part's own colour, as the picture does
        scene.environmentIntensity = 0.55;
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
      const half = box.getSize(new THREE.Vector3()).multiplyScalar(3.5 / span);
      const corners = [-1, 1].flatMap((x) => [-1, 1].flatMap((y) => [-1, 1].map((z) => new THREE.Vector3(x * half.x, y * half.y, z * half.z))));
      const home = () => { // as close as the whole of it still shows, whatever its shape and the shape of the window
        const from = new THREE.Vector3(...(painted ? [-0.5, 0.62, 1] : [0.52, 0.42, 0.74])).normalize(); // a finished thing starts where its picture was taken
        const right = new THREE.Vector3(0, 1, 0).cross(from).normalize();
        const up = from.clone().cross(right);
        const tall = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
        const far = Math.max(...corners.map((p) => p.dot(from) + Math.max(Math.abs(p.dot(up)) / tall, Math.abs(p.dot(right)) / (tall * camera.aspect))));
        camera.position.copy(from).multiplyScalar(far * 1.1);
      };
      home();
      controls.minDistance = 1.5;
      controls.maxDistance = 80;
      let spread = 1; // how much further back the camera stands so that the parts stay in view
      api.current = { apart: (k) => {
        for (const p of pieces) p.mesh.position.copy(p.home).addScaledVector(p.away, k);
        const low = new THREE.Box3().setFromObject(holder).min.y - 0.01; // the floor goes down with the lowest part
        grid.position.y = low;
        if (floor) floor.position.y = low;
        camera.position.sub(controls.target).multiplyScalar((1 + 0.75 * k) / spread).add(controls.target);
        spread = 1 + 0.75 * k;
        draw();
      }, reset: () => { controls.target.set(0, 0, 0); home(); camera.position.multiplyScalar(spread); draw(); } };
      const count = new Set(pieces.map((p) => p.name)).size;
      setParts(count);
      told.current?.(count);
      setState("shown");
      draw();
    }).catch((err) => { if (!ctrl.signal.aborted) { setError(err.message); setState("error"); } });

    const ray = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    const move = (e) => {
      if (e.buttons) return;
      const r = renderer.domElement.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ndc, camera);
      const hit = ray.intersectObjects(pieces.map((p) => p.mesh), false)[0];
      const name = hit ? partName(hit.object) : null;
      light(name);
      setHover(name ? { name, x: e.clientX - r.left, y: e.clientY - r.top } : null);
    };
    const leave = () => { light(null); setHover(null); };
    renderer.domElement.addEventListener("pointermove", move);
    renderer.domElement.addEventListener("pointerleave", leave);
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
    const to = pulled ? PULLED : 0;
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
  }, [pulled, state, parts]);

  return (
    <div className="bd-stage" data-model-state={state}>
      <div className="bd-canvas" ref={host} />
      {state === "loading" && <p className="bd-stage-note" role="status">Opening the model…</p>}
      {state === "error" && <p className="bd-stage-note" role="alert">{error}</p>}
      {state === "nogl" && <p className="bd-stage-note">This browser cannot draw 3D. The model file is under Files.</p>}
      {hover && <span className="bd-tip" style={{ left: hover.x + 14, top: hover.y + 14 }}>{hover.name}</span>}
      {state === "shown" && (
        <div className="bd-stage-tools">
          {pulled && parts > 1 && <label>How far<input type="range" min="0" max="1" step="0.02" value={apart}
            onChange={(e) => { const k = Number(e.target.value); at.current = k; setApart(k); api.current?.apart(k); }} /></label>}
          <button type="button" className="wb-btn" onClick={() => api.current?.reset()}>Reset view</button>
        </div>
      )}
    </div>
  );
}
