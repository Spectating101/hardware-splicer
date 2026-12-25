import { describe, expect, it } from "vitest";
import { bandAt, marksOf, reach } from "./bands.js";

const phone = [{ from_v: 0, to_v: 3.2, does: "off" }, { from_v: 3.2, to_v: 3.6, does: "holds" }, { from_v: 3.6, to_v: 4.4, does: "runs" }, { from_v: 4.4, to_v: 4.45, does: "beyond" }, { from_v: 4.45, to_v: null, does: "may die" }];
describe("a part at a voltage", () => {
  it("is what HS's band says, a border counted to the band below", () => { expect([0, 3.2, 3.21, 4, 4.4, 4.42, 4.45, 4.5, 42].map((v) => bandAt(phone, v).does)).toEqual(["off", "off", "holds", "runs", "runs", "beyond", "beyond", "may die", "may die"]); expect(bandAt(null, 3)).toBeNull(); });
  it("gives the knob room for every band", () => { expect(reach(phone)).toBeGreaterThan(4.45); const m = marksOf(phone); expect(m[0].from).toBe(0); expect(m.at(-1).to).toBe(1); expect(m.every((x) => x.to > x.from)).toBe(true); });
});
