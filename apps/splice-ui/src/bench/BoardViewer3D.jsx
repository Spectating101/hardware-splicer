import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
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
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 200);
    camera.position.set(7.6, 8.4, 10.6);
    scene.add(new THREE.HemisphereLight(theme.hemiSky, theme.bg, 1.0));
    const key = new THREE.DirectionalLight(0xffffff, 1.1);
    key.position.set(6, 12, 8);
    scene.add(key);
    const rim = new THREE.DirectionalLight(0x98a1ac, 0.45);
    rim.position.set(-8, 4, -6);
    scene.add(rim);
    const under = new THREE.DirectionalLight(0xaab2bc, 0.35);
    under.position.set(0, -8, 2);
    scene.add(under);
    const grid = new THREE.GridHelper(16, 32, theme.grid, theme.grid2);
    grid.position.y = -1.6;
    scene.add(grid);

    const build = createBoardBuild({ geometry: board, modelUrl, size: 7 });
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

    let raf = 0;
    const tick = () => {
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    build.ready.then((ok) => { build.complete(); apiRef.current?.apply(); setLoaded(ok); });

    apiRef.current = {
      controls,
      apply: () => {},
      reset: () => {
        camera.position.set(7.6, 8.4, 10.6);
        controls.target.set(0, 0.2, 0);
        controls.update();
      },
      build,
    };

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener("pointermove", onMove);
      renderer.domElement.removeEventListener("pointerleave", onLeave);
      controls.dispose();
      build.dispose();
      grid.geometry.dispose();
      grid.material.dispose();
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
      <div className="wb-viewer-canvas" ref={hostRef} role="img"
        aria-label={`${title ?? "Board"} in 3D: ${board?.counts?.parts ?? 0} parts, ${board?.counts?.tracks ?? 0} tracks, ${board?.counts?.vias ?? 0} vias. Drag to turn, scroll to zoom.`} />
      {hover && (
        <div className="wb-viewer-tip" style={{ transform: `translate(${hover.x + 14}px, ${hover.y + 10}px)` }}>
          <span className="mono">{hover.ref}</span>
          {part?.footprint && <span className="wb-viewer-tip-fp">{part.footprint.split(":").pop()}</span>}
        </div>
      )}
      <div className="wb-viewer-bar">
        <div className="wb-viewer-group" role="group" aria-label="Layers">
          {LAYERS.map(([k, label]) => (
            <button key={k} type="button" className="wb-chip-toggle" aria-pressed={show[k]} onClick={() => setShow((s) => ({ ...s, [k]: !s[k] }))}>
              {label}
            </button>
          ))}
        </div>
        <label className="wb-viewer-slider">
          <span>Lift layers apart</span>
          <input type="range" min="0" max="1" step="0.01" value={explode} onChange={(e) => setExplode(Number(e.target.value))} />
        </label>
        <div className="wb-viewer-group">
          <button type="button" className="wb-chip-toggle" aria-pressed={spin} onClick={() => setSpin((v) => !v)}>Spin</button>
          <button type="button" className="wb-chip-toggle" onClick={() => apiRef.current?.reset()}>Reset view</button>
        </div>
      </div>
      <p className="wb-viewer-note">
        {board?.counts ? `${board.counts.parts} parts · ${board.counts.tracks} tracks · ${board.counts.vias} vias, from ${board.source}` : ""}
        {loaded ? "" : " · loading parts…"}
      </p>
    </div>
  );
}
