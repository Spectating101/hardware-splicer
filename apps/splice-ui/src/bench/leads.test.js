import { describe, expect, it } from "vitest";
import { joinRows } from "./Joins.jsx";
import { drawnRows, leadsOf } from "./leads.js";

const map = { modules: [
  { id: "main_board", name: "Main board: processor, memory", needs: [{ what: "power", by: "battery connector", figures: { v: [3.7, 4.4], limit_v: 4.45, a_peak: 3 } }] },
  { id: "battery", name: "Battery pack with its small board", needs: [{ what: "its own board" }] },
  { id: "charging_board", name: "Bottom board with the socket", needs: [{ what: "power", by: "USB-C", figures: { v: 5, a_max: 3 } }] },
  { id: "sim_board", name: "SIM and memory card board", needs: [{ what: "its own board" }] },
  { id: "display", name: "Screen with its touch layer", needs: [{ what: "its own board" }] },
  { id: "rear_cameras", name: "Rear cameras (64, 8 and 5)", needs: [{ what: "its own board" }] }] };
const facts = {
  "Main board": { module: "main_board", contact: true }, Battery: { module: "battery" }, "Battery cable": { module: "battery", runs: [{ is: "battery", from: "battery", to: "main_board" }] },
  "Lower cable": { module: "charging_board", runs: [{ is: "usb", from: "charging_board", to: "main_board" }] }, "SIM cable": { module: "sim_board", runs: [{ is: "sim", from: "sim_board", to: "main_board" }] },
  "Screen plug": { module: "display", contact: true, way: "picture; its way is not known" }, Camera: { module: "rear_cameras", contact: true } };
const device = { key: "d0", map: "phone", modules: [{ module: "rear_cameras", state: "out" }] };
const model = { devices: [device], parts: [], of: () => ({ device: "d0" }) };
const sizes = Object.fromEntries(Object.keys(facts).map((u) => [u, 1]));

describe("the leads in the 3D view", () => {
  it("draws what the device's map knows, with its figures, along the cables the model shows", () => {
    const got = leadsOf({ model, maps: { phone: map }, facts, sizes });
    expect(got.map((l) => [l.kind, l.state, l.label])).toEqual([["power", "fits", "3.7 to 4.45 V, up to 3 A"], ["charge", "fits", "5 V, up to 3 A"], ["data", "fits", "data"], ["data", "not_known", "picture; its way is not known"]]);
  });
  it("draws nothing to a part that is taken out, and nothing for a device without a map", () => {
    expect(leadsOf({ model, maps: { phone: map }, facts, sizes }).some((l) => l.units.includes("Camera"))).toBe(false);
    expect(leadsOf({ model, maps: {}, facts, sizes })).toEqual([]);
    const without = { ...model, devices: [{ ...device, modules: [{ module: "battery", state: "out" }] }] };
    expect(leadsOf({ model: without, maps: { phone: map }, facts, sizes }).some((l) => l.kind === "power")).toBe(false);
  });
  it("shows a direction only where the current's way is known", () => {
    expect(leadsOf({ model, maps: { phone: map }, facts, sizes }).map((l) => [l.kind, Boolean(l.flows)])).toEqual([["power", true], ["charge", true], ["data", false], ["data", false]]);
  });
  it("draws the design's own wires with what they carry, and holds back the small ones", () => {
    const wires = { w1: { runs: [{ is: "12 V in", wire: "power", a: "plug", b: "fuse", figures: { v: 12, a_max: 2 }, flows: true, at: [] }] }, w2: { runs: [{ is: "IN1", wire: "signal", a: "chip", b: "gone", quiet: true, at: [] }] } };
    const got = leadsOf({ model: { devices: [], parts: [], of: () => null }, facts: wires, sizes: { w1: 1, w2: 1, plug: 1, fuse: 1, chip: 1 } });
    expect(got).toMatchObject([
      { key: "w1:12 V in", units: ["plug", "fuse"], via: "w1", run: "12 V in", kind: "power", state: "fits", flows: true, quiet: false, label: "12 V, up to 2 A", name: "12 V in" },
      { key: "w2:IN1", units: ["chip"], via: "w2", run: "IN1", kind: "signal", state: "fits", flows: false, quiet: true, label: "IN1", name: "" },
    ]);
  });
  it("joins two whole devices by radio only where the project says so", () => {
    const two = { devices: [{ key: "d0", name: "A" }, { key: "d1", name: "B" }], parts: [], of: (u) => ({ device: u === "x" ? "d0" : "d1" }) };
    const said = { key: "j:0", state: "not_known", join: { a: "A", b: "B", kind: "radio", short: "Wi-Fi", says: "No wire crosses the hinge" } };
    const args = { model: two, facts: { x: { radio: true }, y: { radio: true } }, sizes: { x: 1, y: 1 } };
    expect(leadsOf({ ...args, rows: [said] })).toEqual([{ key: "j:0", units: ["x", "y"], kind: "radio", state: "not_known", label: "Wi-Fi", name: "No wire crosses the hinge" }]);
    expect(leadsOf({ ...args, rows: [] })).toEqual([]);
  });
  it("draws the project's own joins between the bodies they name, and never one that is still open", () => {
    const parts = [{ name: "Converter", bodies: ["c", "cc"] }, { name: "Phone board", bodies: ["b"] }];
    const rows = [{ key: "n:1", state: "refused", join: { a: "Converter" }, need: { what: "power", part: "Phone board", figures: { v: 12 } } }, { key: "n:2", state: "open", join: null, need: { what: "power", part: "Phone board" } }, { key: "j:0", state: "fits", join: { a: "Converter", b: "Something nobody drew" } }];
    expect(leadsOf({ model: { devices: [], parts, of: () => null }, rows, sizes: { c: 1, cc: 5, b: 2 } })).toEqual([{ key: "n:1", units: ["cc", "b"], kind: "power", state: "refused", flows: false, label: "12 V", name: "Converter to Phone board" }]);
  });
});

const wire = (key, is, a, b, more = {}) => ({ key, units: [a, b], kind: "power", ends: { a, b, is }, figures: null, flows: false, ...more });

describe("the design's own wires as joins", () => {
  it("makes one row of wires that follow each other, whatever their order", () => {
    const got = drawnRows([wire("2", "12 V in", "fuse", "switch", { flows: true }), wire("1", "12 V in", "socket", "fuse", { flows: true, figures: { v: 12, a_max: 2 } })]);
    expect(got.map((r) => [r.title, r.carries, r.way, r.state])).toEqual([["socket → switch", "12 V, up to 2 A, 12 V in", ["fuse"], "drawn"]]);
  });
  it("never joins the ends of wires that only have the same name", () => {
    const got = drawnRows([wire("1", "5 V", "display", "chip"), wire("2", "5 V", "knob", "chip"), wire("3", "5 V", "chip", "button"), wire("4", "5 V", "far", "away")]);
    expect(got.map((r) => r.title)).toEqual(["display – chip", "knob – chip", "chip – button", "far – away"]);
  });
  it("leaves out the ground, and what the model does not call by its ends", () => {
    expect(drawnRows([wire("1", "GND", "a", "b", { kind: "ground" }), { key: "x", units: [], kind: "data" }])).toEqual([]);
  });
});

describe("what the design says of its joins", () => {
  const rows = (j) => joinRows({ needs: [], without: [], joins: [{ a: "motor", b: "plate", ...j }] });
  it("is the design's word and not a fit; a refusal and a doubt stay what they are", () => {
    expect(rows({ state: "not_known", claimed: "fits" })[0].state).toBe("drawn");
    expect(rows({ state: "refused", claimed: "fits" })[0].state).toBe("refused");
    expect(rows({ state: "missing" })[0].state).toBe("missing");
    expect(rows({ state: "not_known" })[0].state).toBe("not_known");
  });
});
