import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { PartSheet } from "./Sheets.jsx";

const map = (id, joined) => ({ id, name: "Android phone", modules: [{ id: "main_board", name: "Main board" }, { id: "display", name: "Screen" }, { id: "sim_board", name: "SIM board", ...(joined && { joined }) }], splices: [], hazards: [] });
const serve = (answer) => vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, json: async () => answer })));
const part = { key: "p1", name: "SIM board", module: "sim_board", device: "d1", bodies: ["sim"], fate: "used", says: "Stays.", inside: true };
const show = (id) => render(<PartSheet part={part} model={{ devices: [{ key: "d1", name: "Xiaomi 11 Lite 5G", map: id, letter: "A", colour: "#333" }], parts: [part, { ...part, key: "p2", module: "display", name: "Glass and screen" }] }} faults={[]} steps={[]} joins={[]} onPanel={() => {}} onPick={() => {}} onClose={() => {}} />);
const fact = (name) => screen.getByText(name).parentElement;
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("what a part of an old device hangs on", () => {
  it("is said by the device's map, apart from the joins of the design", async () => {
    serve(map("phone-1", { how: ["screws", "press connector"], to: ["main_board", "display"], say: "Four screws." }));
    show("phone-1");
    expect(await screen.findByText("Inside the device")).toBeInTheDocument();
    expect(fact("Inside the device")).toHaveTextContent("by its map: screws and press connector to main board, glass and screen. Four screws.");
    expect(fact("Joined to, in this design")).toHaveTextContent("nobody has written it down");
  });

  it("is not made up where the map does not say it", async () => {
    serve(map("phone-2"));
    show("phone-2");
    await screen.findByText("Joined to");
    expect(screen.queryByText("Inside the device")).toBeNull();
  });
});
