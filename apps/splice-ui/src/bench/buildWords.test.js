import { describe, expect, it } from "vitest";
import { byQuote, meaning, modelGroups, ruling, thingNames } from "./buildWords.js";

it("says the same words once, in the order they came", () => {
  const groups = byQuote([{ quote: "a", says: 1 }, { quote: "b", says: 2 }, { quote: "a", says: 3 }]);
  expect(groups.map((g) => [g.quote, g.rules.length])).toEqual([["a", 2], ["b", 1]]);
});

describe("ruling", () => {
  it("never calls an untested thing done, and counts what ran", () => {
    expect(ruling({ result: "passed", runs: 3 })).toBe("Did it, 3 runs");
    expect(ruling({ result: "passed", runs: 0 })).toBe("Did it, watched in every run");
    expect(ruling({ result: "failed", runs: 1 })).toBe("Did not, 1 run");
    expect(ruling({ result: "not tested", runs: 2 })).toBe("Not tested");
  });
  it("says how many of the asked-for things were shown", () => {
    const build = { result: { ok: true }, tests: { class: "behaviour" } };
    expect(meaning(build, { rules: [{ result: "passed" }, { result: "not tested" }], not_tested: [{}] })).toContain("did 1 of the 2 things");
    expect(meaning(build, { rules: [{ result: "not tested" }] })).toContain("HS had no test");
  });
});

describe("thingNames", () => {
  it("tells two things of the same name apart by their state, or by number where even that is the same", () => {
    expect(thingNames([{ name: "Android phone", condition: "cracked back; boots" }, { name: "Android phone", condition: "dead port" }, { name: "pad" }]))
      .toEqual(["Android phone, cracked back", "Android phone, dead port", "pad"]);
    expect(thingNames([{ name: "phone", condition: "" }, { name: "phone", condition: "" }])).toEqual(["phone (1)", "phone (2)"]);
  });
});

it("lists models by what they show, once each", () => {
  const f = (path, edits = true, edited = false) => ({ path, edits, edited });
  expect(modelGroups([f("design/cad/lid.step"), f("design/cad/lid.stl", false), f("design/cad/case_open.step"), f("design/b/main_rev1.kicad_pcb", false),
    f("design/x/lid.step"), f("design/only.stl", false), f("edits/lid-edit1.step", true, true)])).toEqual([
    { group: "The whole thing", models: [{ path: "design/cad/case_open.step", name: "Case open" }] },
    { group: "Circuit boards", models: [{ path: "design/b/main_rev1.kicad_pcb", name: "Main rev1" }] },
    { group: "Single parts", models: [{ path: "design/cad/lid.step", name: "cad/lid.step" }, { path: "design/x/lid.step", name: "x/lid.step" }, { path: "design/only.stl", name: "Only" }] },
    { group: "Your edits", models: [{ path: "edits/lid-edit1.step", name: "Lid edit1" }] }]);
});
