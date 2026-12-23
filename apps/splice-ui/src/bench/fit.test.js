import { describe, expect, it } from "vitest";
import { fitSubject, subjectBox } from "./fit.js";

const picture = (w, h, dark) => { const p = new Uint8ClampedArray(w * h * 4).fill(200); for (let y = 0; y < h; y += 1) for (let x = 0; x < w; x += 1) if (dark(x, y)) p.fill(40, (y * w + x) * 4, (y * w + x) * 4 + 3); return p; };

describe("a picture fitted to its space", () => {
  it("finds the thing on its plain ground, and nothing on an empty one", () => {
    const box = subjectBox(picture(100, 80, (x, y) => x >= 20 && x < 60 && y >= 30 && y < 50), 100, 80);
    expect(box.x).toBeCloseTo(0.2, 1); expect(box.w).toBeCloseTo(0.41, 1); expect(box.y).toBeCloseTo(0.37, 1); expect(box.h).toBeCloseTo(0.26, 1);
    expect(subjectBox(picture(20, 20, () => false), 20, 20)).toBeNull();
  });

  it("never crops the thing, and leaves no gap where the picture can cover the space", () => {
    const at = fitSubject({ box: { x: 0.1, y: 0.4, w: 0.8, h: 0.3 }, picture: { w: 1600, h: 1100 }, space: { w: 390, h: 390 } });
    expect(at.left + 0.1 * at.width).toBeGreaterThanOrEqual(0);
    expect(at.left + 0.9 * at.width).toBeLessThanOrEqual(390);
    const wide = fitSubject({ box: { x: 0.4, y: 0.4, w: 0.2, h: 0.2 }, picture: { w: 1600, h: 1100 }, space: { w: 960, h: 730 } });
    expect(wide.left).toBeLessThanOrEqual(0); expect(wide.left + wide.width).toBeGreaterThanOrEqual(960);
    expect(wide.top).toBeLessThanOrEqual(0); expect(wide.top + wide.height).toBeGreaterThanOrEqual(730);
  });
});
