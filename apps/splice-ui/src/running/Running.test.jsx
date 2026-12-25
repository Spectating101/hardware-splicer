import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const made = { about: { views: [["whole", "Whole"]], key: [["#fff", "12 V"]], honest: "Computed by HS. Nothing is built." }, runs: [{ name: "Switch on", kind: "power", says: "START is pressed." }, { name: "Too much", kind: "cut", says: "It cuts." }], names: ["Relay K1"], choose: vi.fn(), view: vi.fn(), play: vi.fn(), speed: vi.fn(), casing: vi.fn(), sound: vi.fn(), dispose: vi.fn() };
const show = vi.fn(async (el, { tell }) => { queueMicrotask(() => tell({ t: 1, seconds: 4, run: 0, pace: 0.05, playing: true, seen: "whole", big: "0.65 A", small: "limit 0.50 A", over: true, places: [["Relay K1", 1, 2, true]] })); return made; });
vi.mock("./show.js", () => ({ show: (...a) => show(...a) }));
const { default: Running } = await import("./Running.jsx");
const { titleOf } = await import("./stages/plain.js");

let host; let root; const close = vi.fn();
const open = async (play) => { await act(async () => { root.render(<Running url="/m.glb" play={play} title="Test box" onClose={close} />); }); await vi.waitFor(() => { if (!host.querySelector(".rn[data-ready]")) throw new Error("not yet"); }); };
const press = (name) => act(async () => { [...host.querySelectorAll("button")].find((b) => b.textContent.endsWith(name)).click(); });
beforeEach(() => { host = document.createElement("div"); document.body.append(host); root = createRoot(host); });
afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.clearAllMocks(); });

describe("a design that runs", () => {
  it("offers its runs, and always says what of it is computed", async () => {
    await open({ runs: [{}, {}] });
    expect(host.querySelector(".rn-true").textContent).toBe("Computed by HS. Nothing is built.");
    await press("Too much");
    expect(made.choose).toHaveBeenCalledWith(1);
    await press("Pause");
    expect(made.play).toHaveBeenCalledWith(false);
  });
  it("says when the design has changed since it was simulated", async () => {
    await open({ runs: [{}], older: true });
    expect(host.querySelector(".rn-true").textContent).toContain("this is an older run");
  });
  it("goes back on Escape, and leaves nothing drawing behind it", async () => {
    await open({ runs: [{}] });
    await act(async () => { window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); });
    expect(close).toHaveBeenCalled();
    await act(async () => root.render(null));
    expect(made.dispose).toHaveBeenCalled();
  });
});

describe("a scene that acts by itself", () => {
  it("brings its own words and keys, and needs no kept run", async () => {
    const dispose = vi.fn(); show.mockImplementationOnce(async () => ({ alone: true, dispose })); const ask = vi.fn();
    await act(async () => { root.render(<Running url="/m_live.glb" ask={ask} title="Slim deck" onClose={close} />); });
    await vi.waitFor(() => { if (!host.querySelector(".rn[data-alone]")) throw new Error("not yet"); });
    expect(show.mock.calls[0][1].ask).toBe(ask);
    expect([".rn-bar", ".rn-true"].map((c) => host.querySelector(c))).toEqual([null, null]);
    expect(host.querySelector(".rn-read").hidden).toBe(true);
    await act(async () => { window.dispatchEvent(new KeyboardEvent("keydown", { key: " " })); window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); });
    expect(close).toHaveBeenCalledOnce();
    await act(async () => root.render(null));
    expect(dispose).toHaveBeenCalled();
  });
});

describe("the names of runs nobody has worded", () => {
  it("are what is tried, not what is asked each time", () => {
    expect(["When cat near: pump is on", "When depth is below 2 cm: pump is off"].map(titleOf)).toEqual(["Cat near", "Depth is below 2 cm"]);
  });
});
