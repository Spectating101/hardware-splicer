import { describe, expect, it } from "vitest";
import { acting, didAt, runsOf, signalsAt, stepsAt, turning, turnsAt } from "./program.js";

const tracks = { motor: { steps: [[0, 0], [2, 1], [4, 0], [6, 1], [7, 0]], half_steps: [[0, 0], [2, 0], [4, 400], [6, 400], [7, 600]], lost_steps: 0 }, coil_1: { steps: [[0, 0], [2, 1]] }, camera: { steps: [[0, 0], [5, 1], [5.1, 0], [8, 1]] } };
const round = { rule: "r1", seconds: 9, hs_did: [{ t: 2, what: "start pressed" }], tracks }; const stop = { ...round, rule: "r3", hs_did: [{ t: 3, what: "stop pressed" }] };
const playback = { ran: true, runs: [round, { ...round, rule: "r2" }, stop], rules: [{ id: "r1", played: [0] }, { id: "r2", played: [1] }, { id: "r3", played: [2] }, { id: "r4", played: [] }],
  signals: { motor: { body: "acts", says: "the motor", bodies: ["motor"], half_steps_a_turn: { value: 4000, basis: "the seller's gear" }, shares_bodies_with: ["coil_1"] }, coil_1: { body: "acts", says: "coil 1" }, camera: { body: "acts", says: "the camera's key", bodies: [] }, start: { body: "reads", says: "start" } } };

describe("what a machine does by its own program", () => {
  it("shows a run once, whatever number of rules stands on it", () => { expect(runsOf(playback).map((r) => r.rules)).toEqual([["r1", "r2"], ["r3"]]); expect(runsOf({ ran: false, why: "no run" })).toEqual([]); });
  it("holds a signal until its next entry, and counts how often it has come", () => {
    expect(signalsAt(round, 5.05).camera).toEqual({ on: true, count: 1, of: 2 }); expect(signalsAt(round, 6.5)).toMatchObject({ motor: { on: true, count: 2, of: 2 }, camera: { on: false, count: 1, of: 2 } }); expect(signalsAt(round, 1).motor).toEqual({ on: false, count: 0, of: 2 });
  });
  it("turns only by the engine's half steps and the gear the design names", () => {
    expect(stepsAt(round, "motor", 3)).toBe(200); expect(stepsAt(round, "motor", 5)).toBe(400); expect(stepsAt(round, "motor", 99)).toBe(600); expect(turnsAt(playback, round, 4)).toBeCloseTo(0.1); expect(turning(playback)).toEqual({ name: "motor", per_turn: 4000, basis: "the seller's gear" });
    expect(stepsAt(round, "camera", 3)).toBeNull(); const blind = { ...playback, signals: { ...playback.signals, motor: { body: "acts" } } }; expect(turnsAt(blind, round, 4)).toBeNull();
  });
  it("names what acts, not the coils behind it, and what HS has just done", () => { expect(acting(playback).map((a) => a.says)).toEqual(["the motor", "the camera's key"]); expect(didAt(round, 2.5)).toEqual(["start pressed"]); expect(didAt(round, 4)).toEqual([]); });
});
