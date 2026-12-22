import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { sceneTheme } from "./sceneTheme.js";
import { canUseWebGL } from "./webgl.js";

const partName = (o) => { for (let n = o; n; n = n.parent) if (n.userData.part) return n.userData.part; return null; };

/** One model of a build, free to turn, with its parts named under the pointer and a slider that pulls them apart. */
export default function ModelViewer3D({ url, zUp = true, title }) {
  const host = useRef(null);
  const api = useRef(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [apart, setApart] = useState(0);
  const [hover, setHover] = useState(null);
  const [parts, setParts] = useState(0);

  useEffect(() => {
    const el = host.current;
    if (!el) return undefined;
    setState("loading"); setApart(0); setHover(null); setParts(0);
    if (!canUseWebGL()) { setState("nogl"); return undefined; }
    const ctrl = new AbortController();
    const theme = sceneTheme(el);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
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
        scene.environmentIntensity = 1.1;
        for (const l of lamps) l.intensity *= 0.55;
        const [key] = lamps;
        renderer.shadowMap.enabled = true;
        renderer.shadowMap.type = THREE.PCFSoftShadowMap;
        key.castShadow = true;
        key.shadow.mapSize.set(2048, 2048);
        key.shadow.radius = 9;
        key.shadow.normalBias = 0.03;
        Object.assign(key.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: 1, far: 40 });
        const floor = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.ShadowMaterial({ opacity: 0.28 }));
        floor.rotation.x = -Math.PI / 2;
        floor.position.y = grid.position.y;
        floor.receiveShadow = true;
        scene.add(floor);
      }
      const radius = box.getSize(new THREE.Vector3()).length() * (3.5 / span);
      const home = () => {
        const narrow = Math.min(1, camera.aspect);
        camera.position.set(0.52, 0.42, 0.74).normalize().multiplyScalar((radius * 1.12) / Math.sin(THREE.MathUtils.degToRad(18)) / narrow);
      };
      home();
      controls.minDistance = 1.5;
      controls.maxDistance = 80;
      api.current = { apart: (k) => { for (const p of pieces) p.mesh.position.copy(p.home).addScaledVector(p.away, k); draw(); },
        reset: () => { controls.target.set(0, 0, 0); home(); draw(); } };
      setParts(new Set(pieces.map((p) => p.name)).size);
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
  }, [url, zUp, title]);

  return (
    <div className="bd-stage" data-model-state={state}>
      <div className="bd-canvas" ref={host} />
      {state === "loading" && <p className="bd-stage-note" role="status">Opening the model…</p>}
      {state === "error" && <p className="bd-stage-note" role="alert">{error}</p>}
      {state === "nogl" && <p className="bd-stage-note">This browser cannot draw 3D. The model file is under Files.</p>}
      {hover && <span className="bd-tip" style={{ left: hover.x + 14, top: hover.y + 14 }}>{hover.name}</span>}
      {state === "shown" && (
        <div className="bd-stage-tools">
          {parts > 1 && <label>Pull apart<input type="range" min="0" max="1" step="0.02" value={apart}
            onChange={(e) => { const k = Number(e.target.value); setApart(k); api.current?.apart(k); }} /></label>}
          <button type="button" className="wb-btn" onClick={() => api.current?.reset()}>Reset view</button>
        </div>
      )}
    </div>
  );
}
