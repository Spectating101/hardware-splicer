import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { createBoardBuild } from "./boardBuild.js";
import { sceneTheme } from "./sceneTheme.js";

/**
 * A guided tour of the run's board: what each block does, why it is built that way and what was checked (How it works),
 * and the decisions that changed it (How it changed). The text comes from the board's tour.json, each check with its
 * source; the 3D view lights that block's parts and nets, runs pulses along its copper and flies the camera to it.
 */
const STOP_SECONDS = 9;
const HOME = { pos: new THREE.Vector3(6.4, 7.6, 8.6), target: new THREE.Vector3(0, 0.1, 0) };

export default function BoardTour3D({ board, tour, modelUrl }) {
  const hostRef = useRef(null);
  const apiRef = useRef(null);
  const stepRefs = useRef([]);
  const [mode, setMode] = useState("works");
  const [index, setIndex] = useState(0);
  const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [playing, setPlaying] = useState(!reduced);
  const [hover, setHover] = useState(null);

  const items = useMemo(() => {
    const overview = { id: "overview", title: tour?.board ?? "The board", what: tour?.summary, refs: [], nets: [], flow: "none", overview: true };
    return mode === "works" ? [overview, ...(tour?.stops ?? [])] : (tour?.story ?? []);
  }, [mode, tour]);
  const item = items[Math.min(index, items.length - 1)];

  useEffect(() => {
    stepRefs.current[index]?.scrollIntoView?.({ inline: "nearest", block: "nearest" });
  }, [index, mode]);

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

    const camera = new THREE.PerspectiveCamera(34, 1, 0.05, 200);
    camera.position.copy(HOME.pos);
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
    ground.position.y = -0.602;
    ground.receiveShadow = true;
    scene.add(ground);

    const grid = new THREE.GridHelper(18, 36, theme.grid, theme.grid2);
    grid.position.y = -0.6;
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
    build.complete();
    scene.add(build.group);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.minDistance = 2;
    controls.maxDistance = 24;
    controls.target.copy(HOME.target);
    controls.update();

    // Camera flight: ease the target and position towards the stop's frame.
    const flight = { from: null, to: null, t: 1 };
    const flyTo = (frame) => {
      const target = frame ? new THREE.Vector3(frame.x, 0.1, frame.z) : HOME.target.clone();
      const dist = frame ? Math.max(5.2, frame.size * 2.4 + 3.4) : HOME.pos.distanceTo(HOME.target);
      const dir = camera.position.clone().sub(controls.target).normalize();
      if (!frame) dir.copy(HOME.pos).sub(HOME.target).normalize();
      dir.y = Math.max(dir.y, 0.55);
      dir.normalize();
      flight.from = { pos: camera.position.clone(), target: controls.target.clone() };
      flight.to = { pos: target.clone().add(dir.multiplyScalar(dist)), target };
      flight.t = 0;
    };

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
    const onDown = () => apiRef.current?.onUserMove?.();
    renderer.domElement.addEventListener("pointermove", onMove);
    renderer.domElement.addEventListener("pointerleave", onLeave);
    renderer.domElement.addEventListener("pointerdown", onDown);

    const resize = () => {
      const r = host.getBoundingClientRect();
      const w = Math.max(1, Math.floor(r.width));
      const h = Math.max(1, Math.floor(r.height));
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      // The tour card covers the left of the view: centre the board in the space beside it.
      const card = w > 900 ? Math.min(430, w * 0.4) : 0;
      if (card) camera.setViewOffset(w, h, -card / 2, 0, w, h); else camera.clearViewOffset();
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(host);
    resize();

    let raf = 0;
    let last = 0;
    const tick = (now) => {
      const dt = last ? Math.min(0.1, (now - last) / 1000) : 0;
      last = now;
      if (flight.t < 1 && flight.to) {
        flight.t = Math.min(1, flight.t + dt / 1.1);
        const k = 1 - (1 - flight.t) ** 3;
        camera.position.lerpVectors(flight.from.pos, flight.to.pos, k);
        controls.target.lerpVectors(flight.from.target, flight.to.target, k);
      }
      build.tickPulses(dt);
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);

    let disposed = false;
    apiRef.current = { build, flyTo, show: null, onUserMove: null };
    build.ready.then(() => {
      if (disposed) return;
      build.group.traverse((o) => {
        if (o.isMesh) {
          o.castShadow = true;
          o.receiveShadow = true;
        }
      });
      apiRef.current?.show?.();
    });

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener("pointermove", onMove);
      renderer.domElement.removeEventListener("pointerleave", onLeave);
      renderer.domElement.removeEventListener("pointerdown", onDown);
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

  // Each stop lights its block and flies the camera there.
  useEffect(() => {
    const api = apiRef.current;
    if (!api || !item) return;
    api.show = () => {
      const flow = item.flow ?? (mode === "story" ? "none" : "none");
      api.build.highlight({ refs: item.refs ?? [], nets: item.nets ?? [], flow });
      api.flyTo(item.overview || !(item.refs ?? []).length ? null : api.build.frameOf(item.refs));
    };
    api.show();
  }, [item, mode, board, modelUrl]);

  // Auto-advance; touching the board pauses the tour.
  useEffect(() => {
    const api = apiRef.current;
    if (api) api.onUserMove = () => setPlaying(false);
    if (!playing || items.length < 2) return undefined;
    const id = setTimeout(() => setIndex((i) => (i + 1) % items.length), STOP_SECONDS * 1000);
    return () => clearTimeout(id);
  }, [playing, index, items.length]);

  const go = (i) => { setIndex((i + items.length) % items.length); };
  const part = hover ? board?.parts?.find((p) => p.ref === hover.ref) : null;

  return (
    <div className="wb-tour">
      <div className="wb-tour-rail">
        <ol className="wb-tour-rail-steps">
          {items.map((it, i) => (
            <li key={it.id ?? it.title}>
              <button
                ref={(el) => {
                  stepRefs.current[i] = el;
                }}
                type="button"
                className={`wb-tour-rail-step${i === index ? " is-current" : ""}`}
                title={it.title}
                aria-current={i === index ? "step" : undefined}
                onClick={() => { setPlaying(false); go(i); }}
              >
                <span className={`wb-tour-flow is-${it.flow ?? "none"}`} aria-hidden="true" />
                <span className="wb-tour-rail-num mono">{i + 1}</span>
                <span className="wb-tour-rail-title">{it.title}</span>
              </button>
            </li>
          ))}
        </ol>
        <div className="wb-tour-rail-mode">
          <div className="wb-seg wb-tour-mode" role="tablist" aria-label="Tour">
            <button type="button" role="tab" aria-selected={mode === "works"} aria-pressed={mode === "works"} onClick={() => { setMode("works"); setIndex(0); }}>How it works</button>
            <button type="button" role="tab" aria-selected={mode === "story"} aria-pressed={mode === "story"} onClick={() => { setMode("story"); setIndex(0); }}>How it changed</button>
          </div>
        </div>
      </div>

      <div className="wb-tour-stage">
        <div className="wb-tour-canvas" ref={hostRef} role="img" aria-label={`${tour?.board ?? "Board"} in 3D; ${item?.title ?? ""} highlighted. Drag to turn, scroll to zoom.`} />
        {hover && (
          <div className="wb-viewer-tip" style={{ transform: `translate(${hover.x + 14}px, ${hover.y + 10}px)` }}>
            <span className="mono">{hover.ref}</span>
            {part?.footprint && <span className="wb-viewer-tip-fp">{part.footprint.split(":").pop()}</span>}
          </div>
        )}
        <section className="wb-tour-card" aria-live="polite">
          <div className="wb-tour-body">
            {item && (
              <>
                <header className="wb-tour-head">
                  <span className="wb-tour-eyebrow mono">
                    {mode === "works" ? `Stop ${index + 1} of ${items.length}` : `Change ${index + 1} of ${items.length}`}
                  </span>
                  <h3>{item.title}</h3>
                </header>
                {mode === "works" ? (
                  <>
                    {item.what && <p className="wb-tour-what">{item.what}</p>}
                    {item.why && <p className="wb-tour-why"><span>Why this way</span>{item.why}</p>}
                    {item.checked?.length > 0 && (
                      <ul className="wb-tour-checks" aria-label="Checked">
                        {item.checked.map((c, i) => (
                          <li key={i}><span>{c.says}</span><span className="mono wb-tour-src">{c.source}</span></li>
                        ))}
                      </ul>
                    )}
                  </>
                ) : (
                  <div className="wb-tour-turn">
                    {(item.before || item.after) && (
                      <div className="wb-tour-turn-change">
                        {item.before && <span className="wb-tour-before">{item.before}</span>}
                        {item.before && item.after && (
                          <span className="wb-tour-arrow" aria-hidden="true"> → </span>
                        )}
                        {item.after && <span className="wb-tour-after">{item.after}</span>}
                      </div>
                    )}
                    {item.why && <p className="wb-tour-turn-why">{item.why}</p>}
                    {item.source && <p className="mono wb-tour-src">{item.source}</p>}
                  </div>
                )}
              </>
            )}
          </div>
          <nav className="wb-tour-nav" aria-label="Tour steps">
            <button type="button" className="wb-flow-btn" onClick={() => { setPlaying(false); go(index - 1); }} aria-label="Previous">Prev</button>
            <button type="button" className="wb-flow-btn is-play" aria-pressed={playing} disabled={reduced} onClick={() => setPlaying((p) => !p)}>{playing ? "Pause" : "Play"}</button>
            <button type="button" className="wb-flow-btn" onClick={() => { setPlaying(false); go(index + 1); }} aria-label="Next">Next</button>
          </nav>
        </section>
        {tour?.authored && <p className="wb-tour-note">{tour.authored}</p>}
      </div>
    </div>
  );
}

/** Phones and machines without WebGL: the same tour as text. */
export function BoardTourText({ tour }) {
  if (!tour) return null;
  return (
    <div className="wb-tour-text">
      <p className="wb-tour-what">{tour.summary}</p>
      {(tour.stops ?? []).map((s) => (
        <section key={s.id}>
          <h3>{s.title}</h3>
          <p className="wb-tour-what">{s.what}</p>
          {s.why && <p className="wb-tour-why"><span>Why this way</span>{s.why}</p>}
        </section>
      ))}
    </div>
  );
}
