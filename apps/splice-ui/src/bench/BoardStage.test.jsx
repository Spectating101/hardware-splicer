import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BoardStage } from "./BoardStage.jsx";
import { keyOf } from "./circuit.js";

const mocks = vi.hoisted(() => ({ none: false, why: null }));
vi.mock("./ModelViewer3D.jsx", async () => {
  const { useEffect } = await import("react");
  return { default: function Viewer({ url, paint, labels, onUnits }) { useEffect(() => { onUnits(["R1", "U1"]); }, [onUnits]); return <p data-testid="model" data-url={url} data-lit={[...paint.chosen].join(" ")}>{(labels ?? []).map((l) => l.text).join(" ")}</p>; } };
});
vi.mock("../page/plate.js", () => ({ partsOf: async () => [], plateOf: async () => { if (mocks.why) throw new Error(mocks.why); return "blob:own"; } }));
vi.mock("../page/shapes.js", () => ({ shapesAt: () => ({ none: async () => mocks.none }) }));

const part = (ref) => ({ ref, value: "", kind: "resistor", what: "resistor", does: null, says: null, pins: [] });
const CIRCUIT = { name: "b", board: "b.kicad_pcb", parts: [part("R1"), part("R1 (2)"), part("U1")], nets: [], blocks: [], way: [] };
const geometry = async () => ({ edges: [[[0, 0], [1, 0]]], parts: [], tracks: [], vias: [] });
const circuits = [CIRCUIT];
const show = (chosen = null) => render(<BoardStage circuits={circuits} n={0} chosen={chosen} onPick={() => {}} url="/kicad.glb" geometry={geometry} title="b" shapes="/shapes/" />);
const drawn = async () => (await screen.findByTestId("model")).dataset.url;

describe("who draws a board", () => {
  beforeEach(() => { mocks.none = false; mocks.why = null; vi.spyOn(console, "warn").mockImplementation(() => {}); URL.revokeObjectURL = () => {}; });
  afterEach(() => vi.restoreAllMocks());

  it("is this page where it has the shapes and the edge is whole", async () => { show(); expect(await drawn()).toBe("blob:own"); });
  it("is KiCad where no shapes were prepared: every part would be a grey block", async () => { mocks.none = true; show(); expect(await drawn()).toBe("/kicad.glb"); });
  it("is KiCad where the edge cannot be read as one board", async () => { mocks.why = "not closed"; show(); expect(await drawn()).toBe("/kicad.glb"); });
  it("lights the second part of a name under the name that is written on it", async () => {
    show(keyOf(0, "part", "R1 (2)")); await waitFor(() => expect(screen.getByTestId("model").dataset.lit).toBe("R1")); expect(screen.getByTestId("model").textContent).toBe("R1");
  });
});
