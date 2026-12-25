import { describe, expect, it } from "vitest";
import { shiftOf } from "./gather.js";

describe("the shifts a still picture is gathered from", () => {
  const all = Array.from({ length: 24 }, (_, n) => shiftOf(n));
  it("stay within about a point, and lie evenly round its middle, so that nothing moves", () => {
    expect(all.every(([x, y]) => Math.abs(x) <= 0.56 && Math.abs(y) <= 0.56)).toBe(true);
    for (const i of [0, 1]) expect(Math.abs(all.reduce((s, p) => s + p[i], 0) / all.length)).toBeLessThan(0.05);
  });
  it("never come twice, and reach every quarter of the point", () => {
    expect(new Set(all.map(String)).size).toBe(24);
    for (const [a, b] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) expect(all.filter(([x, y]) => x * a > 0 && y * b > 0).length).toBeGreaterThan(3);
  });
});
