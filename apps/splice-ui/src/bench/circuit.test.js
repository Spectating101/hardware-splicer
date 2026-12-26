import { describe, expect, it } from "vitest";
import { bodiesOf, chosenIn, copperOf, keyOf, lineOf, refsOf, runsOf } from "./circuit.js";

const circuit = { parts: [{ ref: "U1", value: "AP63205" }, { ref: "GY-471", value: "GY-471" }, { ref: "R1", value: "10k" }], nets: [{ net: "/+5V", ends: [{ ref: "U1", pin: "3" }, { ref: "R1", pin: "1" }, { ref: "U1", pin: "6" }] }], blocks: [{ name: "Power in", parts: ["R1"] }] };

describe("a circuit on the desk", () => {
  it("finds what a key means, and says nothing of one that is not there", () => {
    expect(chosenIn([circuit], keyOf(0, "part", "U1")).thing.value).toBe("AP63205");
    expect(refsOf(chosenIn([circuit], keyOf(0, "net", "/+5V")))).toEqual(["U1", "R1"]);
    expect(refsOf(chosenIn([circuit], keyOf(0, "block", "Power in")))).toEqual(["R1"]);
    expect([chosenIn([circuit], keyOf(0, "part", "U9")), chosenIn([circuit], "p3"), chosenIn(null, keyOf(0, "part", "U1"))]).toEqual([null, null, null]);
  });

  it("lights the body with the same reference on its board, and else the one line of the parts list that names it", () => {
    const at = chosenIn([circuit], keyOf(0, "part", "U1"));
    expect(bodiesOf(at, { units: ["U1", "U10", "R1"], onBoard: true, parts: [] })).toEqual(["U1"]);
    const parts = [{ name: "GY-471 current sensor module, MAX471", bodies: ["sensor"] }, { name: "Resistor kit", bodies: ["kit"] }];
    expect(bodiesOf(chosenIn([circuit], keyOf(0, "part", "GY-471")), { units: [], onBoard: false, parts })).toEqual(["sensor"]);
    expect(lineOf({ ref: "R1", value: "10k" }, [{ name: "Resistor 10k" }])).toBeNull(); // too short to be sure
  });

  it("takes only the copper of that wire", () => {
    const board = { tracks: [{ net: "/+5V", w: 1 }, { net: "/GND", w: 2 }], vias: [{ net: "/GND" }] };
    expect(copperOf(board, "/+5V")).toEqual({ tracks: [{ net: "/+5V", w: 1 }], vias: [] });
    expect(copperOf(null, "/+5V")).toBeNull();
  });

  it("tells the way of the power in lines, a branch from the wire it leaves", () => {
    const way = [{ by: "J1", net: "VIN", after: null }, { by: "F1", net: "12V", after: "VIN" }, { by: "U1", net: "5V", after: "12V" }, { by: "U2", net: "3V3", after: "12V" }];
    expect(runsOf(way).map((l) => l.map((s) => `${s.ref ?? ""}>${s.net}`).join(" "))).toEqual(["J1>VIN F1>12V U1>5V", ">12V U2>3V3"]);
  });
});
