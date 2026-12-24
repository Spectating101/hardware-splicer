import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { createBoardBuild } from "./boardBuild.js";
import { sceneTheme } from "./sceneTheme.js";

/**
 * The run's finished board in 3D, free to turn all the way round. Parts, pads, silkscreen and mask come from KiCad's GLB
 * export; the copper is drawn from the .kicad_pcb. Layer switches and a lift-apart slider show how the board is stacked;
 * pointing at a part names it from the board file (reference and footprint).
 */
const LAYERS = [
  ["parts", "Parts"],
  ["silk", "Silkscreen"],
  ["mask", "Solder mask"],
  ["topCopper", "Top copper"],
  ["bottomCopper", "Bottom copper"],
  ["body", "Board"],
];

export default function BoardViewer3D({ board, modelUrl, title }) {
  const hostRef = useRef(null);
  const apiRef = useRef(null);
  const [spin, setSpin] = useState(() => !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
  const [explode, setExplode] = useState(0);
  const [show, setShow] = useState(() => Object.fromEntries(LAYERS.map(([k]) => [k, true])));
  const [hover, setHover] = useState(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const host = hostRef.current;
    if (!host || !board?.bbox) return undefined;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      return undefined;
    }
    const theme = sceneTheme(host);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor(theme.bg, 1);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.0;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    const envScene = new RoomEnvironment();
    const envTex = pmrem.fromScene(envScene, 0.04).texture;
    envScene.dispose();
    scene.environment = envTex;
    scene.environmentIntensity = 0.5;

    const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 200);
    const home = () => camera.position.set(7.6, 8.4, 10.6).multiplyScalar(Math.max(1, 1.25 / camera.aspect)); // further back in a narrow window
    scene.add(new THREE.HemisphereLight(theme.hemiSky, theme.bg, 0.35));
    const key = new THREE.DirectionalLight(0xffffff, 2.0);
    key.position.set(6, 12, 8);
    key.castShadow = true;
    key.shadow.camera.left = -10;
    key.shadow.camera.bottom = -10;
    key.shadow.camera.right = 10;
    key.shadow.camera.top = 10;
    key.shadow.camera.near = 1;
    key.shadow.camera.far = 40;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.bias = -0.0004;
    key.shadow.normalBias = 0.02;
    key.shadow.radius = 3;
    scene.add(key);
    const rim = new THREE.DirectionalLight(0xa9bdd1, 0.9);
    rim.position.set(-8, 5, -6);
    scene.add(rim);
    const fill = new THREE.DirectionalLight(0xffe6cc, 0.35);
    fill.position.set(2, 3, 10);
    scene.add(fill);

    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(80, 80),
      new THREE.MeshStandardMaterial({ color: theme.floor, roughness: 0.96, metalness: 0 })
    );
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -1.602;
    ground.receiveShadow = true;
    scene.add(ground);

    const grid = new THREE.GridHelper(16, 32, theme.grid, theme.grid2);
    grid.position.y = -1.6;
    grid.material.transparent = true;
    grid.material.opacity = 0.45;
    grid.material.depthWrite = false;
    scene.add(grid);

    const build = createBoardBuild({
      geometry: board,
      modelUrl,
      size: 7,
      flowColours: { data: theme.flowData, power: theme.flowPower, usb: theme.flowUsb },
      accent: theme.accent,
    });
    scene.add(build.group);
    build.complete();

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.minDistance = 3;
    controls.maxDistance = 22;
    controls.target.set(0, 0.2, 0);
    controls.autoRotateSpeed = 1.4;
    controls.update();

    const raycaster = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    const onMove = (e) => {
      const r = renderer.domElement.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      raycaster.setFromCamera(ndc, camera);
      const ref = build.partAt(raycaster);
      setHover((prev) => (ref ? { ref, x: e.clientX - r.left, y: e.clientY - r.top } : prev ? null : prev));
    };
    const onLeave = () => setHover(null);
    renderer.domElement.addEventListener("pointermove", onMove);
    renderer.domElement.addEventListener("pointerleave", onLeave);

    const resize = () => {
      const r = host.getBoundingClientRect();
      const w = Math.max(1, Math.floor(r.width));
      const h = Math.max(1, Math.floor(r.height));
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(host);
    resize();
    home();

    let disposed = false;
    let raf = 0;
    const tick = () => {
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    build.ready.then((ok) => {
      if (disposed) return;
      build.group.traverse((o) => {
        if (o.isMesh) {
          o.castShadow = true;
          o.receiveShadow = true;
        }
      });
      build.complete();
      apiRef.current?.apply();
      setLoaded(ok);
    });

    apiRef.current = {
      controls,
      apply: () => {},
      reset: () => {
        home();
        controls.target.set(0, 0.2, 0);
        controls.update();
      },
      build,
    };

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener("pointermove", onMove);
      renderer.domElement.removeEventListener("pointerleave", onLeave);
      controls.dispose();
      build.dispose();
      ground.geometry.dispose();
      ground.material.dispose();
      grid.geometry.dispose();
      grid.material.dispose();
      envTex.dispose();
      pmrem.dispose();
      renderer.dispose();
      renderer.domElement.remove();
      apiRef.current = null;
    };
  }, [board, modelUrl]);

  // Spin, layers and lift apply to the live scene without rebuilding it.
  useEffect(() => {
    const api = apiRef.current;
    if (!api) return;
    api.apply = () => {
      api.controls.autoRotate = spin;
      api.build.setLayers(show);
      api.build.setExplode(explode);
    };
    api.apply();
  }, [spin, show, explode, board, modelUrl, loaded]);

  const part = hover ? board?.parts?.find((p) => p.ref === hover.ref) : null;

  return (
    <div className="wb-viewer">
      <div className="wb-viewer-toolbar">
        <div className="wb-viewer-group" role="group" aria-label="Layers">
          <span className="wb-viewer-label">Layers</span>
          {LAYERS.map(([k, label]) => (
            <button key={k} type="button" className="wb-chip-toggle" aria-pressed={show[k]} onClick={() => setShow((s) => ({ ...s, [k]: !s[k] }))}>
              <span className={`wb-viewer-swatch is-${k}`} aria-hidden="true" />
              {label}
            </button>
          ))}
        </div>
        <label className="wb-viewer-group wb-viewer-slider">
          <span className="wb-viewer-label">Lift apart</span>
          <input type="range" min="0" max="1" step="0.01" value={explode} onChange={(e) => setExplode(Number(e.target.value))} />
        </label>
        <div className="wb-viewer-group" role="group" aria-label="View">
          <span className="wb-viewer-label">View</span>
          <button type="button" className="wb-chip-toggle" aria-pressed={spin} onClick={() => setSpin((v) => !v)}>Spin</button>
          <button type="button" className="wb-chip-toggle" onClick={() => apiRef.current?.reset()}>Reset view</button>
        </div>
      </div>
      <div className="wb-viewer-stage">
        <div className="wb-viewer-canvas" ref={hostRef} role="img"
          aria-label={`${title ?? "Board"} in 3D: ${board?.counts?.parts ?? 0} parts, ${board?.counts?.tracks ?? 0} tracks, ${board?.counts?.vias ?? 0} vias. Drag to turn, scroll to zoom.`} />
        {hover && (
          <div className="wb-viewer-tip" style={{ transform: `translate(${hover.x + 14}px, ${hover.y + 10}px)` }}>
            <span className="mono">{hover.ref}</span>
            {part?.footprint && <span className="wb-viewer-tip-fp">{part.footprint.split(":").pop()}</span>}
          </div>
        )}
        <p className="wb-viewer-note">
          {board?.counts ? `${board.counts.parts} parts · ${board.counts.tracks} tracks · ${board.counts.vias} vias, from ${board.source}` : ""}
          {loaded ? "" : " · loading parts…"}
        </p>
      </div>
    </div>
  );
}
