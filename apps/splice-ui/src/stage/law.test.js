import { describe, expect, it } from "vitest";
import engine from "./law.engine.json";
import { atVolts, axisOf, heatAt } from "./law.js";
import { at } from "./run.js";

describe("the stage's law is the engine's", () => {
  it("says the same at every voltage, held or free, either way round", () => {
    for (const { volts, held, ...said } of engine.at) { const got = atVolts(engine.law, volts, held); expect([volts, held, got.state, got.says]).toEqual([volts, held, said.state, said.says]); expect(got.mm_s).toBeCloseTo(said.mm_s, 6); got.amps.forEach((a, i) => expect(a).toBeCloseTo(said.amps[i], 6)); }
  });
  it.each(engine.runs.map((r) => [r.state, r]))("moves as the engine's own tracks do, within one part in a hundred: %s", (state, run) => {
    const axis = axisOf(run.law, { driver: state === "one_way" ? null : state }); const long = run.tracks.position_mm.at(-1)[0]; const jumps = run.tracks.current_a.filter(([t], i, all) => i && all[i - 1][1] !== all[i][1] && all[i][0] - all[i - 1][0] < 0.06).map(([t]) => t); const starts = run.loops ? [0, long / 2] : [0]; let off = 0; let amps = 0;
    for (let t = 0; t < long - 0.005; t += 0.005) {
      // while it gets up to speed the tracks only give both ends of the curve; the law gives the curve: place = mm_s * t * t / (2 * rise_s)
      const begun = starts.findLast((x) => x <= t + 1e-9); const early = t - begun < run.law.rise_s; const way = begun === 0 ? 1 : -1; const from = at(run.tracks.position_mm, begun);
      off = Math.max(off, Math.abs(axis.x - (early ? from + (way * run.law.mm_s * (t - begun) ** 2) / (2 * run.law.rise_s) : at(run.tracks.position_mm, t)))); const near = jumps.some((j) => Math.abs(j - t) < 0.06); if (!near && t > 0.13) amps = Math.max(amps, Math.abs(axis.amps - at(run.tracks.current_a, t)));
      axis.step(0.005, { volts: run.volts });
    }
    expect(off / run.law.travel_mm).toBeLessThan(0.01); expect(amps).toBeLessThan(0.02);
  });
});

describe("what a person does with it", () => {
  const { law } = engine; const run = (axis, s, how) => { for (let t = 0; t < s; t += 0.01) axis.step(0.01, how); return axis; };
  it("stops in the hand with the whole current in it, and goes on when let go", () => {
    const axis = run(axisOf(law), 0.6, { volts: 12 }); const was = axis.x; expect(axis.amps).toBeLessThan(0.2);
    run(axis, 0.3, { volts: 12, held: true }); expect(axis.x).toBeCloseTo(was, 0); expect(axis.state).toBe("held"); expect(axis.amps).toBeCloseTo((12 / 19.7 + 12 / 28.8) / 2, 2);
    run(axis, 0.3, { volts: 12 }); expect(axis.x).toBeGreaterThan(was + 20);
  });
  it("runs back when the wires are swapped, and stands at the other end", () => { const axis = run(axisOf(law), 3, { volts: 12 }); expect([axis.x, axis.state]).toEqual([323, "end"]); run(axis, 3, { volts: -12 }); expect([axis.x, axis.state]).toEqual([0, "end"]); });
  it("does nothing below its first volt and nothing above the last one the map allows", () => { const axis = run(axisOf(law), 1, { volts: 0.4 }); expect([axis.x, axis.state]).toEqual([0, "still"]); run(axis, 1, { volts: 30 }); expect([axis.x, axis.state, axis.amps]).toEqual([0, "refused", 0]); });
  it("turns volts into the heat HS warns of: 5 to 7 W at 12 V, four times that at 24 V", () => {
    const law = { ohm: [19.7, 28.8] }; expect(heatAt(law, 12).map(Math.round)).toEqual([5, 7]); expect(heatAt(law, 24).map(Math.round)).toEqual([20, 29]);
  });
});
