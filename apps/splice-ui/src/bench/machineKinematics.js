import * as THREE from "three";
import { easeInOutCubic } from "./machineMotion.js";

const SWEEP_SPEED_RAD_S = 1.6;
const MIN_LEG_DURATION = 0.35;
const MAX_LEG_DURATION = 1.6;

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

export function rigArm(arm, kin) {
  if (!arm) return null;
  if (arm.rig) return arm.rig;

  const joints = new Map();
  const angles = new Map();

  const world = arm.nodes?.get("world") ?? arm.nodes?.get("base_housing")?.parent ?? null;

  if (world && Array.isArray(kin?.joints)) {
    world.updateWorldMatrix(true, true);
    let parentPivot = world;

    for (const joint of kin.joints) {
      if (!joint || !joint.name) continue;

      const [px = 0, py = 0, pz = 0] = Array.isArray(joint.point_mm) ? joint.point_mm : [];
      const [ax = 0, ay = 0, az = 1] = Array.isArray(joint.axis) ? joint.axis : [];
      const point = new THREE.Vector3(px, py, pz);
      const axis = new THREE.Vector3(ax, ay, az);
      if (axis.lengthSq() > 0) axis.normalize();

      const pivot = new THREE.Group();
      pivot.name = `pivot_${joint.name}`;
      pivot.position.copy(point);
      world.add(pivot);

      if (parentPivot !== world) {
        parentPivot.attach(pivot);
      } else {
        pivot.updateWorldMatrix(false, true);
      }

      const linkNodes = kin.links?.[joint.child];
      if (Array.isArray(linkNodes)) {
        for (const nodeName of linkNodes) {
          const node = arm.nodes?.get(nodeName);
          if (!node) continue;
          pivot.attach(node);
        }
      }

      const lower = typeof joint.lower === "number" && Number.isFinite(joint.lower) ? joint.lower : -Infinity;
      const upper = typeof joint.upper === "number" && Number.isFinite(joint.upper) ? joint.upper : Infinity;

      joints.set(joint.name, {
        pivot,
        axis,
        lower,
        upper,
        sweep: joint.sweep ?? null,
        point,
      });
      angles.set(joint.name, 0);
      parentPivot = pivot;
    }
  }

  function setAngle(name, rad) {
    const entry = joints.get(name);
    if (!entry) return;
    const clamped = clamp(rad, entry.lower, entry.upper);
    entry.pivot.quaternion.setFromAxisAngle(entry.axis, clamped);
    angles.set(name, clamped);
    return clamped;
  }

  function reset() {
    for (const name of joints.keys()) {
      setAngle(name, 0);
    }
  }

  function angle(name) {
    return angles.get(name) ?? 0;
  }

  const rig = { joints, setAngle, reset, angle };
  arm.rig = rig;
  return rig;
}

export function sweepPlan(kin, names) {
  if (!Array.isArray(kin?.joints)) return [];

  const allowed = names != null ? new Set(names) : null;
  const segments = [];

  for (const joint of kin.joints) {
    if (!joint || !joint.name) continue;
    if (allowed && !allowed.has(joint.name)) continue;

    const cr = joint.sweep?.clear_range;
    if (!Array.isArray(cr) || cr.length < 2) continue;

    let [lo, hi] = cr;
    if (typeof lo !== "number" || typeof hi !== "number" || !Number.isFinite(lo) || !Number.isFinite(hi)) {
      continue;
    }

    if (typeof joint.lower === "number" && Number.isFinite(joint.lower)) {
      lo = Math.max(lo, joint.lower);
    }
    if (typeof joint.upper === "number" && Number.isFinite(joint.upper)) {
      hi = Math.min(hi, joint.upper);
    }
    if (lo > hi) continue;

    const home = clamp(0, lo, hi);
    const waypoints = [home, lo, hi, home];

    for (let i = 0; i < waypoints.length - 1; i++) {
      const from = waypoints[i];
      const to = waypoints[i + 1];
      if (from === to) continue;
      const duration = clamp(Math.abs(to - from) / SWEEP_SPEED_RAD_S, MIN_LEG_DURATION, MAX_LEG_DURATION);
      segments.push({ joint: joint.name, from, to, duration });
    }
  }

  return segments;
}

export function playSweep({ tweens, rig, plan, onJoint, loop } = {}) {
  if (!tweens || !rig || !Array.isArray(plan) || plan.length === 0) {
    return () => {};
  }

  let stopped = false;
  let handle = null;
  let lastJoint = null;

  function startSegment(index) {
    if (stopped) return;
    if (index >= plan.length) {
      if (loop) {
        lastJoint = null;
        startSegment(0);
      } else {
        handle = null;
      }
      return;
    }

    const seg = plan[index];
    if (seg.joint !== lastJoint) {
      lastJoint = seg.joint;
      onJoint?.(seg.joint);
      if (stopped) return;
    }

    handle = tweens.add({
      duration: seg.duration,
      from: seg.from,
      to: seg.to,
      ease: easeInOutCubic,
      onUpdate: (v) => {
        if (stopped) return;
        rig.setAngle(seg.joint, v);
      },
      onDone: () => {
        handle = null;
        if (stopped) return;
        startSegment(index + 1);
      },
    });
  }

  startSegment(0);

  return function stop() {
    stopped = true;
    if (handle) {
      handle.remove();
      handle = null;
    }
  };
}
