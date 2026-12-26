import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Readout, Toolbar } from "./Tools3D.jsx";

afterEach(cleanup);
const acts = () => Object.fromEntries(["measure", "cut", "sizes", "apart", "hide", "only", "zoom", "all", "view", "shot"].map((k) => [k, vi.fn()]));

describe("the tools over the model", () => {
  it("work by a press and by their key, and those for a part wait until one is chosen", () => {
    const act = acts();
    const { rerender } = render(<Toolbar on={{ measure: false, cut: true, sizes: false, apart: false }} chosen={false} hidden={0} act={act} />);
    fireEvent.click(screen.getByRole("button", { name: "Measure" })); fireEvent.keyDown(window, { key: "m" }); fireEvent.keyDown(window, { key: "2" });
    expect(act.measure).toHaveBeenCalledTimes(2); expect(act.view).toHaveBeenCalledWith("side");
    expect(screen.getByRole("button", { name: "Cut" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.keyDown(window, { key: "h" }); expect(act.hide).not.toHaveBeenCalled(); expect(screen.getByRole("button", { name: "Hide" }).disabled).toBe(true);
    rerender(<Toolbar on={{ measure: false, cut: true, sizes: false, apart: false }} chosen hidden={3} act={act} />);
    fireEvent.keyDown(window, { key: "h" }); expect(act.hide).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Show all" })); expect(act.all).toHaveBeenCalledTimes(1);
  });

  it("leave the letters to a field one writes in, and the keys of the browser alone", () => {
    const act = acts();
    render(<><input aria-label="say" /><Toolbar on={{}} chosen hidden={0} act={act} /></>);
    fireEvent.keyDown(screen.getByLabelText("say"), { key: "c", bubbles: true }); fireEvent.keyDown(window, { key: "c", ctrlKey: true });
    expect(act.cut).not.toHaveBeenCalled();
  });

  it("say what the ruler found, and what it waits for", () => {
    const { rerender } = render(<Readout tool="measure" found={null} />);
    expect(screen.getByRole("status").textContent).toMatch(/Press two points/);
    rerender(<Readout tool="measure" found={{}} />); expect(screen.getByRole("status").textContent).toMatch(/second point/);
    rerender(<Readout tool="measure" found={{ whole: 0.05, x: 0.03, y: 0.04, z: 0 }} />); expect(screen.getByRole("status").textContent).toMatch(/50\.0 mm.*across 30\.0 mm.*deep 0 mm.*high 40\.0 mm/);
  });
});
