import { describe, expect, it } from "vitest";
import { glowOf } from "./glow.js";

const facts = {
  "way battery, up": { look: true, glow: { name: "battery", kind: "power", flows: true, need: ["main_board", "battery connector"], touches: ["Socket, up", "Battery, up"] } },
  "way battery, low": { look: true, glow: { name: "battery", kind: "power", flows: true, need: ["main_board", "battery connector"], touches: ["Socket, low", "Battery, low"] } },
  "way sim, up": { look: true, glow: { name: "sim", kind: "data", touches: ["Ribbon, up"] } },
};
const deviceOf = (u) => (u.endsWith("up") ? "Upper phone" : "Lower phone");
const row = (state, says) => ({ key: "k", state, need: { what: "power", module: "main_board", by: "battery connector", device: "Upper phone" }, join: { a: "Router adapter 12 V", b: "Main board", says } });

describe("the glow", () => {
  it("is dark while there is nothing to say", () => {
    expect(glowOf({ facts, rows: [], deviceOf })).toEqual({ ways: [], marks: [], key: [], assumed: false });
  });
  it("lights the ways of a chosen part, and runs only where the direction is known", () => {
    expect(glowOf({ facts, looked: new Set(["Battery, up"]) }).ways).toEqual([{ unit: "way battery, up", kind: "power", mode: "flow" }]);
    expect(glowOf({ facts, looked: new Set(["Ribbon, up"]) }).ways).toEqual([{ unit: "way sim, up", kind: "data", mode: "still" }]);
  });
  it("runs every supply when the power is switched on", () => {
    expect(glowOf({ facts, power: true }).ways.map((w) => [w.unit, w.mode])).toEqual([["way battery, up", "flow"], ["way battery, low", "flow"]]);
  });
  it("burns red up to the contact a refused supply would reach, in that device only, also with the power on", () => {
    const got = glowOf({ facts, rows: [row("refused", "would destroy it: 12 V")], power: true, deviceOf });
    expect(got.ways.find((w) => w.unit === "way battery, up")).toEqual({ unit: "way battery, up", kind: "refused", mode: "burn" });
    expect(got.ways.find((w) => w.unit === "way battery, low").mode).toBe("flow");
    expect(got.marks).toEqual([{ unit: "Socket, up", kind: "refused", says: "would destroy it: 12 V" }]);
    expect(got.key).toContainEqual(["refused", "would destroy it"]);
  });
  it("turns calm once the missing piece is between them", () => {
    expect(glowOf({ facts, rows: [row("not_known", "would fit")], deviceOf })).toMatchObject({ ways: [{ unit: "way battery, up", kind: "power", mode: "still" }], marks: [] });
  });
  it("shows one open question at its place", () => {
    expect(glowOf({ facts, question: { units: ["Socket, low"], says: "Does it start?" } }).marks).toEqual([{ unit: "Socket, low", kind: "question", says: "Does it start?" }]);
  });
});
