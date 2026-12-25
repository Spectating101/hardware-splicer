import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const stage = vi.hoisted(() => ({ api: null, args: null })); let card = "A real card";
vi.mock("./show.js", () => ({ show: vi.fn(async (el, args) => { stage.args = args; stage.api = { things: [{ key: "thing", danger: null }], paint: vi.fn(), places: vi.fn(() => []), dispose: vi.fn() }; return stage.api; }) }));
const { default: DeviceView } = await import("./DeviceView.jsx");
const map = { id: "oven", name: "Microwave oven", drawn: { glb: "1" }, modules: [{ id: "plate", name: "Glass plate", function: "Turns the food", gives: [], joined: { how: "lies", to: [] } }, { id: "hot", name: "High voltage: transformer", function: "Feeds the magnetron", gives: [], joined: { how: "wires", to: [] }, stays: { say: "The capacitor can kill.", evidence: ["e1"] } }] };
beforeEach(() => { stage.api = null; card = "A real card"; vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => ({ getExtension: () => null, RENDERER: 1, getParameter: () => card })); });

describe("one device to look at", () => {
  it("marks what is suspected and what is at fault, says it in words, and hands a click on", async () => {
    const onPick = vi.fn(); const { rerender } = render(<DeviceView map={map} marks={{ plate: "suspect" }} onPick={onPick} />); await waitFor(() => expect(stage.api?.paint).toHaveBeenLastCalledWith("thing", { plate: 0xffa030 }));
    fireEvent.click(await screen.findByRole("button", { name: "Glass plate: suspect" })); expect(onPick).toHaveBeenLastCalledWith("plate"); await act(async () => { stage.args.onPick(null, null); }); expect(onPick).toHaveBeenLastCalledWith(null);
    rerender(<DeviceView map={map} marks={{ plate: "cleared", hot: "fault" }} chosen="plate" onPick={onPick} />); await waitFor(() => expect(stage.api.paint).toHaveBeenLastCalledWith("thing", { hot: 0xff3a28, plate: 0x6fb0ff })); expect(screen.getByRole("button", { name: "High voltage: at fault" })).toBeInTheDocument();
    expect(screen.getByText("What HS knows of this kind of device, not of yours.")).toBeInTheDocument();
  });
  it("tells at the part itself why it stays shut", async () => {
    render(<DeviceView map={map} />); await waitFor(() => expect(stage.api).not.toBeNull()); await act(async () => { stage.args.tell({ over: { key: "thing", part: "hot", at: [10, 10] } }); }); expect(await screen.findByText("The capacitor can kill.")).toBeInTheDocument();
  });
  it("shows the plain map, with the same marks and nothing to take out, where nobody has drawn it or no card draws", () => {
    const onPick = vi.fn(); const { unmount } = render(<DeviceView map={{ ...map, drawn: undefined }} marks={{ plate: "fault" }} onPick={onPick} />); expect(screen.getByTestId("inside-map")).toBeInTheDocument(); fireEvent.click(screen.getByRole("button", { name: /Glass plate.*at fault/ })); expect(onPick).toHaveBeenCalledWith("plate"); expect(screen.queryByRole("button", { name: /^Take/ })).toBeNull(); unmount();
    card = "SwiftShader"; render(<DeviceView map={map} />); expect(screen.getByTestId("inside-map")).toBeInTheDocument(); expect(stage.api).toBeNull();
  });
});
