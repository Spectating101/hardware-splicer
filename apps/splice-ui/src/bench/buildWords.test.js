import { describe, expect, it } from "vitest";
import { byQuote, meaning, ruling } from "./buildWords.js";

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
