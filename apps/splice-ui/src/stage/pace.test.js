import { describe, expect, it } from "vitest";
import { paceOf } from "./pace.js";

const run = (p, dt, seconds) => { const got = []; for (let t = 0; t < seconds; t += dt) { const x = p.took(dt); if (x) got.push(x); } return got; };
describe("stepping down by measured speed", () => {
  it("leaves a fast card alone, and takes a slow one down step by step and no further", () => { expect(run(paceOf(), 1 / 60, 20)).toEqual([]); expect(run(paceOf(), 1 / 30, 20)).toEqual([]); expect(run(paceOf(), 1 / 18, 20)).toEqual([1, 2]); });
  it("does not mind one hitch, nor a page that lay in the background", () => { const p = paceOf(); run(p, 1 / 60, 10); expect(run(p, 0.09, 0.7)).toEqual([]); expect(run(p, 1 / 60, 5)).toEqual([]); expect(p.took(3)).toBeNull(); expect(p.tier).toBe(0); });
});
