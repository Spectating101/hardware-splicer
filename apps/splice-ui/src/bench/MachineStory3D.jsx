import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { createBoardBuild } from "./boardBuild.js";
import { armModelUrl, fetchKinematics } from "./benchApi.js";
import { rigArm } from "./machineKinematics.js";
import { createTweens } from "./machineMotion.js";
import {
  BOARD_POS,
  applyStage,
  disposeObject3D,
  prepareArm,
  statusClass,
} from "./machineScene.js";
import { sceneTheme } from "./sceneTheme.js";
import { StageDetails, stageWorstStatus } from "./MachineCard.jsx";

export { MachineStoryText } from "./MachineCard.jsx";

const STAGE_SECONDS = 10;

function stageDiffers(stage) {
  if (!stage) return false;
  if (stage.key === "revision") return true;
  return (stage.facts ?? []).some((f) => f.a !== f.b);
}

export default function MachineStory3D({ story, board, modelUrl }) {
  const hostRef = useRef(null);
  const apiRef = useRef(null);
  const tagNodesRef = useRef(new Map());
  const activeTagsRef = useRef([]);
  const prevRevRef = useRef("A");
  const appliedAtRef = useRef(0);
  const stepRefs = useRef([]);

  const stages = story?.stages ?? [];
  const revisions = story?.revisions ?? [{ id: "A" }, { id: "B" }];
  const [stageIndex, setStageIndex] = useState(0);
  const [rev, setRev] = useState("A");
  const [playing, setPlaying] = useState(false);
  const [selectedIter, setSelectedIter] = useState(null);
  const [tags, setTags] = useState([]);
  const [cardHalf, setCardHalf] = useState(0);

  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const stage = stages[Math.min(stageIndex, Math.max(0, stages.length - 1))] ?? null;

  useEffect(() => {
    setSelectedIter(null);
  }, [stage?.key]);

  useEffect(() => {
    stepRefs.current[stageIndex]?.scrollIntoView?.({ inline: "nearest", block: "nearest" });
  }, [stageIndex]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return undefined;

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
    scene.fog = new THREE.Fog(theme.bg, 120, 260);
    const pmrem = new THREE.PMREMGenerator(renderer);
    const envScene = new RoomEnvironment();
    const envTex = pmrem.fromScene(envScene, 0.04).texture;
    envScene.dispose();
    scene.environment = envTex;
    scene.environmentIntensity = 0.5;

    const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 400);
    camera.position.set(22, 22, 54);

    scene.add(new THREE.HemisphereLight(theme.hemiSky, theme.bg, 0.35));
    const key = new THREE.DirectionalLight(0xffffff, 2.0);
    key.position.set(35, 70, 45);
    key.castShadow = true;
    key.shadow.camera.left = -70;
    key.shadow.camera.bottom = -70;
    key.shadow.camera.right = 70;
    key.shadow.camera.top = 70;
    key.shadow.camera.near = 1;
    key.shadow.camera.far = 220;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.bias = -0.0004;
    key.shadow.normalBias = 0.03;
    key.shadow.radius = 3;
    key.target.position.set(15, 0, 0);
    scene.add(key);
    scene.add(key.target);
    const rim = new THREE.DirectionalLight(0xa9bdd1, 0.9);
    rim.position.set(-45, 30, -35);
    scene.add(rim);
    const fill = new THREE.DirectionalLight(0xffe6cc, 0.35);
    fill.position.set(10, 12, 60);
    scene.add(fill);

    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(500, 500),
      new THREE.MeshStandardMaterial({ color: theme.floor, roughness: 0.96, metalness: 0 })
    );
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.02;
    ground.receiveShadow = true;
    scene.add(ground);

    const grid = new THREE.GridHelper(160, 32, theme.grid, theme.grid2);
    grid.position.y = 0.002;
    grid.material.transparent = true;
    grid.material.opacity = 0.45;
    grid.material.depthWrite = false;
    scene.add(grid);

    let build = null;
    if (board?.bbox) {
      build = createBoardBuild({ geometry: board, modelUrl, size: 7 });
      build.complete();
      build.group.position.copy(BOARD_POS);
      scene.add(build.group);
    }

    const arms = { A: null, B: null };
    const kins = { A: null, B: null };
    const rigs = { A: null, B: null };
    const overlayGroup = new THREE.Group();
    scene.add(overlayGroup);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.minDistance = 2;
    controls.maxDistance = 180;
    controls.target.set(18, 5, 0);
    controls.update();

    const flight = { from: null, to: null, t: 1 };
    const flyTo = (pos, target) => {
      if (reduced) {
        camera.position.copy(pos);
        controls.target.copy(target);
        flight.t = 1;
        controls.update();
        return;
      }
      flight.from = { pos: camera.position.clone(), target: controls.target.clone() };
      flight.to = { pos: pos.clone(), target: target.clone() };
      flight.t = 0;
    };

    const tweens = createTweens();

    const onDown = () => {
      flight.t = 1;
      setPlaying(false);
    };
    renderer.domElement.addEventListener("pointerdown", onDown);

    const size = { w: 1, h: 1, card: 0 };
    const resize = () => {
      const r = host.getBoundingClientRect();
      const w = Math.max(1, Math.floor(r.width));
      const h = Math.max(1, Math.floor(r.height));
      const card = w > 900 ? Math.min(430, w * 0.4) : 0;
      const prevCard = size.card;
      size.w = w;
      size.h = h;
      size.card = card;
      if (card !== prevCard) setCardHalf(card / 2);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      if (card) camera.setViewOffset(w, h, -card / 2, 0, w, h);
      else camera.clearViewOffset();
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(host);
    resize();

    let disposed = false;
    const tryRig = (id) => {
      if (rigs[id] || !arms[id] || !kins[id]) return false;
      rigs[id] = rigArm(arms[id], kins[id]);
      return Boolean(rigs[id]);
    };

    const loader = new GLTFLoader();
    const loadArm = (id) => {
      const url = armModelUrl(id);
      if (!url) return;
      loader.load(
        url,
        (gltf) => {
          if (disposed) {
            disposeObject3D(gltf.scene);
            return;
          }
          const arm = prepareArm(gltf.scene, {
            edgeColor: theme.edge,
            partColor: theme.part,
            servoColor: theme.servo,
          });
          arm.root.visible = false;
          arms[id] = arm;
          scene.add(arm.root);
          tryRig(id);
          apiRef.current?.apply?.(false);
        },
        undefined,
        () => {}
      );
    };
    loadArm("A");
    loadArm("B");

    const kinCtl = new AbortController();
    const loadKin = (id) => {
      fetchKinematics(id, kinCtl.signal)
        .then((kin) => {
          if (disposed || !kin) return;
          kins[id] = kin;
          if (tryRig(id)) apiRef.current?.apply?.(false);
        })
        .catch(() => {});
    };
    loadKin("A");
    loadKin("B");

    if (build) {
      build.ready.then(() => {
        if (disposed) return;
        build.group.traverse((o) => {
          if (o.isMesh) {
            o.castShadow = true;
            o.receiveShadow = true;
          }
        });
        apiRef.current?.apply?.(false);
      });
    }

    const proj = new THREE.Vector3();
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
      if (build) build.tickPulses(reduced ? 0 : dt);
      tweens.tick(dt);
      controls.update();
      camera.updateMatrixWorld();
      renderer.render(scene, camera);

      const sinceApply = (performance.now() - appliedAtRef.current) / 1000;
      for (const item of activeTagsRef.current) {
        const el = tagNodesRef.current.get(item.id);
        if (!el || !item.world) continue;
        if (item.delay && sinceApply < item.delay) {
          el.style.opacity = "0";
          continue;
        }
        proj.copy(item.world).project(camera);
        if (proj.z > 1) {
          el.style.opacity = "0";
        } else {
          const x = (proj.x * 0.5 + 0.5) * size.w;
          const y = (-proj.y * 0.5 + 0.5) * size.h;
          if (x - el.offsetWidth / 2 < size.card + 14) {
            el.style.opacity = "0";
          } else {
            el.style.opacity = "1";
            const shift = item.place === "below" ? "translate(-50%, 12px)" : "translate(-50%, -100%)";
            el.style.transform = `translate(${x}px, ${y}px) ${shift}`;
          }
        }
      }

      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);

    const setSweepTag = (tag) => {
      if (disposed) return;
      const rest = activeTagsRef.current.filter((t) => t.id !== "sweep");
      const next = tag ? [...rest, tag] : rest;
      activeTagsRef.current = next;
      setTags(next);
    };

    apiRef.current = {
      arms,
      kins,
      rigs,
      build,
      overlayGroup,
      camera,
      size,
      flyTo,
      tweens,
      setSweepTag,
      theme,
      apply: null,
    };

    return () => {
      disposed = true;
      kinCtl.abort();
      cancelAnimationFrame(raf);
      tweens.clear();
      ro.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onDown);
      controls.dispose();
      build?.dispose();
      disposeObject3D(arms.A?.root);
      disposeObject3D(arms.B?.root);
      disposeObject3D(overlayGroup);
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
  }, [board, modelUrl, reduced]);

  useEffect(() => {
    const api = apiRef.current;
    if (!api || !stage) return;

    const apply = (animate = !reduced) => {
      activeTagsRef.current = activeTagsRef.current.filter((t) => t.id !== "sweep");
      const { tags: nextTags, view } = applyStage({
        api,
        stage,
        rev,
        selectedIter,
        prevRev: prevRevRef.current,
        animate,
      });
      const sweep = activeTagsRef.current.find((t) => t.id === "sweep");
      const merged = sweep ? [...nextTags.filter((t) => t.id !== "sweep"), sweep] : nextTags;
      prevRevRef.current = rev;
      appliedAtRef.current = performance.now();
      activeTagsRef.current = merged;
      setTags(merged);
      if (view) api.flyTo(view.pos, view.target);
    };

    api.apply = apply;
    apply(!reduced);
  }, [stage, rev, selectedIter, board, modelUrl, reduced]);

  useEffect(() => {
    if (!playing || stages.length < 2) return undefined;
    const cur = stages[Math.min(stageIndex, stages.length - 1)];
    const canSwitch = stageDiffers(cur) && cur?.key !== "revision";

    if (canSwitch && rev === "A") {
      const id = setTimeout(() => setRev("B"), (STAGE_SECONDS / 2) * 1000);
      return () => clearTimeout(id);
    }

    const dwellMs = (canSwitch ? STAGE_SECONDS / 2 : STAGE_SECONDS) * 1000;
    const id = setTimeout(() => {
      const nextIndex = (stageIndex + 1) % stages.length;
      const nextStage = stages[nextIndex];
      setStageIndex(nextIndex);
      if (canSwitch || stageDiffers(nextStage)) setRev("A");
    }, dwellMs);
    return () => clearTimeout(id);
  }, [playing, stageIndex, rev]);

  const go = (i) => {
    if (!stages.length) return;
    setPlaying(false);
    setStageIndex((i + stages.length) % stages.length);
  };
  const handleSelectIter = (idx, it) => {
    const next = selectedIter === idx ? null : idx;
    setSelectedIter(next);
    if (next !== null && String(it?.source ?? "").includes("Rev B")) {
      setRev("B");
    }
  };

  const labelAria = useMemo(() => {
    const name = story?.machine ?? "Machine";
    return `${name} in 3D; ${stage?.title ?? ""}, revision ${rev}. Drag to turn, scroll to zoom.`;
  }, [story?.machine, stage?.title, rev]);

  if (!story) return null;

  const isRevStage = stage?.key === "revision";
  const stressHasChecked =
    stage?.key === "stress" &&
    (stage.facts ?? []).some((f) => f.status_a === "checked" || f.status_b === "checked");
  const activeRevision = revisions.find((r) => r.id === rev) ?? revisions[0];
  const revCaption = activeRevision?.servos
    ? `Rev ${rev} · ${activeRevision.servos}`
    : `Rev ${rev}`;

  return (
    <div className="wb-tour wb-machine">
      <div className="wb-machine-rail">
        <ol className="wb-machine-rail-steps">
          {stages.map((s, i) => {
            const worst = stageWorstStatus(s, rev);
            return (
              <li key={s.key ?? s.title}>
                <button
                  ref={(el) => {
                    stepRefs.current[i] = el;
                  }}
                  type="button"
                  className={`wb-machine-rail-step${i === stageIndex ? " is-current" : ""}`}
                  title={s.title}
                  aria-label={`${s.title}, ${worst}`}
                  aria-current={i === stageIndex ? "step" : undefined}
                  onClick={() => go(i)}
                >
                  <span className={`wb-machine-rail-mark ${statusClass(worst)}`} aria-hidden="true" />
                  <span className="wb-machine-rail-num mono">{i + 1}</span>
                  <span className="wb-machine-rail-title">{s.title}</span>
                </button>
              </li>
            );
          })}
        </ol>

        <div className="wb-machine-rail-rev">
          <div className="wb-seg wb-machine-rev" role="group" aria-label="Revision">
            {revisions.map((r) => (
              <button
                key={r.id}
                type="button"
                aria-pressed={rev === r.id}
                onClick={() => {
                  setPlaying(false);
                  setRev(r.id);
                }}
              >
                Rev {r.id}
              </button>
            ))}
          </div>
          <span className="wb-machine-rev-caption" title={revCaption}>
            {revCaption}
          </span>
        </div>
      </div>

      <div className="wb-machine-stage">
        <div className="wb-tour-canvas" ref={hostRef} role="img" aria-label={labelAria} />

        <div className="wb-machine-tags" aria-hidden="true">
          {tags.map((t) => (
            <div
              key={t.id}
              ref={(el) => {
                if (el) tagNodesRef.current.set(t.id, el);
                else tagNodesRef.current.delete(t.id);
              }}
              className={`wb-machine-tag ${statusClass(t.tone)}${t.place === "below" ? " is-below" : ""}`}
            >
              {t.lines.map((line, i) => (
                <span
                  key={i}
                  className={i === 0 ? "wb-machine-tag-main" : "wb-machine-tag-sub mono"}
                >
                  {line}
                </span>
              ))}
            </div>
          ))}
        </div>

        {stage?.key === "stress" && !stressHasChecked && (
          <div
            className={`wb-machine-center-note${cardHalf > 0 ? " is-wide" : ""}`}
            style={cardHalf > 0 ? { left: `calc(50% + ${cardHalf}px)` } : undefined}
            role="status"
          >
            FEM not run on the links
          </div>
        )}
        <section className="wb-tour-card wb-machine-card" aria-live="polite">
          <div className="wb-machine-body">
            {stage && (
              <>
                <header className="wb-machine-head">
                  <span className="wb-machine-eyebrow mono">
                    Stage {stageIndex + 1} of {stages.length}
                  </span>
                  <h3>{stage.title}</h3>
                </header>
                <StageDetails
                  stage={stage}
                  rev={rev}
                  bothActive={isRevStage}
                  selectedIter={selectedIter}
                  onSelectIter={stage.key === "fit" ? handleSelectIter : undefined}
                />
              </>
            )}
          </div>

          <nav className="wb-tour-nav" aria-label="Machine stages">
            <button
              type="button"
              className="wb-flow-btn"
              onClick={() => go(stageIndex - 1)}
              aria-label="Previous"
            >
              Prev
            </button>
            <button
              type="button"
              className="wb-flow-btn is-play"
              aria-pressed={playing}
              disabled={reduced}
              onClick={() => setPlaying((p) => !p)}
            >
              {playing ? "Pause" : "Play"}
            </button>
            <button
              type="button"
              className="wb-flow-btn"
              onClick={() => go(stageIndex + 1)}
              aria-label="Next"
            >
              Next
            </button>
          </nav>
        </section>
      </div>
    </div>
  );
}
