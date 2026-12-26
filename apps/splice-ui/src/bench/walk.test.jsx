import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { keyOf } from "./circuit.js";
import { Walk } from "./Walk.jsx";
import { walkOf } from "./walk.js";

const pin = (ref) => ({ ref, pin: "1", name: "" });
const circuit = {
  parts: [{ ref: "J1", value: "USB", kind: "plug", what: "plug" }, ...["F1", "F2", "F3"].map((ref) => ({ ref, value: "2A", kind: "fuse", what: "fuse", does: "Breaks the way when too much current is drawn" })),
    { ref: "U1", value: "", kind: "chip", what: "chip", says: "drives motors." }, { ref: "C1", value: "100n", kind: "capacitor", what: "capacitor", does: "Takes short spikes off" }],
  nets: [{ net: "/5V", name: "5V", ends: ["J1", "F1", "F2", "F3"].map(pin) }, ...[1, 2, 3].map((i) => ({ net: `/M${i}`, name: `M${i}`, ends: [pin(`F${i}`), pin("U1")] }))],
  way: [{ net: "/5V", by: "J1", after: null }, ...[1, 2, 3].map((i) => ({ net: `/M${i}`, by: `F${i}`, after: "/5V" }))],
  blocks: [{ name: "Power in", parts: ["J1", "F1"] }, { name: "Drives motors", parts: ["U1", "C1"] }, { name: "Alone", parts: ["C1"] }],
};

describe("a walk through a circuit", () => {
  it("follows the power, takes what is alike in one step, then every group of parts", () => {
    const steps = walkOf(circuit);
    expect(steps.map((s) => s.title)).toEqual(["The whole board", "Power in: 5V", "Then M1", "Drives motors"]);
    expect(steps[0].says).toBe("The power comes in at J1 (USB). 6 components, 4 wires.");
    expect(steps[2]).toEqual({ key: keyOf(0, "net", "/M1"), title: "Then M1", says: "F1 (2A): Breaks the way when too much current is drawn. F2 and F3 do the same." });
    expect(steps[3].says).toBe("U1: Drives motors. C1 belongs to it.");
    expect(walkOf({ failed: "x", parts: [] })).toEqual([]);
  });

  const many = (kind, head, k, does) => Array.from({ length: k }, (_, i) => ({ ref: `${head}${i + 1}`, value: `${head} type`, kind, what: kind, does: does(i + 1) }));
  const alone = (parts) => parts.map((p) => ({ name: `${p.ref} ${p.value}`, parts: [p.ref] }));
  const runs = "Runs the program: reads 20 buttons and works 8 lights";

  it("says first what the board is for, and does not say it twice", () => {
    const parts = [{ ref: "U1", value: "Pico", kind: "controller", does: runs }, { ref: "C1", value: "100n", kind: "capacitor", does: "Takes short spikes off +5V" }];
    const steps = walkOf({ parts, nets: [], way: [], blocks: [{ name: "Controller", parts: ["U1", "C1"] }], about: ["U1 (Pico) runs the program: it reads 20 buttons and works 8 lights."] });
    expect(steps.map((s) => s.says)).toEqual(["U1 (Pico) runs the program: it reads 20 buttons and works 8 lights. 2 components, 0 wires.", "U1 (Pico) is what runs the program. C1 belongs to it."]);
  });

  it("never takes more than 14 steps: twenty buttons are one, plugs and lights come last, and a group of resistors alone is none", () => {
    const parts = [...many("led", "D", 3, (i) => `Lights up when U1 sets P${i} high`), ...many("plug", "J", 9, () => "A connector"), ...many("button", "SW", 20, (i) => `Joins B${i} to ground while pressed`),
      ...Array.from({ length: 20 }, (_, i) => ({ ref: `U${i + 1}`, value: `T${i}`, kind: "chip", does: "Speaks with U99 over I2C" })), { ref: "R1", value: "10k", kind: "resistor", does: "Keeps Q9 on until something pulls its gate up" }];
    const few = walkOf({ parts: parts.filter((p) => p.kind !== "chip"), nets: [], way: [], blocks: alone(parts.filter((p) => p.kind !== "chip")) });
    expect(few.map((s) => s.title)).toEqual(["The whole board", "The buttons", "The lights", "The connectors"]);
    expect(few[1].says).toBe("SW1 (SW type): Joins B1 to ground while pressed. SW2, SW3, SW4 and 16 more are of the same kind.");
    expect(walkOf({ parts, nets: [], way: [], blocks: alone(parts) })).toHaveLength(14);
  });

  it("puts the supplies that are left after the first steps into one", () => {
    const parts = ["U2", "U3"].map((ref) => ({ ref, value: ref, kind: "chip", does: `Makes +${ref[1]}V out of +12V` }));
    const steps = walkOf({ parts, nets: [], way: [], blocks: parts.map((p) => ({ name: `Makes +${p.ref[1]}V`, parts: [p.ref] })) });
    expect(steps.slice(1)).toEqual([{ key: keyOf(0, "block", "Makes +2V"), title: "The other supplies", says: "U2 makes +2V out of +12V. U3 makes +3V out of +12V." }]);
  });
});

describe("the player of a walk", () => {
  afterEach(() => vi.useRealTimers());
  const steps = [{ key: null, title: "One", says: "a" }, { key: "k", title: "Two", says: "b" }];

  it("goes on by itself until somebody takes over", () => {
    vi.useFakeTimers();
    const onStep = vi.fn();
    const { rerender } = render(<Walk steps={steps} playing taken={0} onStep={onStep} />);
    act(() => vi.advanceTimersByTime(3000));
    expect(onStep).toHaveBeenLastCalledWith("k"); expect(screen.getByRole("heading", { name: "Two" })).toBeInTheDocument();
    rerender(<Walk steps={steps} playing taken={1} onStep={onStep} />);
    act(() => vi.advanceTimersByTime(60000));
    expect(onStep).toHaveBeenCalledTimes(1); expect(screen.getByRole("button", { name: "Play" })).toBeInTheDocument();
  });

  it("is stepped by hand, and stays where it was put", () => {
    vi.useFakeTimers();
    const onStep = vi.fn();
    render(<Walk steps={steps} playing onStep={onStep} />);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    act(() => vi.advanceTimersByTime(60000));
    expect(onStep.mock.calls).toEqual([["k"]]); expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  });
});
