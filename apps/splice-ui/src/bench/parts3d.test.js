import { describe, expect, it } from "vitest";
import { arch, coversOf, partList, plainPart, pullApart, unitOf } from "./parts3d.js";

const box = (x, y, z, w, d, h) => ({ min: [x, y, z], max: [x + w, y + d, z + h] });
const unit = (name, b) => ({ key: name, name, box: b });

describe("the parts of a 3D model", () => {
  it("names a part, not the piece or the material it is drawn from", () => {
    expect(unitOf("Test_box/LCD_display_16x2_stand-in/cell1")).toBe(unitOf("Test_box/LCD_display_16x2_stand-in/board"));
    expect(["LCD_display_16x2_stand-in", "Battery.001", "plastic_key_F1_left", "louver_blade_4", "nylon_bush_1L", "eggs-3"].map(plainPart)).toEqual(["LCD display 16x2", "Battery", "Key F1 left", "Louver blade", "Nylon bush", "Eggs"]);
  });

  it("lists copies once with their number, many alike as one line, and all fasteners last", () => {
    const units = [unit("Screw.001", box(0, 0, 0, 2, 2, 2)), unit("lid_screw_2", box(0, 0, 0, 2, 2, 2)), unit("Battery", box(0, 0, 0, 60, 40, 4)), unit("Battery.001", box(0, 0, 0, 60, 40, 4)), unit("Pin hole", box(0, 0, 0, 1, 1, 1))];
    expect(partList(units).map((r) => [r.name, r.keys.length])).toEqual([["Battery", 2], ["Screws and other fasteners", 2]]);
    const keys = Array.from({ length: 30 }, (_, i) => unit(`plastic_key_${String.fromCharCode(65 + i)}x_left`, box(i, 0, 0, 1, 1, 1)));
    expect(partList([...keys, unit("metal_plate_left", box(0, 0, 0, 99, 9, 1))]).map((r) => [r.name, r.keys.length])).toEqual([["Plate left", 1], ["Key", 30]]);
  });

  it("takes a stack apart in its order, and keeps small things by the part they sit on", () => {
    const units = [unit("shell", box(0, 0, 0, 100, 60, 10)), unit("plate", box(0, 0, 10, 100, 60, 2)), unit("key_Esc", box(4, 50, 12, 6, 6, 4)), unit("ink_Esc", box(6, 52, 16, 2, 2, 0.1)), unit("foot", box(2, 2, -2, 4, 4, 2))];
    const at = pullApart(units, 100);
    const z = (k) => at.get(k)[2];
    expect(z("foot")).toBeLessThan(z("shell"));
    expect(z("shell")).toBeLessThan(z("plate"));
    expect(z("plate")).toBeLessThan(z("key_Esc"));
    expect(at.get("ink_Esc")).toEqual(at.get("key_Esc")); // what is printed on a key stays on it
    expect(at.get("key_Esc").slice(0, 2)).toEqual(at.get("plate").slice(0, 2));
  });
});

describe("covers", () => {
  it("takes the model's word for what covers, and else what holds at least three others", () => {
    const big = unit("shell", box(0, 0, 0, 100, 60, 20)); const small = [1, 2, 3].map((i) => unit(`p${i}`, box(i * 20, 10, 5, 10, 10, 5)));
    expect([...coversOf([big, ...small], 118)]).toEqual(["shell"]);
    expect([...coversOf([big, ...small.slice(0, 2)], 118)]).toEqual([]);
    expect([...coversOf([{ ...big, cover: false }, { ...small[0], cover: true }, ...small.slice(1)], 118)]).toEqual(["p1"]);
  });
});

describe("covers that hold nothing by themselves", () => {
  const small = [1, 2, 3].map((i) => unit(`p${i}`, box(i * 20, 10, 5, 10, 10, 5)));
  it("takes the lid with its box", () => {
    expect([...coversOf([unit("box", box(0, 0, 0, 100, 60, 20)), unit("lid", box(0, 0, 20, 100, 60, 3)), unit("plug", box(100, 20, 5, 10, 10, 10)), ...small], 118)]).toEqual(["box", "lid"]);
  });
  it("takes the panels a thing is built from, but not a lone plate", () => {
    const [top, floor] = [unit("top", box(0, 0, 20, 100, 60, 3)), unit("floor", box(0, 0, 0, 100, 60, 3))];
    expect([...coversOf([top, floor, ...small], 118)]).toEqual(["top", "floor"]);
    expect([...coversOf([floor, ...small], 118)]).toEqual([]);
  });
});

describe("arch", () => {
  it("runs from the one contact to the other over what lies between", () => {
    const line = arch([0, 0, 0], [10, 0, 0], [0, 1, 0], 2);
    expect(line[0]).toEqual([0, 0, 0]);
    expect(line.at(-1)).toEqual([10, 0, 0]);
    expect(line.slice(1, -1).every(([, y]) => y > 0 && y <= 2)).toBe(true);
  });
});
