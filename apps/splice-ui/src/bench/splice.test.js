import { describe, expect, it } from "vitest";
import { faultsOf, matcher, pathOf, spliceOf, stepsOf } from "./splice.js";

const row = (name, from, more = {}) => ({ name, qty: 1, from, ...more });
const project = { parts: [row("12 V adapter of a scrapped router", "salvage", { donor: "a scrapped router" }), row("Arduino Nano controller board", "buy"), row("LCD display 16 x 2 characters, blue", "buy"),
  row("Fuse holder for the panel, 5 x 20 mm", "buy"), row("Fuse holder with wires, 5 x 20 mm", "buy"), row("Casio XJ-F20XN projector, laser", "buy", { price: "used", unit_ntd: 5000 }), row("Step drill", "own")],
steps: [], tests: [{ says: "The supply holds", result: "failed" }], open: [{ says: "Whether the Arduino Nano starts first", blocks: true }, { says: "The colour", blocks: false }] };
const build = { request: { have: [] }, maps: [] };
const made = { project, files: [{ path: "a.glb", shows: true }] };
const units = ["Box/box_lid", "Box/Arduino_Nano", "LCD_display_16x2_stand-in", "Fuse_holder_F1", "Router_adapter_12_V", "lid_screw_1"];

describe("the splice of a project", () => {
  it("knows which part comes out of which old device, and a used machine as one of them", () => {
    const m = spliceOf({ build, made, units });
    expect(m.devices.map((d) => [d.letter, d.name])).toEqual([["A", "a scrapped router"], ["B", "Casio XJ-F20XN projector"]]);
    expect(m.of("Router_adapter_12_V")).toMatchObject({ device: "d0", how: "name" });
    expect(m.colourOf("Router_adapter_12_V")).toBe(m.devices[0].colour);
    expect(m.of("LCD_display_16x2_stand-in").part).toBe("p2");
  });

  it("does not guess between two rows that are equally near, and shows what no list names", () => {
    const m = spliceOf({ build, made, units });
    expect(m.of("Fuse_holder_F1")).toMatchObject({ how: null, device: null });
    expect(m.groups.at(-1).parts.map((p) => p.name)).toContain("Screws and other fasteners");
    expect(matcher([{ name: "red wire" }]).named("red")).toBe(-1);
  });

  it("takes the project's own word before a name", () => {
    const splice = { devices: [{ name: "Projector, upper", row: "Casio", bodies: ["*_16x2*"] }], links: { "Fuse_holder_F1": "Fuse holder with wires" }, made: [{ name: "Lid", bodies: ["*lid"], of: ["Step drill"] }] };
    const m = spliceOf({ build, made, splice, units });
    expect(m.of("Fuse_holder_F1")).toMatchObject({ part: "p4", how: "said" });
    expect(m.of("LCD_display_16x2_stand-in").device).toBe("d0");
    expect(m.of("Box/box_lid").part).toBe("m0");
  });

  it("puts a fault on its part and never calls a design with one done", () => {
    const model = spliceOf({ build, made, units });
    const faults = faultsOf({ build, made, model });
    expect(faults.find((f) => /Nano/.test(f.says)).on).toEqual(["p1"]);
    const path = Object.fromEntries(pathOf({ made, model, faults }).map((s) => [s.key, s]));
    expect(path.checks).toMatchObject({ state: "fault", says: "2 to settle" });
    expect(path.joins.state).toBe("none");
    expect(pathOf({ made, model, faults: [], check: { wrong: [], read_by: null } })[3].state).toBe("open");
  });

  it("finds the step that mounts a part", () => {
    const model = spliceOf({ build, made, units });
    expect(stepsOf({ model, steps: [{ title: "Read this", text: "" }, { title: "Wire the Arduino Nano controller", text: "" }] }).get("p1")).toBe(1);
  });
});
