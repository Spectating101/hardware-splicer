import { describe, expect, it, vi } from "vitest";
import * as THREE from "three";
import { createTweens } from "./machineMotion.js";
import { playSweep, rigArm, sweepPlan } from "./machineKinematics.js";

function makeArm() {
  const world = new THREE.Group();
  world.name = "world";

  const turntable = new THREE.Mesh();
  turntable.name = "turntable";
  turntable.position.set(10, 0, 0);
  world.add(turntable);

  const upperArm = new THREE.Mesh();
  upperArm.name = "upper_arm";
  upperArm.position.set(20, 0, 0);
  world.add(upperArm);

  const nodes = new Map([
    ["world", world],
    ["turntable", turntable],
    ["upper_arm", upperArm],
  ]);

  return { root: world, nodes };
}

function makeKin() {
  return {
    schema: "hardware_splicer.arm_kinematics.v1",
    rev: "A",
    units: "mm, radians",
    frame: "GLB/URDF world, Z up",
    joints: [
      {
        name: "base_yaw",
        parent: "base_link",
        child: "turntable_link",
        point_mm: [0, 0, 0],
        axis: [0, 0, 1],
        lower: -Math.PI,
        upper: Math.PI,
        sweep: { clear_range: [-1.2, 1.2], steps: 31, clash_steps: 0 },
      },
      {
        name: "shoulder",
        parent: "turntable_link",
        child: "upper_arm_link",
        point_mm: [0, 0, 5],
        axis: [0, 1, 0],
        lower: -1.5,
        upper: 0.5,
        sweep: { clear_range: [-1.0, 0.2], steps: 31, clash_steps: 0 },
      },
    ],
    links: {
      turntable_link: ["turntable"],
      upper_arm_link: ["upper_arm"],
    },
  };
}

function worldPos(node) {
  return node.getWorldPosition(new THREE.Vector3());
}

describe("rigArm", () => {
  it("moves turntable and chained upper_arm when base_yaw rotates, and reset restores world positions", () => {
    const arm = makeArm();
    const kin = makeKin();
    const turntable = arm.nodes.get("turntable");
    const upperArm = arm.nodes.get("upper_arm");

    const origTurntable = worldPos(turntable);
    const origUpperArm = worldPos(upperArm);

    const rig = rigArm(arm, kin);
    expect(rigArm(arm, kin)).toBe(rig);
    expect(arm.rig).toBe(rig);

    rig.setAngle("base_yaw", Math.PI / 2);

    const ttPos = worldPos(turntable);
    expect(ttPos.x).toBeCloseTo(0, 5);
    expect(ttPos.y).toBeCloseTo(10, 5);
    expect(ttPos.z).toBeCloseTo(0, 5);

    const uaPos = worldPos(upperArm);
    expect(uaPos.distanceTo(origUpperArm)).toBeGreaterThan(1);
    expect(uaPos.x).toBeCloseTo(0, 5);
    expect(uaPos.y).toBeCloseTo(20, 5);
    expect(uaPos.z).toBeCloseTo(0, 5);

    rig.reset();
    expect(rig.angle("base_yaw")).toBe(0);
    expect(rig.angle("shoulder")).toBe(0);

    const resetTt = worldPos(turntable);
    const resetUa = worldPos(upperArm);
    expect(resetTt.distanceTo(origTurntable)).toBeLessThan(1e-5);
    expect(resetUa.distanceTo(origUpperArm)).toBeLessThan(1e-5);
  });

  it("clamps setAngle to joint [lower, upper] limits and ignores missing joints or nodes", () => {
    const arm = makeArm();
    const kin = makeKin();
    kin.links.turntable_link = ["turntable", "missing_node"];

    const rig = rigArm(arm, kin);

    rig.setAngle("shoulder", 5);
    expect(rig.angle("shoulder")).toBe(0.5);

    rig.setAngle("shoulder", -5);
    expect(rig.angle("shoulder")).toBe(-1.5);

    expect(() => rig.setAngle("nonexistent", 1)).not.toThrow();
    expect(rig.angle("nonexistent")).toBe(0);
  });
});

describe("sweepPlan", () => {
  it("respects clear_range, duration clamps, and skips zero-length legs", () => {
    const kin = makeKin();
    const plan = sweepPlan(kin);

    expect(plan.map((s) => s.joint)).toEqual([
      "base_yaw",
      "base_yaw",
      "base_yaw",
      "shoulder",
      "shoulder",
      "shoulder",
    ]);

    for (const seg of plan) {
      const joint = kin.joints.find((j) => j.name === seg.joint);
      const [lo, hi] = joint.sweep.clear_range;
      expect(seg.from).toBeGreaterThanOrEqual(lo);
      expect(seg.from).toBeLessThanOrEqual(hi);
      expect(seg.to).toBeGreaterThanOrEqual(lo);
      expect(seg.to).toBeLessThanOrEqual(hi);
      expect(seg.from).not.toBe(seg.to);
      expect(seg.duration).toBeGreaterThanOrEqual(0.35);
      expect(seg.duration).toBeLessThanOrEqual(1.6);
    }

    // Short leg: shoulder 0.2 -> 0 is 0.2 / 1.6 = 0.125s, clamped up to 0.35s
    expect(plan.at(-1)).toEqual({ joint: "shoulder", from: 0.2, to: 0, duration: 0.35 });

    // Long leg and zero-length leg skipping
    const wideKin = {
      joints: [
        {
          name: "gripper",
          lower: 0,
          upper: 3.0,
          sweep: { clear_range: [0, 3.0] },
        },
      ],
    };
    const widePlan = sweepPlan(wideKin);
    expect(widePlan).toEqual([
      { joint: "gripper", from: 0, to: 3.0, duration: 1.6 },
      { joint: "gripper", from: 3.0, to: 0, duration: 1.6 },
    ]);

    // Filtering by names
    const onlyShoulder = sweepPlan(kin, ["shoulder"]);
    expect(onlyShoulder.every((s) => s.joint === "shoulder")).toBe(true);
    expect(onlyShoulder.length).toBe(3);
  });
});

describe("playSweep", () => {
  it("ends at angle 0 after ticking through and fires onJoint in chain order", () => {
    const arm = makeArm();
    const kin = makeKin();
    const rig = rigArm(arm, kin);
    const plan = sweepPlan(kin);
    const tweens = createTweens();
    const seen = [];

    playSweep({
      tweens,
      rig,
      plan,
      onJoint: (name) => seen.push(name),
    });

    let ticks = 0;
    while (tweens.active && ticks < 200) {
      tweens.tick(0.2);
      ticks += 1;
    }

    expect(tweens.active).toBe(false);
    expect(seen).toEqual(["base_yaw", "shoulder"]);
    expect(rig.angle("base_yaw")).toBeCloseTo(0, 6);
    expect(rig.angle("shoulder")).toBeCloseTo(0, 6);
  });

  it("stop() removes only its own tweens and leaves other tweens alone", () => {
    const arm = makeArm();
    const kin = makeKin();
    const rig = rigArm(arm, kin);
    const plan = sweepPlan(kin);
    const tweens = createTweens();

    let otherValue = 0;
    const otherDone = vi.fn();
    tweens.add({
      duration: 2,
      from: 0,
      to: 10,
      onUpdate: (v) => {
        otherValue = v;
      },
      onDone: otherDone,
    });

    const stop = playSweep({ tweens, rig, plan, loop: true });

    tweens.tick(0.2);
    stop();

    const frozenAngle = rig.angle("base_yaw");
    expect(tweens.active).toBe(true);

    tweens.tick(2.5);
    expect(otherValue).toBe(10);
    expect(otherDone).toHaveBeenCalledTimes(1);
    expect(rig.angle("base_yaw")).toBe(frozenAngle);
    expect(tweens.active).toBe(false);
  });
});
