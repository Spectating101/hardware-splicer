import * as THREE from "three";
import { playSweep, sweepPlan } from "./machineKinematics.js";
import { easeOutCubic } from "./machineMotion.js";

export const ARM_SCALE = 0.1; // 1 scene unit = 10 mm
export const BOARD_POS = new THREE.Vector3(18, 0, 13);

const POWER_NETS = ["VIN_12V", "DXL_VDD1", "DXL_VDD2", "DXL_VDD3"];
const COPPER_REFS = ["F1", "F2", "F3", "J2", "J3", "J4", "J5"];
const PORT_REFS = ["F1", "F2", "F3", "J2", "J3", "J4"];
const TRUNK_REFS = ["J5"];

const DEFAULT_VIEW_DIR = new THREE.Vector3(0.5, 0.55, 1);

const COLOURS = {
  accent: 0x3ebd86,
  failed: 0xf0645c,
  ringReq: 0x98a1ac,
  black: 0x000000,
};

const SIZING_JOINTS = [
  { node: "servo_shoulder", match: "shoulder", lift: 2.2 },
  { node: "servo_elbow", match: "elbow", lift: 8 },
  { node: "servo_wrist_pitch", match: "wrist pitch", lift: 2.2 },
];

const FIT_ALL_NODES = ["gripper_jaw", "wrist", "turntable", "base_housing", "upper_arm", "forearm"];

const STRESS_LINKS = [
  {
    node: "upper_arm",
    title: "Upper arm",
    stressMatch: "upper arm peak stress",
    fosMatch: "upper arm factor of safety",
  },
  {
    node: "forearm",
    title: "Forearm",
    stressMatch: "forearm peak stress",
    fosMatch: "forearm factor of safety",
  },
];

export function formatValue(v) {
  if (v === null || v === undefined) return "—";
  if (Array.isArray(v)) return v.map((x) => String(x)).join(" × ");
  if (typeof v === "object") {
    const counts = new Map();
    for (const val of Object.values(v)) {
      const k = String(val);
      counts.set(k, (counts.get(k) ?? 0) + 1);
    }
    return [...counts.entries()].map(([k, n]) => `${n}× ${k}`).join(", ");
  }
  return String(v);
}

export function formatFactValue(v, unit) {
  if (v === null || v === undefined) return "—";
  const text = formatValue(v);
  return unit ? `${text} ${unit}` : text;
}

export function statusClass(status) {
  if (!status) return "";
  return `is-${String(status).toLowerCase().replace(/\s+/g, "-")}`;
}

export function findFact(stage, needle) {
  const n = needle.toLowerCase();
  return (stage?.facts ?? []).find((f) => String(f.label ?? "").toLowerCase().includes(n)) ?? null;
}

export function factVal(fact, rev) {
  if (!fact) return null;
  return rev === "B" ? fact.b : fact.a;
}

export function factStatus(fact, rev) {
  if (!fact) return null;
  return rev === "B" ? fact.status_b : fact.status_a;
}

export function fitNodesForIteration(it, idx) {
  const text = `${it?.before ?? ""} ${it?.after ?? ""}`.toLowerCase();
  if (text.includes("jaw")) return ["gripper_jaw"];
  if (text.includes("wrist")) return ["wrist"];
  if (text.includes("turntable") || text.includes("base")) return ["turntable", "base_housing"];
  if (text.includes("boss") || text.includes("cheek") || text.includes("sts3215")) return ["upper_arm", "forearm"];
  return [["gripper_jaw"], ["wrist"], ["turntable", "base_housing"], ["upper_arm", "forearm"]][idx] ?? [];
}

export function fitJointsForIteration(it, idx) {
  const text = `${it?.before ?? ""} ${it?.after ?? ""}`.toLowerCase();
  if (text.includes("jaw")) return ["gripper"];
  if (text.includes("wrist")) return ["wrist_pitch"];
  if (text.includes("turntable") || text.includes("base")) return ["base_yaw"];
  if (text.includes("boss") || text.includes("cheek") || text.includes("sts3215")) {
    return ["elbow", "wrist_pitch", "gripper"];
  }
  return [["gripper"], ["wrist_pitch"], ["base_yaw"], ["elbow", "wrist_pitch", "gripper"]][idx] ?? [];
}

export function disposeObject3D(obj) {
  if (!obj) return;
  obj.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    if (o.material) {
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      mats.forEach((m) => m?.dispose?.());
    }
  });
}

export function prepareArm(
  gltfScene,
  { edgeColor = 0x090b0e, partColor = 0xc9c3b7, servoColor = 0x2b2f35 } = {}
) {
  const root = new THREE.Group();
  const inner = new THREE.Group();
  inner.scale.setScalar(ARM_SCALE);
  inner.rotation.x = -Math.PI / 2;
  inner.add(gltfScene);
  root.add(inner);

  const nodes = new Map();
  const meshes = [];
  const allMats = [];
  const matRecords = new Map();
  const edgeMats = [];

  gltfScene.traverse((o) => {
    if (o.name && !nodes.has(o.name)) {
      nodes.set(o.name, o);
    }
    if (o.isMesh) meshes.push(o);
  });

  const oldMats = new Set();
  for (const o of meshes) {
    let ownerName = "";
    for (let cur = o; cur; cur = cur.parent) {
      if (cur.name && nodes.has(cur.name)) {
        ownerName = cur.name;
        break;
      }
    }

    if (o.material) {
      const prev = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of prev) oldMats.add(m);
    }

    const isServo = ownerName.startsWith("servo_");
    const mat = new THREE.MeshStandardMaterial(
      isServo
        ? { color: servoColor, roughness: 0.36, metalness: 0.55 }
        : { color: partColor, roughness: 0.6, metalness: 0 }
    );
    o.material = mat;
    o.castShadow = true;
    o.receiveShadow = true;

    const rec = {
      mat,
      color: mat.color.clone(),
      emissive: mat.emissive.clone(),
      emissiveIntensity: mat.emissiveIntensity ?? 1,
    };
    allMats.push(rec);
    matRecords.set(mat, rec);

    if (o.geometry) {
      const edgeMat = new THREE.LineBasicMaterial({
        color: edgeColor,
        transparent: true,
        opacity: 0.5,
      });
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(o.geometry, 32), edgeMat);
      edges.name = "edges";
      o.add(edges);
      edgeMats.push(edgeMat);
    }
  }
  for (const m of oldMats) m?.dispose?.();

  const nodeMats = new Map();
  for (const [name, node] of nodes.entries()) {
    const mats = [];
    node.traverse((o) => {
      if (!o.isMesh || !o.material) return;
      const list = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of list) mats.push(m);
    });
    nodeMats.set(name, mats);
  }

  return { root, inner, nodes, nodeMats, allMats, matRecords, edgeMats };
}

export function resetArmMaterials(arm) {
  if (!arm) return;
  for (const rec of arm.allMats) {
    if (rec.color && rec.mat.color) rec.mat.color.copy(rec.color);
    if (rec.emissive && rec.mat.emissive) rec.mat.emissive.copy(rec.emissive);
    if ("emissiveIntensity" in rec.mat) rec.mat.emissiveIntensity = rec.emissiveIntensity;
    if (rec.mat.transparent) {
      rec.mat.transparent = false;
      rec.mat.needsUpdate = true;
    }
    rec.mat.opacity = 1;
    rec.mat.depthWrite = true;
  }
  for (const m of arm.edgeMats ?? []) {
    m.opacity = 0.5;
  }
}

export function setArmOpacity(arm, opacity) {
  if (!arm) return;
  const op = Math.max(0, Math.min(1, opacity));
  const transparent = op < 1;
  const depthWrite = op >= 1;
  for (const rec of arm.allMats) {
    if (rec.mat.transparent !== transparent) {
      rec.mat.transparent = transparent;
      rec.mat.needsUpdate = true;
    }
    rec.mat.opacity = op;
    rec.mat.depthWrite = depthWrite;
  }
  for (const m of arm.edgeMats ?? []) {
    m.opacity = 0.5 * op;
  }
  arm.root.visible = op > 0;
}

export function desaturateArm(arm, amount = 1) {
  if (!arm) return;
  const k = Math.max(0, Math.min(1, amount));
  for (const rec of arm.allMats) {
    if (rec.color && rec.mat.color) {
      const lum = (rec.color.r * 0.299 + rec.color.g * 0.587 + rec.color.b * 0.114) * 0.72;
      rec.mat.color.setRGB(
        rec.color.r + (lum - rec.color.r) * k,
        rec.color.g + (lum - rec.color.g) * k,
        rec.color.b + (lum - rec.color.b) * k
      );
    }
    if (rec.mat.emissive) {
      if (rec.emissive) rec.mat.emissive.copy(rec.emissive).multiplyScalar(1 - k);
      else rec.mat.emissive.setHex(COLOURS.black);
    }
    if ("emissiveIntensity" in rec.mat) {
      rec.mat.emissiveIntensity = rec.emissiveIntensity * (1 - k);
    }
  }
}

export function tintArmNode(arm, name, hex, intensity = 0.65, amount = 1) {
  if (!arm) return;
  const mats = arm.nodeMats.get(name);
  if (!mats) return;
  const k = Math.max(0, Math.min(1, amount));
  const tintColor = new THREE.Color(hex);
  for (const m of mats) {
    if (m.color) {
      const rec = arm.matRecords?.get(m);
      if (rec?.color) m.color.copy(rec.color);
      m.color.lerp(tintColor, 0.35 * k);
    }
    if (m.emissive) {
      m.emissive.copy(tintColor);
      m.emissiveIntensity = intensity * k;
    }
  }
}

export function nodeWorldCenter(arm, name) {
  if (!arm) return null;
  const node = arm.nodes.get(name);
  if (!node) return null;
  arm.root.updateWorldMatrix(true, true);
  const box = new THREE.Box3().setFromObject(node);
  if (box.isEmpty()) return null;
  return box.getCenter(new THREE.Vector3());
}

export function fitView(box, size, camera, dir = DEFAULT_VIEW_DIR) {
  if (!box || box.isEmpty() || !camera) return null;
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  const r = sphere.radius;
  if (!(r > 0)) return null;

  const w = Math.max(1, size?.w ?? 1);
  const h = Math.max(1, size?.h ?? 1);
  const card = Math.max(0, size?.card ?? 0);
  const freeW = Math.max(1, w - card);

  const vFov = THREE.MathUtils.degToRad(camera.fov);
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * (freeW / h));
  const halfMinFov = Math.min(vFov, hFov) / 2;
  const dist = (1.12 * r) / Math.sin(halfMinFov);

  const dirVec = (dir ? dir.clone() : DEFAULT_VIEW_DIR.clone()).normalize();
  const target = sphere.center.clone();
  const pos = target.clone().add(dirVec.multiplyScalar(dist));
  return { pos, target };
}

function buildRingGroup(
  cx,
  cz,
  reqRadius,
  actualRadius,
  { ringColor = COLOURS.ringReq, accentColor = COLOURS.accent } = {}
) {
  const group = new THREE.Group();
  group.position.set(cx, 0, cz);
  const y = 0.04;

  if (reqRadius > 0) {
    const segs = 96;
    const pts = [];
    for (let i = 0; i <= segs; i++) {
      const a = (i / segs) * Math.PI * 2;
      pts.push(new THREE.Vector3(Math.cos(a) * reqRadius, y, Math.sin(a) * reqRadius));
    }
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineDashedMaterial({ color: ringColor, dashSize: 0.9, gapSize: 0.55 });
    const line = new THREE.Line(geo, mat);
    line.computeLineDistances();
    group.add(line);
  }

  if (actualRadius > 0) {
    const half = 0.16;
    const geo = new THREE.RingGeometry(Math.max(0.05, actualRadius - half), actualRadius + half, 96);
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshBasicMaterial({ color: accentColor, side: THREE.DoubleSide });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(0, y + 0.01, 0);
    group.add(mesh);
  }

  return group;
}

function pickTone(...statuses) {
  const list = statuses.filter(Boolean);
  if (!list.length) return "";
  if (list.includes("fails")) return "fails";
  if (list.includes("stale")) return "stale";
  if (list.includes("not run")) return "not run";
  if (list.includes("checked")) return "checked";
  return list[0];
}

function boxCorners(box) {
  const { min, max } = box;
  return [
    new THREE.Vector3(min.x, min.y, min.z),
    new THREE.Vector3(min.x, min.y, max.z),
    new THREE.Vector3(min.x, max.y, min.z),
    new THREE.Vector3(min.x, max.y, max.z),
    new THREE.Vector3(max.x, min.y, min.z),
    new THREE.Vector3(max.x, min.y, max.z),
    new THREE.Vector3(max.x, max.y, min.z),
    new THREE.Vector3(max.x, max.y, max.z),
  ];
}

function sweptArmBox(armBox, rig, sweptJoints) {
  if (!armBox || armBox.isEmpty() || !rig?.joints) return armBox;
  const corners = boxCorners(armBox);

  if (sweptJoints == null || sweptJoints.includes("base_yaw")) {
    const baseEntry = rig.joints.get("base_yaw");
    if (!baseEntry?.pivot) return armBox;
    const p = baseEntry.pivot.getWorldPosition(new THREE.Vector3());
    let r = 0;
    for (const c of corners) {
      const d = Math.hypot(c.x - p.x, c.z - p.z);
      if (d > r) r = d;
    }
    r *= 1.15; // room for perspective: the arm swings towards the camera
    const shoulderEntry = rig.joints.get("shoulder");
    const topY = (shoulderEntry?.pivot
      ? shoulderEntry.pivot.getWorldPosition(new THREE.Vector3()).y
      : p.y) + r;
    return new THREE.Box3(
      new THREE.Vector3(p.x - r, 0, p.z - r),
      new THREE.Vector3(p.x + r, topY, p.z + r)
    );
  }

  const box = armBox.clone();
  for (const name of sweptJoints) {
    const entry = rig.joints.get(name);
    if (!entry?.pivot) continue;
    const p = entry.pivot.getWorldPosition(new THREE.Vector3());
    let l = 0;
    for (const c of corners) {
      const d = p.distanceTo(c);
      if (d > l) l = d;
    }
    box.union(
      new THREE.Box3(
        new THREE.Vector3(p.x - l, p.y - l, p.z - l),
        new THREE.Vector3(p.x + l, p.y + l, p.z + l)
      )
    );
  }
  return box;
}

export function applyStage({ api, stage, rev, selectedIter, prevRev, animate }) {
  if (!api || !stage) return { tags: [], view: null };

  const doAnimate = Boolean(animate && api.tweens);
  api.tweens?.clear();
  api.rigs?.A?.reset();
  api.rigs?.B?.reset();

  if (api.overlayGroup) {
    while (api.overlayGroup.children.length) {
      const child = api.overlayGroup.children[0];
      api.overlayGroup.remove(child);
      disposeObject3D(child);
    }
  }

  resetArmMaterials(api.arms?.A);
  resetArmMaterials(api.arms?.B);

  const isRevStage = stage.key === "revision";
  const activeArm = rev === "B" ? api.arms?.B : api.arms?.A;
  const prevArm = prevRev && prevRev !== rev ? api.arms?.[prevRev] : null;
  const isCrossFade = doAnimate && !isRevStage && Boolean(prevArm && activeArm);

  if (api.arms?.A) {
    api.arms.A.root.visible = isRevStage || isCrossFade || rev === "A";
    api.arms.A.root.position.set(0, 0, isRevStage ? -11 : 0);
    api.arms.A.root.updateWorldMatrix(true, true);
  }
  if (api.arms?.B) {
    api.arms.B.root.visible = isRevStage || isCrossFade || rev === "B";
    api.arms.B.root.position.set(0, 0, isRevStage ? 11 : 0);
    api.arms.B.root.updateWorldMatrix(true, true);
  }

  if (isCrossFade) {
    setArmOpacity(prevArm, 1);
    setArmOpacity(activeArm, 0);
    activeArm.root.visible = true;
    api.tweens.add({
      duration: 0.8,
      from: 0,
      to: 1,
      onUpdate: (v) => {
        setArmOpacity(prevArm, 1 - v);
        setArmOpacity(activeArm, v);
      },
    });
  }

  if (api.build) {
    api.build.group.visible = !isRevStage;
    if (stage.key === "power" || stage.key === "copper") {
      api.build.highlight({ nets: POWER_NETS, flow: "power" });
    } else {
      api.build.clearHighlight();
    }
  }

  if (stage.key !== "fit") {
    api.setSweepTag?.(null);
  }

  const accentColor = api.theme?.accent ?? COLOURS.accent;
  const failedColor = api.theme?.failed ?? COLOURS.failed;
  const ringColor = api.theme?.ring ?? COLOURS.ringReq;

  const tags = [];
  let view = null;

  if (stage.key === "requirements") {
    const base = nodeWorldCenter(activeArm, "base_housing") ?? new THREE.Vector3(0, 0, 0);
    const reqFact = findFact(stage, "reach requirement");
    const reachFact = findFact(stage, "reach (tool");
    const reqVal = factVal(reqFact, rev);
    const reachVal = factVal(reachFact, rev);
    const rReq = typeof reqVal === "number" ? reqVal * ARM_SCALE : 0;
    const rReach = typeof reachVal === "number" ? reachVal * ARM_SCALE : 0;

    const rings = buildRingGroup(base.x, base.z, rReq, rReach, { ringColor, accentColor });
    api.overlayGroup?.add(rings);
    if (doAnimate) {
      rings.scale.set(0.001, 1, 0.001);
      api.tweens.add({
        duration: 0.9,
        from: 0.001,
        to: 1,
        ease: easeOutCubic,
        onUpdate: (s) => {
          rings.scale.set(s, 1, s);
        },
      });
    }

    if (rReq > 0 && reqFact) {
      const ang = Math.PI * 0.32;
      tags.push({
        id: "req-ring",
        world: new THREE.Vector3(base.x + Math.cos(ang) * rReq, 0.2, base.z + Math.sin(ang) * rReq),
        lines: [reqFact.label, formatFactValue(reqVal, reqFact.unit)],
        tone: "given",
      });
    }
    if (rReach > 0 && reachFact) {
      const ang = Math.PI * 0.14;
      tags.push({
        id: "reach-ring",
        world: new THREE.Vector3(base.x + Math.cos(ang) * rReach, 0.2, base.z + Math.sin(ang) * rReach),
        lines: [reachFact.label, formatFactValue(reachVal, reachFact.unit)],
        tone: factStatus(reachFact, rev) ?? "checked",
      });
    }

    const box = new THREE.Box3();
    if (activeArm) box.expandByObject(activeArm.root);
    const reachRadius = Math.max(rReq, rReach);
    if (reachRadius > 0) {
      box.expandByPoint(new THREE.Vector3(base.x - reachRadius, 0, base.z - reachRadius));
      box.expandByPoint(new THREE.Vector3(base.x + reachRadius, 0.2, base.z + reachRadius));
    }
    view = fitView(box, api.size, api.camera);
  } else if (stage.key === "sizing") {
    const tintJobs = [];
    for (const j of SIZING_JOINTS) {
      const f = findFact(stage, j.match);
      if (!f) continue;
      const v = factVal(f, rev);
      const st = factStatus(f, rev);
      const hex = st === "fails" ? failedColor : accentColor;
      const intensity = st === "fails" ? 0.85 : 0.6;
      if (doAnimate) {
        tintJobs.push({ node: j.node, hex, intensity });
      } else {
        tintArmNode(activeArm, j.node, hex, intensity);
      }
      const anchor = nodeWorldCenter(activeArm, j.node);
      if (anchor && typeof v === "number") {
        const pct = `${String(Math.round(v * 1000) / 10)}%`;
        tags.push({
          id: j.node,
          world: anchor.clone().add(new THREE.Vector3(0, j.lift, 0)),
          lines: [f.label, pct],
          tone: st ?? "checked",
        });
      }
    }
    if (doAnimate && tintJobs.length) {
      api.tweens.add({
        duration: 0.6,
        from: 0,
        to: 1,
        onUpdate: (amount) => {
          for (const job of tintJobs) {
            tintArmNode(activeArm, job.node, job.hex, job.intensity, amount);
          }
        },
      });
    }
    if (activeArm) {
      view = fitView(new THREE.Box3().setFromObject(activeArm.root), api.size, api.camera);
    }
  } else if (stage.key === "fit") {
    const list = stage.iterations ?? [];
    const hasIter = selectedIter != null && Boolean(list[selectedIter]);
    const rig = api.rigs?.[rev];
    const kin = api.kins?.[rev];
    const joints = hasIter ? fitJointsForIteration(list[selectedIter], selectedIter) : null;
    const plan = doAnimate && rig && kin ? sweepPlan(kin, joints) : [];
    const willSweep = plan.length > 0;

    const nodes = hasIter
      ? fitNodesForIteration(list[selectedIter], selectedIter)
      : willSweep
        ? []
        : FIT_ALL_NODES;
    const intensity = hasIter ? 0.8 : 0.55;
    if (doAnimate && nodes.length) {
      api.tweens.add({
        duration: 0.6,
        from: 0,
        to: 1,
        onUpdate: (amount) => {
          for (const n of nodes) tintArmNode(activeArm, n, accentColor, intensity, amount);
        },
      });
    } else {
      for (const n of nodes) tintArmNode(activeArm, n, accentColor, intensity);
    }
    if (activeArm) {
      const armBox = new THREE.Box3().setFromObject(activeArm.root);
      const sweptJoints = willSweep ? [...new Set(plan.map((s) => s.joint))] : null;
      const box = willSweep ? sweptArmBox(armBox, rig, hasIter ? sweptJoints : null) : armBox;
      view = fitView(box, api.size, api.camera);
    }
    if (willSweep) {
      playSweep({
        tweens: api.tweens,
        rig,
        plan,
        loop: true,
        onJoint: (name) => {
          const entry = rig.joints.get(name);
          const sweep = entry?.sweep ?? kin.joints?.find((j) => j.name === name)?.sweep;
          if (!entry || !sweep) return;
          const [lo, hi] = Array.isArray(sweep.clear_range) ? sweep.clear_range : [];
          const lines = [
            name.replace(/_/g, " "),
            `recorded clear ${String(lo)} to ${String(hi)} rad`,
            `${String(sweep.steps)} steps, ${String(sweep.clash_steps)} clash steps`,
          ];
          if (sweep.min_clearance_mm !== null && sweep.min_clearance_mm !== undefined) {
            lines.push(`min clearance ${String(sweep.min_clearance_mm)} mm`);
          }
          const world = entry.pivot
            .getWorldPosition(new THREE.Vector3())
            .add(new THREE.Vector3(0, 3, 0));
          api.setSweepTag?.({
            id: "sweep",
            world,
            lines,
            tone: sweep.clash_steps === 0 ? "checked" : "fails",
          });
        },
      });
    }
  } else if (stage.key === "stress") {
    const hasChecked = (stage.facts ?? []).some(
      (f) => f.status_a === "checked" || f.status_b === "checked"
    );
    const stressNodes = hasChecked ? STRESS_LINKS.map((l) => l.node) : [];
    if (doAnimate) {
      api.tweens.add({
        duration: 0.6,
        from: 0,
        to: 1,
        onUpdate: (amount) => {
          desaturateArm(activeArm, amount);
          for (const n of stressNodes) tintArmNode(activeArm, n, accentColor, 0.55, amount);
        },
      });
    } else {
      desaturateArm(activeArm);
      for (const n of stressNodes) tintArmNode(activeArm, n, accentColor, 0.55);
    }
    if (hasChecked) {
      for (const link of STRESS_LINKS) {
        const stressFact = findFact(stage, link.stressMatch);
        const fosFact = findFact(stage, link.fosMatch);
        const stressVal = factVal(stressFact, rev);
        const fosVal = factVal(fosFact, rev);
        const anchor = nodeWorldCenter(activeArm, link.node);
        if (anchor && (stressVal != null || fosVal != null)) {
          const fosSt = factStatus(fosFact, rev);
          const below = link.node === "forearm"; // the two links sit side by side: one label above, one below
          tags.push({
            id: `stress-${link.node}`,
            world: below ? anchor.clone().add(new THREE.Vector3(0, -2.5, 0)) : anchor.clone().add(new THREE.Vector3(0, 2.5, 0)),
            ...(below ? { place: "below" } : {}),
            lines: [
              link.title,
              `${formatFactValue(stressVal, stressFact?.unit ?? "MPa")} · FoS ${formatValue(fosVal)}`,
            ],
            tone: fosSt === "fails" ? "fails" : "checked",
          });
        }
      }
    }
    if (activeArm) {
      view = fitView(new THREE.Box3().setFromObject(activeArm.root), api.size, api.camera);
    }
  } else if (stage.key === "power") {
    const holdFact = findFact(stage, "holding current");
    const fuseFact = findFact(stage, "fuse hold");
    const holdVal = factVal(holdFact, rev);
    const fuseVal = factVal(fuseFact, rev);
    if (holdFact || fuseFact) {
      tags.push({
        id: "power-board",
        world: BOARD_POS.clone().add(new THREE.Vector3(0, 1.5, 0)),
        lines: [
          `${holdFact?.label ?? ""}: ${formatFactValue(holdVal, holdFact?.unit)}`,
          `${fuseFact?.label ?? ""}: ${formatFactValue(fuseVal, fuseFact?.unit)}`,
        ],
        tone: factStatus(holdFact, rev) ?? "checked",
      });
    }
    const box = new THREE.Box3();
    if (activeArm) box.expandByObject(activeArm.root);
    if (api.build?.group) {
      api.build.group.updateWorldMatrix(true, true);
      box.expandByObject(api.build.group);
    }
    view = fitView(box, api.size, api.camera);
  } else if (stage.key === "copper") {
    const portW = findFact(stage, "per-port track width");
    const portR = findFact(stage, "per-port track rise");
    const trunkW = findFact(stage, "input trunk track width");
    const trunkR = findFact(stage, "input trunk track rise");

    if (api.build) {
      const portFrame = api.build.frameOf(PORT_REFS);
      const trunkFrame = api.build.frameOf(TRUNK_REFS);
      if (portW || portR) {
        tags.push({
          id: "copper-port",
          world: new THREE.Vector3(BOARD_POS.x + portFrame.x, 1.0, BOARD_POS.z + portFrame.z),
          lines: [
            portW ? `${portW.label}: ${formatFactValue(factVal(portW, rev), portW.unit)}` : "",
            portR ? `${portR.label}: ${formatFactValue(factVal(portR, rev), portR.unit)}` : "",
          ].filter(Boolean),
          tone: pickTone(factStatus(portW, rev), factStatus(portR, rev)),
        });
      }
      if (trunkW || trunkR) {
        tags.push({
          id: "copper-trunk",
          world: new THREE.Vector3(BOARD_POS.x + trunkFrame.x, 1.0, BOARD_POS.z + trunkFrame.z),
          lines: [
            trunkW ? `${trunkW.label}: ${formatFactValue(factVal(trunkW, rev), trunkW.unit)}` : "",
            trunkR ? `${trunkR.label}: ${formatFactValue(factVal(trunkR, rev), trunkR.unit)}` : "",
          ].filter(Boolean),
          tone: pickTone(factStatus(trunkW, rev), factStatus(trunkR, rev)),
        });
      }
      const frame = api.build.frameOf(COPPER_REFS);
      const target = new THREE.Vector3(BOARD_POS.x + frame.x, 0.1, BOARD_POS.z + frame.z);
      const dist = Math.max(5.5, frame.size * 2.4 + 3.4);
      const dir = new THREE.Vector3(0.45, 0.72, 0.53).normalize();
      view = { pos: target.clone().add(dir.multiplyScalar(dist)), target };
    }
  } else if (stage.key === "revision") {
    const servosFact = findFact(stage, "servos");
    const massFact = findFact(stage, "moving mass");
    const bomFact = findFact(stage, "bom total");

    const box = new THREE.Box3();
    for (const id of ["A", "B"]) {
      const zPos = id === "A" ? -11 : 11;
      const arm = api.arms?.[id];
      let anchor = new THREE.Vector3(18, 13.5, zPos);
      if (arm) {
        const armBox = new THREE.Box3().setFromObject(arm.root);
        if (!armBox.isEmpty()) {
          box.union(armBox);
          const c = armBox.getCenter(new THREE.Vector3());
          anchor = id === "B"
            ? new THREE.Vector3(c.x, 0, armBox.max.z + 1.5)
            : new THREE.Vector3(c.x, armBox.max.y + 1.8, c.z);
        }
      }
      tags.push({
        id: `rev-${id}`,
        world: anchor,
        ...(id === "B" ? { place: "below" } : {}),
        ...(doAnimate ? { delay: 1.4 } : {}),
        lines: [
          `Rev ${id}`,
          servosFact ? formatValue(factVal(servosFact, id)) : "",
          massFact ? `${massFact.label}: ${formatFactValue(factVal(massFact, id), massFact.unit)}` : "",
          bomFact ? `${bomFact.label}: ${formatFactValue(factVal(bomFact, id), bomFact.unit)}` : "",
        ].filter(Boolean),
        tone: "neutral",
      });
    }
    view = fitView(box, api.size, api.camera);

    if (doAnimate) {
      if (api.arms?.A) {
        api.arms.A.root.position.set(0, 0, 0);
        setArmOpacity(api.arms.A, 1);
      }
      if (api.arms?.B) {
        api.arms.B.root.position.set(0, 0, 0);
        setArmOpacity(api.arms.B, 0);
      }
      api.tweens.add({
        duration: 1.4,
        from: 0,
        to: 1,
        onUpdate: (v) => {
          if (api.arms?.A) api.arms.A.root.position.z = -11 * v;
          if (api.arms?.B) {
            api.arms.B.root.position.z = 11 * v;
            setArmOpacity(api.arms.B, v);
          }
        },
      });
    }
  }

  return { tags, view };
}
