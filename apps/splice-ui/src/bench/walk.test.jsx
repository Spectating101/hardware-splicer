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
    expect(steps[0].says).toBe("6 components, 4 wires. The power comes in at J1 (USB).");
    expect(steps[2]).toEqual({ key: keyOf(0, "net", "/M1"), title: "Then M1", says: "F1 (2A): Breaks the way when too much current is drawn. F2 and F3 do the same." });
    expect(steps[3].says).toBe("U1: Drives motors. C1 belongs to it.");
    expect(walkOf({ failed: "x", parts: [] })).toEqual([]);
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
