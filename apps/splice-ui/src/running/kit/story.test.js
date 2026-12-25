import { describe, expect, it } from "vitest";
import { edges, line, moments, opening, orders, over, pace, step } from "./story.js";

const play = { signals: { relay: { kind: "output" }, start: { kind: "event" }, amps: { kind: "quantity" } } };
const run = { seconds: 12, hs_did: [{ t: 2, what: "start pressed" }], tracks: { relay: { steps: [[0, 0], [2.04, 1], [3.05, 0]] }, start: { steps: [[0, 0], [2, 1], [2.3, 0]] }, amps: { line: [[0, 0], [3, 0.6], [5, 0.2]] } }, faults: [] };

describe("a run as a story", () => {
  it("holds a step until the next, and goes straight along a line", () => {
    expect([0, 2.03, 2.04, 3.04, 3.05, 99].map((t) => step(run, "relay", t))).toEqual([0, 0, 1, 1, 0, 0]);
    expect(line(run, "amps", 1.5)).toBeCloseTo(0.3);
    expect(line(run, "amps", 99)).toBe(0.2);
    expect([step(run, "nothing", 1), line(run, "nothing", 1)]).toEqual([0, 0]);
  });
  it("knows the orders of the program apart from the hands that press", () => {
    expect(orders(play, run)).toEqual([2.04, 3.05]);
    expect(edges(run, "start")).toEqual([[2, 1], [2.3, 0]]);
    expect(moments(run)[0]).toBe(2);
    expect(opening(run)).toBeCloseTo(1.15);
  });
  it("slows down at an order, and hurries through an empty stretch only while nobody has touched it", () => {
    expect(pace(play, run, 3.05)).toBeCloseTo(0.05);
    expect(pace(play, run, 9)).toBe(1);
    expect(pace(play, run, 9, true)).toBeGreaterThan(5);
    expect(pace(play, run, 3.05, true)).toBeCloseTo(0.05);
  });
  it("slows down at a fault, and does not play what HS jumped over", () => {
    const broke = { ...run, faults: [{ t: 7, says: "too late" }, { t: null }], skipped: [[8, 11]] };
    expect(pace(play, broke, 7)).toBeCloseTo(0.05);
    expect([over(broke, 7.9), over(broke, 8.5), over(broke, 11)]).toEqual([7.9, 11, 11]);
  });
});
