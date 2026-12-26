import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RepairPage } from "./Repair.jsx";
import { Ide } from "./ide.jsx";

vi.mock("./ModelViewer3D.jsx", () => ({ default: ({ onPick, paint }) => <button type="button" data-testid="model" data-lit={[...paint.chosen].join(" ")} onClick={() => onPick("Q1")}>model</button> }));
vi.mock("../page/plate.js", () => ({ partsOf: async () => [], plateOf: async () => "blob:x" }));
vi.mock("../page/shapes.js", () => ({ shapesAt: () => null }));

const part = (ref, does, kind = "part") => ({ ref, value: ref, kind, what: kind, does, says: null, pins: [] });
const CIRCUIT = { name: "hub", board: "hub.kicad_pcb", parts: [part("J1", null, "plug"), part("Q1", "Switches J1"), part("U1", "Runs the program", "controller")], nets: [{ net: "/VIN", name: "VIN", kind: "power", says: "Carries power", ends: [{ ref: "J1", pin: "1" }, { ref: "U1", pin: "8" }] }],
  blocks: [{ name: "Controller", parts: ["U1", "Q1"] }], way: [{ net: "/VIN", by: "J1", after: null }], not_told: ["J1"] };
const BOARD = { id: "r-1", let: null, want: "understand", board: true, words: "", name: "hub", pictures: [], files: [{ name: "hub.kicad_pcb", kind: "board", bytes: 5 }], going: false, work: null, asked: false, map: null, answered: [], left_out: [], never: [], cost: null, circuits: [], shape: null, known: { name: "hub", say: "" }, inside: [], feeds: [], seen_joins: [], said: {}, which: [], strange: [], look: null, find: null };

let calls; let circuits;
beforeEach(() => {
  calls = []; circuits = null; URL.revokeObjectURL = () => {};
  vi.stubGlobal("fetch", vi.fn(async (url, init = {}) => {
    const at = String(url).replace(/^\/api/, ""); calls.push([init.method ?? "GET", at, typeof init.body === "string" ? JSON.parse(init.body) : null]);
    const body = /boards\?|boards$/.test(at) ? await new Promise((done) => { circuits = () => done({ circuits: [CIRCUIT] }); }) : /geometry/.test(at) ? { edges: [1] }
      : /check/.test(at) ? { found: [{ says: "Pin 1 of J1 and a track (GND) touch each other.", refs: ["J1"] }], more: 0, close: 4, ran: "KiCad 9", failed: null } : at === "/v1/repairs" ? { repairs: [], lookers: [], shaper: { ready: true } } : BOARD;
    return { ok: true, status: 200, json: async () => body };
  }));
});
afterEach(() => vi.unstubAllGlobals());
const wide = { wide: true, title: document.createElement("div"), side: null, status: null };
const show = () => render(<Ide.Provider value={wide}><RepairPage id="r-1" /></Ide.Provider>);

describe("beside a board", () => {
  it("draws the board while its circuit is still being read, and offers no photographs and nobody to look at it", async () => {
    show();
    expect(await screen.findByTestId("model")).toBeTruthy();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Board"]);
    expect(screen.queryByText(/looked at|what I wrote|photograph/i)).toBeNull(); expect(screen.getByRole("button", { name: "Delete this" })).toBeTruthy();
    circuits(); expect(await screen.findByRole("heading", { name: "The whole board" })).toBeTruthy();
  });

  it("walks through it on the board itself, and opens a part only for the person who chose it", async () => {
    show(); await screen.findByTestId("model"); circuits(); await screen.findByRole("heading", { name: "The whole board" });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("heading", { name: "Power in: VIN" })).toBeTruthy(); expect(screen.queryByTestId("circuit-sheet")).toBeNull();
    fireEvent.click(screen.getByTestId("model")); expect(within(await screen.findByTestId("circuit-sheet")).getByRole("heading", { name: "Q1" })).toBeTruthy();
  });

  it("looks for faults when asked, shows where, and never calls nothing found a pass", async () => {
    show(); await screen.findByTestId("model"); circuits(); fireEvent.click(await screen.findByRole("button", { name: "Check it for faults" }));
    expect(await screen.findByText(/touch each other/)).toBeTruthy(); expect(screen.getByText(/That is not a test of the board/)).toBeTruthy(); expect(screen.getByText(/4 places lie closer than KiCad's usual rules/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show J1" })); expect(screen.getByTestId("circuit-sheet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Save as a page" }).getAttribute("href")).toMatch(/boards\/page\?name=hub.kicad_pcb$/);
  });

  it("says which parts nobody can explain, and turns to mending when the board on the table does not work", async () => {
    show(); await screen.findByTestId("model"); circuits(); fireEvent.click(await screen.findByRole("button", { name: "1 part not explained" })); expect(document.querySelector(".bs-silent").textContent).toMatch(/do not say what these are for\.J1$/);
    fireEvent.click(screen.getByRole("button", { name: "Mine does not work" })); await waitFor(() => expect(calls.at(-1)).toEqual(["POST", "/v1/repairs/r-1/words", { want: "repair" }]));
  });
});
