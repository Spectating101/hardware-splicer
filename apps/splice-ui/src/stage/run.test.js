import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { at, countsAt, lengthOf, momentAt, moves, now, sweepOf, turnOf, wayOf } from "./run.js";

// by hand, in the form HS gives: a motor on a bare adapter runs one way, meets the end and stands there with the current of a held motor
const bare = { device: "old printer", module: "slide", state: "one_way", says: "It runs one way, meets the end and stands there.", figures: { travel_mm: [323, 380] }, tracks: { position_mm: [[0, 0], [0.1, 20], [0.8, 323], [3, 323]], current_a: [[0, 0.5], [0.2, 0.15], [0.8, 0.15], [0.82, 0.5], [3, 0.5]] }, loops: false, assumed: ["its speed"], next: { need: "its own board", piece: "Driver board", says: "To turn round it needs a driver." } };
const driven = { ...bare, state: "blind", tracks: { position_mm: [[0, 0], [1, 380], [2, 0]] }, loops: true };

describe("what HS worked out, played as it stands", () => {
  it("goes straight from point to point, and the last value stays", () => {
    expect([at(bare.tracks.position_mm, -1), at(bare.tracks.position_mm, 0.05), at(bare.tracks.position_mm, 99), at([], 1), at(undefined, 1)]).toEqual([0, 10, 323, null, null]);
  });
  it("runs once and then stands at the end with its current, unless HS says that it repeats", () => {
    expect(lengthOf(bare)).toBe(3);
    expect(now(bare, 60)).toEqual({ t: 3, position: 323, turns: null, current: 0.5, done: true });
    expect(now(driven, 2.5)).toMatchObject({ position: 190, done: false });
    expect(now(driven, 2.5).current).toBeNull();
  });
  it("moves nothing HS does not say moves", () => {
    expect([bare, driven, { ...bare, state: "still" }, { ...bare, state: "refused" }, { ...bare, tracks: {} }, null].map(moves)).toEqual([true, true, false, false, false, false]);
  });
  it("lets the end HS gives be the end of the way in the model, though such a device may be longer", () => { expect(wayOf(bare)).toBe(323); });
  it("counts along only where HS says that it is counted, once for each strip it may be", () => {
    const counted = { ...bare, state: "counted", figures: { strips: [{ per_inch: 600, counts: 7630 }, { per_inch: 720, counts: 9156 }] } };
    expect(countsAt(counted, 161.5)).toEqual([{ per_inch: 600, count: 3815 }, { per_inch: 720, count: 4578 }]);
    expect([countsAt(bare, 100), countsAt({ ...counted, state: "blind" }, 100), countsAt(counted, null)]).toEqual([[], [], []]);
  });
});

describe("the clip as the guide of all that moves along", () => {
  const clip = (values, times) => new THREE.AnimationClip("c", -1, [new THREE.VectorKeyframeTrack("Belt.position", [0, 4], [0, 0, 0, 0.01, 0, 0]), new THREE.VectorKeyframeTrack("Slide.position", times, values.flatMap((x) => [x, 5, 0]))]);
  it("finds the moment at which the furthest going body stands at a place", () => {
    const sweep = sweepOf(clip([0.1, 0.3, 0.2, 0, 0.1, 0.4, 0.1], [0, 1, 2, 3, 4, 5, 6])); // the way from one end to the other begins at 3 s
    expect([momentAt(sweep, 0), momentAt(sweep, 0.25), momentAt(sweep, 1), momentAt(sweep, 7)].map((t) => Number(t.toFixed(3)))).toEqual([3, 4, 5, 5]);
  });
  it("takes the way back where the clip only has that one whole", () => {
    const sweep = sweepOf(clip([0.4, 0.2, 0, 0.2], [0, 1, 2, 3]));
    expect([momentAt(sweep, 0), momentAt(sweep, 0.5), momentAt(sweep, 1)]).toEqual([2, 1, 0]);
  });
  it("has no guide where nothing goes anywhere", () => { expect(sweepOf(clip([0.2, 0.2], [0, 1]).clone().tracks.length ? new THREE.AnimationClip("r", 1, [new THREE.QuaternionKeyframeTrack("W.quaternion", [0, 1], [0, 0, 0, 1, 0, 1, 0, 0])]) : null)).toBeNull(); });
  it("turns a motor without a way by HS's turns, not by the clip's own pace", () => {
    const quarter = [0, 1, 2, 3, 4, 5, 6, 7, 8].flatMap((n) => [0, 0, Math.sin((n * Math.PI) / 4), Math.cos((n * Math.PI) / 4)]); // a quarter turn a step, a second each
    const moment = turnOf(new THREE.AnimationClip("m", -1, [new THREE.QuaternionKeyframeTrack("Shaft.quaternion", [0, 1, 2, 3, 4, 5, 6, 7, 8], quarter)]));
    expect([moment(0), moment(0.125), moment(0.75), moment(1.25)].map((t) => Number(t.toFixed(3)))).toEqual([0, 0.5, 3, 1]);
    const run = { state: "turns", tracks: { turns: [[0, 0], [1, 1]] }, loops: true }; expect(moves(run)).toBe(true); expect(now(run, 5.5).turns).toBeCloseTo(0.5);
    expect(turnOf(new THREE.AnimationClip("n", 1, []))).toBeNull();
  });
});
