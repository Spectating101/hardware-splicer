import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { between, cornerNear, edgesOf, planeOf, said, stepOf } from "./tools3d.js";

const v = (...p) => new THREE.Vector3(...p);
const box = new THREE.Box3(v(0, 0, 0), v(0.1, 0.04, 0.06));

describe("the tools over a model", () => {
  it("say a length as finely as it matters", () => {
    expect([said(0.0143), said(0.00305), said(1.24), said(-0.05)]).toEqual(["14.3 mm", "3.05 mm", "1,240 mm", "50.0 mm"]);
  });

  it("know a file in millimetres from one in metres", () => {
    expect([said(372 * stepOf(372)), said(0.1605 * stepOf(0.1605)), said(between(v(0, 0, 0), v(25, 0, 0), stepOf(372)).whole)]).toEqual(["372.0 mm", "160.5 mm", "25.0 mm"]);
  });

  it("cut away the share asked for, from either end, and nothing at none", () => {
    const keeps = (how, x) => planeOf(box, { axis: "x", ...how }).distanceToPoint(v(x, 0, 0)) >= 0;
    expect([keeps({ k: 0.25 }, 0.074), keeps({ k: 0.25 }, 0.076)]).toEqual([true, false]);
    expect([keeps({ k: 0.25, flip: true }, 0.024), keeps({ k: 0.25, flip: true }, 0.026)]).toEqual([false, true]);
    expect([keeps({ k: 0 }, 0.1), keeps({ k: 0, flip: true }, 0)]).toEqual([true, true]);
  });

  it("take the corner only where the finger is near one", () => {
    expect([cornerNear([[0, 0], [100, 0], [50, 80]], [96, 5]), cornerNear([[0, 0], [100, 0], [50, 80]], [50, 30])]).toEqual([1, null]);
  });

  it("measure straight and along each way", () => {
    expect(between(v(0, 0, 0), v(0.03, 0.04, 0))).toEqual({ whole: 0.05, x: 0.03, y: 0.04, z: 0 });
  });

  it("measure along the edges on the side of the person, each as long as the box", () => {
    for (const from of [v(1, 1, 1), v(-1, 1, -1)]) for (const [way, a, b] of edgesOf(box, from)) expect(a.distanceTo(b)).toBeCloseTo(box.max[way] - box.min[way]);
    expect(edgesOf(box, v(1, 1, 1))[0][1].z).toBeGreaterThan(0.06);
    expect(edgesOf(box, v(1, 1, -1))[0][1].z).toBeLessThan(0);
  });
});
