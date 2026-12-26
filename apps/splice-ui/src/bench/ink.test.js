import { expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { INK, weight } from "./ink.js";

it("draws by the same figures as the engine's still pictures", () => {
  const py = readFileSync("../../src/hardware_splicer/line_drawing.py", "utf8");
  const theirs = Object.fromEntries([...py.match(/LINES = \{([^}]*)\}/)[1].matchAll(/"(\w+)": ([\d.]+)/g)].map(([, k, v]) => [k, Number(v)]));
  expect(theirs).toEqual(INK);
});

it("gives a small picture finer lines, within bounds", () => {
  expect([300, 1200, 4000].map(weight)).toEqual([0.6, 1, 1.15]);
});
