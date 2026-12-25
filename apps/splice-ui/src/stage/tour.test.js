import { describe, expect, it } from "vitest";
import { roundOf } from "./tour.js";

const devices = [{ key: "a", modules: [{ id: "lid", name: "Lid", function: "covers it" }, { id: "axis", name: "Slide: rod, belt", function: "moves something", needs: [{ what: "power", figures: { v: [12, 24], a_max: 1.1 } }, { what: "signal", figures: { v: 3.3 } }] }, { id: "supply", name: "Supply", function: "feeds it", offers: [{ what: "power", figures: { v: 42, a: 0.8 } }] }, { id: "hidden", name: "Not drawn", function: "x" }, { id: "hot", name: "Cabinet", function: "keeps hands away", stays: { say: "It can kill." } }] }];
describe("once round", () => {
  it("shows what is drawn, what feeds first, with the map's own figures and nothing where it has none", () => {
    const r = roundOf(devices, [{ key: "a", parts: ["lid", "axis", "supply", "hot"] }]); expect(r.map((s) => s.part)).toEqual(["supply", "axis", "lid", "hot"]);
    expect(r[1]).toMatchObject({ name: "Slide", does: "Moves something", needs: "12 to 24 V, up to 1.1 A", gives: "" }); expect(r[2]).toMatchObject({ needs: "", gives: "" }); expect(r[3].stays).toBe("It can kill."); expect(roundOf(devices, null)).toEqual([]);
  });
});
