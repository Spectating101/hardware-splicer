import { describe, expect, it } from "vitest";
import { meaning, ruling } from "./buildWords.js";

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
