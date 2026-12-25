import { describe, expect, it } from "vitest";
import { figures, first, offersFor, powerOf } from "./offers.js";

const printer = { key: "a", name: "old printer", modules: [{ id: "axis", name: "Slide: rod, belt" }, { id: "supply", name: "Power supply", offers: [{ what: "power", by: "output plug" }] }] };
const router = { key: "b", name: "old router", modules: [{ id: "brick", name: "Mains adapter", offers: [{ what: "data", by: "x" }, { what: "power", by: "round plug" }] }] };
const row = { key: "n:1", need: { what: "power", device: "old printer", module: "axis", by: "two wires", figures: { v: [12, 24], a_max: 1.1 }, sources: [
  { name: "Power supply of old printer", state: "refused", why: "it asks 12 to 24 V and is given 42 V; only one that never gives more may be joined. Missing: a converter", gives_v: 42 }, { name: "Mains adapter of old router", state: "not_known", why: "the voltage fits", gives_v: 12 }, { name: "Something nobody drew of old router", state: "fits" }] } };

describe("what stands beside a part", () => {
  it("is the map's figures, and nothing where the map has none", () => {
    expect([figures({ v: [12, 24], a_max: 1.1 }), figures({ v: 5 }), figures({ v: [5, 5], a: [1, 2] }), figures()]).toEqual(["12 to 24 V, up to 1.1 A", "5 V", "5 V, up to 2 A", ""]); expect([figures({ v: [22, 42], a_max: [0.455, 1.094] }), figures({ a_max: [1, 1] }), figures({ a: [0.0021, 0.0035] })]).toEqual(["22 to 42 V, 0.46 to 1.09 A by model", "up to 1 A", "up to 0.0035 A"]);
  });
  it("offers what is on the stage, what HS does not refuse first, with the contact it is given at", () => {
    expect(offersFor(row, [printer, router]).map((o) => [o.key, o.part, o.by, o.state, o.own])).toEqual([["b", "brick", "round plug", "not_known", false], ["a", "supply", "output plug", "refused", true]]);
    expect(offersFor(row, [printer]).map((o) => o.part)).toEqual(["supply"]);
  });
  it("finds the needs of the part that was taken, not those of its neighbours", () => {
    expect(powerOf([row, { key: "n:2", need: { ...row.need, module: "supply" } }, { key: "w", without: {} }], printer, "axis", [printer, router]).map((w) => [w.by, w.asks, w.offers.length])).toEqual([["two wires", "12 to 24 V, up to 1.1 A", 2]]);
  });
  it("says the first sentence whole, with the reason for a doubt", () => {
    expect(first(row.need.sources[0].why)).toBe("It asks 12 to 24 V and is given 42 V; only one that never gives more may be joined");
    expect(first("the voltage fits; 1 to 1.5 A, which is enough only at the right end")).toBe("The voltage fits; 1 to 1.5 A, which is enough only at the right end");
  });
});
