import { describe, expect, it } from "vitest";
import { chipStyle, faultsOf, joinsSay, matcher, pathOf, sourceView, spliceOf, stepsOf, toMend } from "./splice.js";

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

  it("takes a device and a line by the number a design gives them", () => {
    const own = { files: [], parts: { rows: [{ name: "Phone, kept whole", part_number: "PHONE-1", qty: 1, reused: true, thing: "my phone" }, { name: "Converter", part_number: "BUCK-1", qty: 1 }] } };
    const m = spliceOf({ build: { request: { have: [{ name: "my phone" }] }, maps: [null] }, made: own, units: ["pcb"], splice: { devices: [{ name: "my phone", id: "own-1", row: "PHONE-1", modules: [{ module: "main_board", state: "used" }] }], taken: [{ name: "phone", device: "own-1", module: "main_board" }], made: [{ name: "box", of: ["BUCK-1"], bodies: [] }], links: { pcb: "BUCK-1" } } });
    expect(m.devices.map((d) => d.name)).toEqual(["my phone"]);
    expect(m.of("pcb").part).toBe("p1");
    expect(m.parts.find((p) => p.key === "m0").of).toEqual(["p1"]);
  });

  it("puts what the thing is for above everything else, in red though it does not block", () => {
    const own = { files: [{ shows: true }], parts: { rows: [{ name: "Converter", qty: 1 }] }, failures: ["bom: total NT$907 exceeds budget NT$600"] };
    const b = { request: { have: [] }, maps: [], open_points: [{ kind: "part", blocks: true, says: "no product is found" }, { kind: "main_job", first: true, blocks: false, says: "the main thing you asked for was not tested", next: "Try it" }] };
    const model = spliceOf({ build: b, made: own });
    const faults = faultsOf({ build: b, made: own, model });
    expect(faults[0]).toMatchObject({ first: true, stops: true, by: "What you asked for" });
    expect(pathOf({ made: own, model, faults })[2]).toMatchObject({ state: "open", says: "1 part, not settled" }); // drawn is not done while something stops it
  });

  it("weighs by what is seen, not by the number of bodies, and knows when it knows nothing", () => {
    const skins = { "Router_adapter_12_V": 10, "Box/box_lid": 80, "lid_screw_1": 10 };
    const seen = Object.keys(skins);
    const splice = { devices: [{ name: "a scrapped router", bodies: ["Router*"] }] };
    expect(sourceView({ model: spliceOf({ build, made, units: seen, splice }), units: seen, skins, splice })).toEqual({ share: 0.1, knows: true });
    const none = { files: [], project: { parts: [row("Something else", "buy")] } };
    expect(sourceView({ model: spliceOf({ build, made: none, units: seen }), units: seen, skins })).toEqual({ share: 0, knows: false });
    expect(sourceView({ model: spliceOf({ build, made, units: [] }), units: [] }).share).toBe(0);
  });

  it("does not guess a line for a body that was looked at and is in no list", () => {
    const model = spliceOf({ build, made, units, splice: { links: { "Box/Arduino_Nano": "-" } } });
    expect(model.parts.find((p) => p.key === model.of("Box/Arduino_Nano").part).from).toBe("none");
  });

  it("goes by the numbers of the lines where a record has them, and matches no name any more", () => {
    const numbered = { ...project, parts: project.parts.map((p, i) => ({ ...p, number: `N-${i}` })) };
    const own = { ...made, project: { ...numbered, steps: [] } };
    const splice = { schema: "hs.splice_record.v2", links: { "Fuse_holder_F1": "N-4", lid_screw_1: "-" }, about: [{ says: "Whether the Arduino", on: ["N-1"] }], steps: [{ step: "Wire", parts: ["N-1", "N-4"] }] };
    const m = spliceOf({ build, made: own, splice, units });
    expect(m.of("Fuse_holder_F1")).toMatchObject({ part: "p4", how: "said" });
    expect(units.filter((u) => m.of(u).how === "name")).toEqual([]);
    expect(m.guessed).toBe(0);
    expect(spliceOf({ build, made: own, units }).guessed).toBeGreaterThan(0); // the same project before it had numbers
    const faults = faultsOf({ build, made: own, splice, model: m, wiring: { rows: [{ says: "too high", level: "wrong", at: [{ line: 0, number: "N-2" }] }] } });
    expect(faults.map((f) => [f.says, f.on])).toEqual([["Failed: The supply holds", []], ["Whether the Arduino Nano starts first", ["p1"]], ["The colour", []], ["Too high", ["p2"]]]);
    const steps = [{ title: "Read about the Arduino Nano controller board" }, { title: "Wire it" }];
    expect([...stepsOf({ steps, splice, model: m })]).toEqual([["p1", 1], ["p4", 1]]);
  });

  it("shows a line that is a module of an old device once, as that module", () => {
    const own = { ...made, project: { ...project, parts: [row("Oven glass plate, 270 mm", "own", { donor: "an oven", number: "MW-PLATE" })] } };
    const splice = { devices: [{ name: "an oven", map: "oven", modules: [{ module: "glass_plate", state: "used", line: "MW-PLATE", says: "The phone lies on it" }] }], drawn: { plate: "MW-PLATE" } };
    const m = spliceOf({ build, made: own, splice, units: ["plate"], maps: { oven: { modules: [{ id: "glass_plate", name: "Glass plate" }, { id: "fan", name: "Fan" }] } } });
    expect(m.parts.map((p) => [p.name, p.module, p.fate])).toEqual([["Oven glass plate, 270 mm", "glass_plate", "used"], ["Fan", "fan", "unsaid"]]);
    expect(m.devices).toHaveLength(1);
    expect(m.of("plate")).toMatchObject({ part: "p0", device: "d0" });
  });

  it("says of a part one took that the design leaves it out", () => {
    const splice = { devices: [{ name: "a printer", map: "printer", modules: [{ module: "feed", by: "person", state: "used" }] }], dropped: [{ device: "a printer", module: "feed" }] };
    const m = spliceOf({ build, made: { ...made, project: { ...project, parts: [row("A fan", "buy")] } }, splice, maps: { printer: { modules: [{ id: "feed", name: "Paper feed" }] } } });
    expect(m.parts.find((p) => p.module === "feed")).toMatchObject({ fate: "dropped", says: "You took it. The design has no part out of this device." });
  });

  it("says where the joins stand in one form, and what costs too much is something to settle", () => {
    const j = (...states) => states.map((state) => ({ state }));
    expect([joinsSay(j("not_known", "not_known")), joinsSay(j("open", "not_known")), joinsSay(j("open", "refused")), joinsSay(j("fits", "drawn")), joinsSay([])]).toEqual(["2 joins to be checked", "1 need still open, 1 join to be checked", "1 refused, 2 in all", "2, none measured", "not looked at"]);
    expect(pathOf({ made, model: spliceOf({ build, made }), faults: [], joins: j("not_known", "not_known") })[1].says).toBe("2 joins to be checked");
    const dear = { files: [], parts: { rows: [], bill: { total_ntd: 1114 } }, project: { ...project, tests: [], budget_ntd: 700, cost: { total_ntd: 1114, delivery_ntd: 415 } } };
    const cost = (m) => faultsOf({ build, made: m, model: spliceOf({ build, made: m }) }).filter((f) => f.step === "parts");
    expect(cost(dear)).toMatchObject([{ says: "It costs NT$1,114 with delivery, NT$414 over your budget", stops: true }]);
    expect(cost({ ...dear, parts: { rows: [] } })).toEqual([]); // an older page names it itself: "Whether the Arduino Nano starts first" blocks, and what it costs stands there
    expect(cost({ ...dear, project: { ...dear.project, budget_ntd: 1200 } })).toEqual([]);
    const own = { files: [], parts: { rows: [{ name: "Converter", qty: 1 }] } };
    const points = { ...build, open_points: [{ kind: "budget", blocks: false, says: "with delivery it costs about NT$1,114, NT$414 over your budget", next: "x" }] };
    expect(faultsOf({ build: points, made: own, model: spliceOf({ build: points, made: own }) })[0].stops).toBe(true);
  });

  it("does not guess a body that the list beside the model has, in a line or in none", () => {
    const m = spliceOf({ build, made, units, splice: { drawn: { "Box/Arduino_Nano": "-" } } });
    expect(m.of("Box/Arduino_Nano").how).toBe(null);
  });

  it("hands on what was found with who found it and what to do, and leaves out what nothing was run on", () => {
    const said = toMend([{ says: "Lamp holder needs a 6 mm hole", by: "Check before I buy", instead: "Drill 6 mm." }, { says: "x", by: "Not tested" }]);
    expect(said).toBe("Please settle what was found, or say why it stays:\n1. Lamp holder needs a 6 mm hole Instead: Drill 6 mm. (Check before I buy)");
    expect(toMend([])).toBe("");
  });
});

describe("the letter of an old device", () => {
  it("is white on a dark colour and ink on a light one", () => {
    expect([chipStyle("#5b4636").color, chipStyle("#e3a4c0").color]).toEqual(["#ffffff", "#15171a"]);
  });
});
