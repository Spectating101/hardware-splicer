import { describe, expect, it } from "vitest";
import { leadsOf } from "./leads.js";

const map = { modules: [
  { id: "main_board", needs: [{ what: "power", by: "battery connector", figures: { v: [3.7, 4.4], limit_v: 4.45, a_peak: 3 } }] },
  { id: "battery", needs: [{ what: "its own board" }] },
  { id: "charging_board", needs: [{ what: "power", by: "USB-C", figures: { v: 5, a_max: 3 } }] },
  { id: "sim_board", needs: [{ what: "its own board" }] },
  { id: "display", needs: [{ what: "its own board" }] },
  { id: "rear_cameras", needs: [{ what: "its own board" }] }] };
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
  it("draws the project's own joins between the bodies they name, and never one that is still open", () => {
    const parts = [{ name: "Converter", bodies: ["c", "cc"] }, { name: "Phone board", bodies: ["b"] }];
    const rows = [{ key: "n:1", state: "refused", join: { a: "Converter" }, need: { what: "power", part: "Phone board", figures: { v: 12 } } }, { key: "n:2", state: "open", join: null, need: { what: "power", part: "Phone board" } }, { key: "j:0", state: "fits", join: { a: "Converter", b: "Something nobody drew" } }];
    expect(leadsOf({ model: { devices: [], parts, of: () => null }, rows, sizes: { c: 1, cc: 5, b: 2 } })).toEqual([{ key: "n:1", units: ["cc", "b"], kind: "power", state: "refused", label: "12 V" }]);
  });
});
