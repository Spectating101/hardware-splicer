import { describe, expect, it } from "vitest";
import { gridTicks, placeEvents } from "./TraceLanes.jsx";

describe("trace lanes", () => {
  it("puts round gridlines inside the scale, clear of the lane's edges", () => {
    const ticks = gridTicks(-16, 216, 88);
    expect(ticks.map((t) => t.v)).toEqual([0, 100]);   // 200 sits 11 px from the top edge: left out
    expect(ticks.every((t) => t.y > 12 && t.y < 84)).toBe(true);
    expect(ticks.map((t) => t.label)).toEqual(["0", "100"]);
    expect(gridTicks(-0.35, 0.35, 88).map((t) => t.label)).toEqual(["-0.25", "0.00", "0.25"]);
  });

  it("moves an event label that would overlap to a second row, and drops a third", () => {
    const x = (t) => t * 2;
    const placed = placeEvents([{ t: 1, label: "SET LOAD 100" }, { t: 2, label: "START" }, { t: 3, label: "X" }], x, 800);
    expect(placed.map((e) => e.row)).toEqual([0, 1, null]);
  });
});
