import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const stage = vi.hoisted(() => ({ api: null, args: null }));
vi.mock("./show.js", () => ({ show: vi.fn(async (el, args) => { stage.args = args; stage.api = { things: [{ key: "a", assumed: ["its colour"] }], take: vi.fn(), back: vi.fn(), join: vi.fn(), casing: vi.fn(), run: vi.fn(), view: vi.fn(), dispose: vi.fn() }; return stage.api; }) }));
const { default: GlassStage } = await import("./GlassStage.jsx");

const devices = [{ key: "a", name: "old printer", model: "/a.glb", modules: [{ id: "axis", name: "Slide: rod, belt", function: "Moves something light" }, { id: "supply", name: "Power supply", function: "Feeds it", offers: [{ what: "power", by: "output plug" }] }] },
  { key: "b", name: "old router", model: "/b.glb", modules: [{ id: "brick", name: "Mains adapter", function: "Gives 12 V", offers: [{ what: "power", by: "round plug" }] }] }];
const parts = [["a", "axis"], ["a", "supply"], ["b", "brick"]].map(([device, module]) => ({ key: `${device}:${module}`, device, module, fate: "unsaid" }));
const need = { key: "k1", what: "power", device: "old printer", module: "axis", part: "Slide", by: "two wires", figures: { v: [12, 24], a_max: 1.1 }, sources: [
  { name: "Mains adapter of old router", state: "not_known", why: "the voltage fits; the current only at the right end", gives_v: 12 }, { name: "Power supply of old printer", state: "refused", why: "it is given 42 V", gives_v: 42 }] };
const rows = [{ key: "n:k1", need, join: null }];
const made = () => ({ devices, parts, rows, onPick: vi.fn(), onTake: vi.fn(), onJoin: vi.fn() });
const open = async (p) => { const got = render(<GlassStage {...p} />); await waitFor(() => expect(stage.api).not.toBeNull()); await screen.findByRole("button", { name: "Stop" }); return got; };
const takeOut = async (key, part) => { await act(async () => { stage.args.onPick(key, part); }); await act(async () => { stage.args.tell({ over: null, held: { key, part, at: [10, 10], needs: [{ by: "two wires", at: [20, 20] }] } }); }); };
beforeEach(() => { stage.api = null; vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ getExtension: () => null, RENDERER: 1, getParameter: () => "A real card" }); });

describe("devices of clear glass on the stage", () => {
  it("takes a part out by a click, and shows the map's figures beside it", async () => {
    const p = made(); await open(p); await takeOut("a", "axis");
    expect(stage.api.take).toHaveBeenCalledWith("a", "axis"); expect(p.onTake).toHaveBeenCalledWith(parts[0], true); expect(p.onPick).toHaveBeenCalledWith("a:axis");
    expect(screen.getByText("12 to 24 V, up to 1.1 A")).toBeInTheDocument(); expect(screen.getByText("Moves something light")).toBeInTheDocument();
  });
  it("draws the lead of what HS does not refuse by itself, with HS's doubt, and joins only when told", async () => {
    const p = made(); await open(p); await takeOut("a", "axis");
    await waitFor(() => expect(stage.api.join).toHaveBeenLastCalledWith({ key: "b", part: "brick", by: "round plug", need: "two wires", state: "not_known" }), { timeout: 3000 });
    expect(screen.getByRole("status")).toHaveTextContent("Not certain. The voltage fits; the current only at the right end."); expect(p.onJoin).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Join them" })); expect(p.onJoin).toHaveBeenCalledWith(rows[0], need.sources[0]);
  });
  it("lets one see why something is refused, and never offers to join it", async () => {
    await open(made()); await takeOut("a", "axis"); fireEvent.click(await screen.findByRole("button", { name: "Its own power supply, 42 V" }));
    expect(stage.api.join).toHaveBeenLastCalledWith(expect.objectContaining({ part: "supply", state: "refused" })); expect(screen.getByRole("status")).toHaveTextContent("Refused. It is given 42 V."); expect(screen.queryByRole("button", { name: "Join them" })).toBeNull();
  });
  it("puts a part back where it was, and clears the stage behind it", async () => {
    const p = made(); const { unmount } = await open(p); await takeOut("a", "axis"); fireEvent.click(screen.getByRole("button", { name: "Put it back" }));
    expect(p.onTake).toHaveBeenLastCalledWith(parts[0], false); expect(stage.api.back).toHaveBeenCalled(); unmount(); expect(stage.api.dispose).toHaveBeenCalled();
  });
  it("shows a picture where no graphics card draws, and goes in only when asked", async () => {
    HTMLCanvasElement.prototype.getContext.mockReturnValue({ getExtension: () => null, RENDERER: 1, getParameter: () => "SwiftShader" });
    render(<GlassStage {...made()} devices={[{ ...devices[0], still: "/a.webp" }]} />);
    expect(screen.getByAltText("Inside old printer")).toHaveAttribute("src", "/a.webp"); expect(stage.api).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Go in anyway, slowly" })); await waitFor(() => expect(stage.api).not.toBeNull());
  });
});
