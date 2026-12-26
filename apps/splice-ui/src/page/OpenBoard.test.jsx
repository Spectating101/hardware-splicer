import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OpenBoard } from "./OpenBoard.jsx";

vi.mock("../bench/ModelViewer3D.jsx", () => ({ default: () => null }));

const box = (x, y, w, h) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]];
const board = (edges) => ({ title: "two", from: "two.kicad_pcb", at: "26 December 2026", size_mm: [70, 30], unnamed: false,
  circuit: { name: "two", board: "two.kicad_pcb", from: "board", nets: [], way: [], not_told: [], blocks: [{ name: "Other parts", parts: ["R1"] }], parts: [{ ref: "R1", value: "1k", kind: "resistor", what: "resistor", does: "Holds the line low", says: null, pins: [] }] },
  geometry: { bbox: { x: 0, y: 0, w: 70, h: 30 }, edges, thickness: 1.6, tracks: [], vias: [], pours: [], parts: [{ ref: "R1", at: [10, 10], rotation: 0, layer: "F.Cu", box: [8, 9, 12, 11], shapes: [], footprint: "R:R" }] } });
/** A reader that says of every file what ``said`` is. */
const reader = (said) => () => { const w = { postMessage: (m) => { if (m) queueMicrotask(() => { w.onmessage({ data: { ready: true } }); w.onmessage({ data: { id: m.id, board: said } }); }); }, terminate: () => {} }; return w; };
const bring = async (edges) => {
  const { container } = render(<OpenBoard reader={reader(board(edges))} />);
  const file = new File(["(kicad_pcb)"], "two.kicad_pcb"); file.arrayBuffer = async () => new ArrayBuffer(8);
  fireEvent.change(container.querySelector("input[type=file]"), { target: { files: [file] } });
  await screen.findByRole("heading", { name: "two" }); return container;
};

describe("a board that is brought to the page without a server", () => {
  beforeEach(() => { vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, json: async () => ({}) }))); vi.spyOn(console, "warn").mockImplementation(() => {}); });
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it.each([["several boards", [box(0, 0, 40, 30), box(50, 0, 20, 20)], /several pieces/], ["an open edge", [[[0, 0], [40, 0], [40, 30]]], /edge is not closed/]])("says of a file with %s that it cannot be drawn here, and still tells what its parts do", async (_, edges, why) => {
    const container = await bring(edges);
    expect(screen.getByText(why).textContent).toMatch(/cannot be drawn here/); expect(container.querySelector("svg.fl, .bd-stage")).toBeNull();
    expect(screen.getByText("Holds the line low")).toBeTruthy(); expect(screen.queryByRole("button", { name: "Save as a page" })).toBeNull();
  });
});
