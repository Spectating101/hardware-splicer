import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { answered, silent } from "./answering.js";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Bench from "./Bench.jsx";
import { fits } from "./Palette.jsx";

vi.mock("../stage/DeviceView.jsx", () => ({ default: ({ chosen, onPick }) => <button type="button" data-testid="device" data-chosen={chosen ?? ""} onClick={() => onPick("feed")}>the device</button> }));

const row = (id, title, more = {}) => ({ id, title, state: "done", stage: "finished", started_at: 5, finished_at: 5, ok: null, kept: true, slug: title.toLowerCase().replace(/ /g, "-"), version: 1, summary: `${title}.`,
  standing: { state: "reviewed", says: "Reviewed, not built", why: "A second agent read it" }, have: [], ...more });
const DECK = row("k1", "Slim deck"); const BOX = row("k2", "Test box");
const project = (title) => ({ slug: title, title, summary: `${title} in one line.`, standing: DECK.standing, goal: "", have: [], cost: { total_ntd: 2550, shop: 0, used: 2400, estimate: 150, unpriced: 0 }, pictures: [], models: [],
  parts: [{ name: "Glass fuse", qty: 2, from: "buy", unit_ntd: 12, price: "shop", link: "https://shop.example/p" }, { name: "Hinge", qty: 1, from: "salvage", donor: "an old phone" }],
  steps: [{ label: "1", title: "Open the phone", text: "Warm the back.", check: "The back is off." }],
  tests: [{ says: "It is 14 mm thick", result: "passed", how: "calculated" }, { says: "The hinge holds", result: "not_tested", how: "by hand" }, { says: "As thin as a Duo", result: "failed", how: "calculated" }],
  reviews: [], open: [{ says: "Which phones", blocks: true }], docs: [{ path: "design/DESIGN.md", name: "The whole design" }] });
const FILES = [{ path: "design/DESIGN.md", bytes: 900, kind: "document" }];
const MAP = { id: "inkjet", name: "Inkjet printer", covers: "Printers for the home.", examined: [{ model: "Epson L3110" }], gives: [1, 2], splices: [{ function: "slow turntable", keep: ["feed"], remove: ["board"], effort: "3 h", supply: "12 V", control: "a driver", limits: "", done_before: null, leave_out: [], evidence: [] }],
  modules: [{ id: "feed", name: "Paper feed: roller and motor", function: "Turns a roller", alone: "yes", needs: [{ what: "signal", say: "a" }, { what: "signal", say: "b" }], provides: [], open: "", evidence: [], joined: { to: [] } }, { id: "board", name: "Main board", function: "Runs it", alone: "no", needs: [], provides: [], open: "", evidence: [], joined: { to: [] } }],
  without: [], open: [], evidence: {}, hazards: [{ rule: "Never open the supply.", say: "It holds a charge." }] };
const REPAIR = { id: "r-1", let: "", want: "repair", words: "It takes no paper.", name: "Epson L3110", pictures: [], files: [], going: false, work: null, asked: false, map: "inkjet", answered: [], left_out: [], never: [{ rule: "Never reach in.", say: "It moves." }], cost: {}, seen_joins: [],
  known: { name: "Epson L3110", say: "an inkjet printer", map_name: "Inkjet printer", doubt: "", near: false }, inside: [{ id: "feed", name: "Paper feed", function: "moves the sheet", gone: false }], feeds: [], said: {}, look: null,
  find: { end: "nothing", says: "", next: null, left: [], out: [], fault: null } };

const CIRCUIT = { name: "board", board: null, parts: [
  { ref: "U1", value: "ATtiny85", kind: "controller", what: "controller", does: "Runs the program: works J1 (LAMP)", says: "20 MHz AVR", sheet: "https://a.example/t.pdf", number: "ATTINY85", pins: [{ pin: "5", name: "PB0", net: "/G" }, { pin: "8", name: "VCC", net: "/+5V" }, { pin: "2", name: "PB3", net: null }] },
  { ref: "Q1", value: "AO3400", kind: "nmos", what: "transistor, switches to ground", does: "Switches J1 (LAMP) on, when U1 makes PB0 high", says: null, sheet: null, number: null, pins: [{ pin: "1", name: "G", net: "/G" }] },
  { ref: "J1", value: "LAMP", kind: "plug", what: "plug", does: null, says: null, sheet: null, number: null, pins: [{ pin: "1", name: "", net: "/+5V" }] }],
  nets: [{ net: "/+5V", name: "+5V", kind: "power", volts: 5, volts_from: null, says: "Carries power; feeds U1 and J1 (LAMP)", ends: [{ ref: "U1", pin: "8", name: "VCC" }, { ref: "J1", pin: "1", name: "" }] }, { net: "/G", name: "G", kind: "signal", volts: null, volts_from: null, says: "A signal between U1 (PB0) and Q1", ends: [{ ref: "U1", pin: "5", name: "PB0" }, { ref: "Q1", pin: "1", name: "G" }] }],
  blocks: [{ name: "Controller", parts: ["U1"] }, { name: "Switches LAMP", parts: ["J1", "Q1"] }], way: [{ net: "/+5V", by: "J1", after: null }], not_told: ["J1"], from: "schematic" };

let width; let answers;
beforeEach(() => {
  width = 1440;
  vi.stubGlobal("matchMedia", (q) => ({ matches: width >= Number(/min-width: (\d+)px/.exec(q)?.[1] ?? 1e9), addEventListener: () => {}, removeEventListener: () => {} }));
  HTMLDialogElement.prototype.showModal ??= function show() { this.open = true; };
  HTMLDialogElement.prototype.close ??= function close() { this.open = false; };
  const made = (t) => ({ id: "x", project: project(t), files: FILES, parts: { rows: [] }, not_tested: [], failures: [], gate_problems: [], tested: [], claim_boundary: "Nothing was built." });
  answers = { "/v1/builds": { designers: [], builds: [BOX, DECK] }, "/v1/builds/k1": { ...DECK, turns: [], request: { goal: "", have: [], budget_ntd: null }, result: null }, "/v1/builds/k2": { ...BOX, turns: [], request: { goal: "", have: [], budget_ntd: null }, result: null },
    "/v1/builds/k1/made": made("Slim deck"), "/v1/builds/k2/made": made("Test box"), "/v1/bench/jobs": { jobs: [{ name: "cabinet", title: "test cabinet", ok: true, quote_ntd: 1200 }], heldout_jobs: [] }, "/v1/bench/design-boards": { boards: [] },
    "/v1/splice-maps": { maps: [{ id: "inkjet", name: "Inkjet printer", gives: [1, 2], splices: 1 }] }, "/v1/splice-maps/inkjet": MAP, "/v1/repairs": { repairs: [{ id: "r-1", name: "Epson L3110", want: "repair" }], lookers: [] }, "/v1/repairs/r-1": REPAIR };
  vi.stubGlobal("fetch", vi.fn(async (url) => {
    const at = new URL(String(url).replace(/^\/api/, ""), "http://x");
    if (at.pathname.endsWith("/file")) return { ok: true, status: 200, text: async () => "# The deck\n\nTwo phones." };
    const body = answers[at.pathname];
    return { ok: Boolean(body), status: body ? 200 : 404, json: async () => body ?? {} };
  }));
  window.localStorage.clear();
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const open = (query = "") => { window.history.replaceState({}, "", `/${query}`); return render(<Bench />); };
const bar = () => document.querySelector(".ide-title");

describe("the workbench", () => {
  it("opens on the project one was in, and else on the newest", async () => {
    open();
    await waitFor(() => expect(within(bar()).getByRole("heading").textContent).toBe("Test box"));
    fireEvent.click(within(screen.getByRole("complementary", { name: "Projects" })).getByRole("button", { name: /Slim deck/ }));
    await waitFor(() => expect(within(bar()).getByRole("heading").textContent).toBe("Slim deck"));
    cleanup(); open();
    await waitFor(() => expect(within(bar()).getByRole("heading").textContent).toBe("Slim deck"));
  });

  it("keeps the work, its lists, what is wrong and what can be said about it on one screen", async () => {
    open("?build=k1");
    const side = await screen.findByRole("complementary", { name: "Projects" });
    await within(side).findByText("Glass fuse");
    expect(within(side).getByRole("button", { name: /Slim deck/ }).getAttribute("aria-current")).toBe("true");
    expect(within(side).getByRole("button", { name: "The whole design" })).toBeTruthy();
    const dock = screen.getByRole("region", { name: "Dock" });
    expect(within(dock).getByRole("tab", { name: /Problems/ }).textContent).toBe("Problems2");
    expect(within(dock).getByRole("row", { name: /As thin as a Duo/ })).toBeTruthy();
    fireEvent.click(within(dock).getByRole("tab", { name: /Tests/ }));
    expect(within(dock).getByText("It is 14 mm thick")).toBeTruthy();
    expect(screen.getByRole("contentinfo").textContent).toMatch(/Reviewed, not built.*NT\$2,550.*Engine running/);
  });

  it("opens the parts and a document over the work and leaves the rest where it is", async () => {
    open("?build=k1");
    fireEvent.click(await screen.findByRole("tab", { name: "Parts and cost" }));
    expect((await screen.findAllByRole("row", { name: /Glass fuse.*Shop page/ })).length).toBe(1);
    expect(screen.getByRole("region", { name: "Dock" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "The whole design" }));
    expect(await screen.findByText("Two phones.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Close (?!the dock)/ }));
    await waitFor(() => expect(screen.queryByText("Two phones.")).toBeNull());
  });

  it("says what it is in figures and what one can do, and keeps the prose folded", async () => {
    open("?build=k1");
    const beside = await screen.findByRole("region", { name: "About this project" });
    expect(within(beside).getByRole("button", { name: /Cost/ }).textContent).toBe("CostNT$2,550");
    expect(within(beside).getByRole("button", { name: /^Tests/ }).textContent).toBe("Tests1 hold, 1 fail, 1 not tested");
    expect(beside.querySelector(".ide-about").open).toBe(false);
    const doing = within(beside).getByRole("group", { name: "What you can do" });
    expect(within(doing).queryByRole("button", { name: "Compare versions" })).toBeNull(); // there is only one
    URL.createObjectURL = vi.fn(() => "blob:x"); URL.revokeObjectURL = () => {};
    fireEvent.click(within(doing).getByRole("button", { name: "Shopping list" }));
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    fireEvent.click(within(doing).getByRole("button", { name: "Check before I buy" }));
    expect((await screen.findByRole("tab", { name: "Before I buy" })).getAttribute("aria-selected")).toBe("true");
  });

  it("tells what each component does, where its pins go, and what a wire carries", async () => {
    answers["/v1/builds/k1/circuits"] = { circuits: [CIRCUIT] };
    open("?build=k1");
    fireEvent.click(await screen.findByRole("tab", { name: /^Circuit/ }));
    const dock = screen.getByRole("region", { name: "Dock" });
    expect(within(dock).getByRole("row", { name: /^Q1/ }).textContent).toBe("Q1AO3400Switches J1 (LAMP) on, when U1 makes PB0 high");
    expect(within(dock).getByRole("row", { name: /^J1/ }).textContent).toMatch(/The connections do not say/);
    fireEvent.click(within(dock).getByRole("button", { name: "U1" }));
    let beside = screen.getByTestId("circuit-sheet");
    expect(within(beside).getByRole("heading", { name: "U1, ATtiny85" })).toBeTruthy();
    expect(within(beside).getByRole("link", { name: "Data sheet" }).getAttribute("href")).toBe("https://a.example/t.pdf");
    expect(within(beside).getByText("1 pin is not used.")).toBeTruthy();
    expect(within(beside).getByText(/not measured/)).toBeTruthy();
    fireEvent.click(within(beside).getByRole("button", { name: "+5V" }));
    beside = screen.getByTestId("circuit-sheet");
    expect(within(beside).getByText("Carries power; feeds U1 and J1 (LAMP).")).toBeTruthy();
    fireEvent.click(within(beside).getByRole("button", { name: "J1" }));
    expect(within(screen.getByTestId("circuit-sheet")).getByRole("heading", { name: "J1, LAMP" })).toBeTruthy();
    fireEvent.click(within(dock).getByRole("button", { name: "Wires" }));
    expect(within(dock).getAllByRole("row").slice(1).map((r) => r.children[2].textContent)).toEqual(["U1, J1", "U1, Q1"]);
    fireEvent.change(within(dock).getByRole("searchbox"), { target: { value: "pb0" } });
    expect(within(dock).getAllByRole("row")).toHaveLength(2);
  });

  it("holds one version against another", async () => {
    answers["/v1/builds"].builds = [{ ...DECK, id: "k3", after: "k1", version: 2, started_at: 9 }, DECK, BOX];
    answers["/v1/builds/k3"] = { ...answers["/v1/builds/k1"], id: "k3", version: 2 };
    const next = project("Slim deck"); next.parts = [{ ...next.parts[0], unit_ntd: 20 }, next.parts[1]]; next.cost = { ...next.cost, total_ntd: 2566 };
    answers["/v1/builds/k3/made"] = { ...answers["/v1/builds/k1/made"], project: next };
    open("?build=k3&panel=compare");
    const line = await screen.findByRole("row", { name: /Glass fuse/ });
    expect([...line.children].map((c) => c.textContent)).toEqual(["~Glass fuse", "2 × NT$12", "2 × NT$20"]);
    expect(document.querySelector(".ide-compare header").textContent).toMatch(/Version 2 against.*NT\$2,566\+16/);
  });

  it("goes anywhere by a few letters", async () => {
    const user = userEvent.setup();
    open("?build=k1");
    await screen.findByRole("tab", { name: "Parts and cost" });
    await user.keyboard("{Control>}k{/Control}");
    await user.type(screen.getByRole("combobox", { name: "Go to" }), "fuse");
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Glass fusepart"]);
    await user.keyboard("{Enter}");
    expect(screen.queryByRole("combobox", { name: "Go to" })).toBeNull();
    expect(await within(screen.getByRole("region", { name: "About this project" })).findByRole("heading", { name: "Glass fuse" })).toBeTruthy();
    await user.keyboard("{Control>}k{/Control}");
    await user.type(screen.getByRole("combobox", { name: "Go to" }), "zzz");
    expect(screen.getByText("Nothing here is called that.")).toBeTruthy();
  });

  it("puts the start of a name before the start of a word, and wants every word", () => {
    expect([fits("Fuse holder", "fuse"), fits("Glass fuse", "fuse"), fits("Refused", "fuse"), fits("Glass fuse", "fuse red")]).toEqual([3, 2, 1, 0]);
  });

  it("remembers where its edges were put", async () => {
    open("?build=k1");
    const edge = await screen.findByRole("separator", { name: "Height of the dock" });
    const was = Number(edge.getAttribute("aria-valuenow"));
    fireEvent.keyDown(edge, { key: "ArrowUp" });
    expect(Number(edge.getAttribute("aria-valuenow"))).toBe(was + 16);
    fireEvent.click(screen.getByRole("button", { name: "Close the dock" }));
    cleanup(); open("?build=k1");
    fireEvent.click(await screen.findByRole("button", { name: "Open the dock" }));
    expect(Number(screen.getByRole("separator", { name: "Height of the dock" }).getAttribute("aria-valuenow"))).toBe(was + 16);
  });

  it("shows a device with its parts under it and the chosen one beside it", async () => {
    open("?map=inkjet");
    fireEvent.click(await screen.findByTestId("device"));
    const beside = screen.getByRole("region", { name: "What is chosen" });
    expect(within(beside).getByRole("heading", { name: /Paper feed: roller and motor/ })).toBeTruthy();
    const line = within(screen.getByRole("region", { name: "Dock" })).getByRole("row", { name: /Paper feed/ });
    expect(line.getAttribute("data-on")).toBe("true");
    expect(line.lastChild.textContent).not.toMatch(/,/); // one need said twice is one need
    fireEvent.click(screen.getByRole("tab", { name: /Can become/ }));
    fireEvent.click(screen.getByRole("button", { name: "Slow turntable" }));
    expect(within(beside).getByText("12 V")).toBeTruthy();
  });

  it("mends a thing with the device in the middle and the next step beside it", async () => {
    open("?repair=r-1");
    await screen.findByTestId("device");
    expect(within(bar()).getByRole("heading").textContent).toBe("Epson L3110");
    const todo = screen.getByRole("region", { name: "What to do" });
    expect(within(todo).getByRole("heading", { name: "What is wrong with it?" })).toBeTruthy();
    const dock = screen.getByRole("region", { name: "Dock" });
    expect(within(dock).getByRole("group", { name: "Paper feed" })).toBeTruthy();
    fireEvent.click(within(dock).getByRole("tab", { name: /Never do/ }));
    expect(within(dock).getByText("Never reach in.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Photographs" }));
    expect(screen.getByText(/None yet/)).toBeTruthy();
    fireEvent.click(within(todo).getByRole("button", { name: "Delete this" }));
    expect(within(todo).getByRole("button", { name: "Delete it" })).toBeTruthy(); // asked once more, nothing is gone yet
  });

  it("asks of a board what a board does, not what a printer does", async () => {
    answers["/v1/repairs/r-1"] = { ...REPAIR, board: false, want: "repair", words: "", name: "hub", files: [{ name: "hub.kicad_pcb", bytes: 1, kind: "board" }], find: { end: "nothing", left: [], out: [] } };
    open("?repair=r-1");
    const field = await screen.findByLabelText("What does it not do any more?", { selector: "textarea" });
    expect(field.placeholder).toBe("It has power, but no light comes on.");
  });

  it("says at the foot that HS is not answering once it is not, and that it runs again", async () => {
    open("?build=k1");
    await screen.findByText("Engine running");
    act(() => silent());
    expect(screen.queryByText("Engine running")).toBeNull();
    expect(screen.getByRole("contentinfo").textContent).toMatch(/HS is not answering, since \d\d:\d\d/);
    act(() => answered());
    expect(screen.getByText("Engine running")).toBeTruthy();
  });

  it("lists the examples as rows", async () => {
    open("?view=examples");
    const line = await screen.findByRole("row", { name: /Test cabinet/ });
    expect(line.textContent).toMatch(/NT\$1,200/);
  });

  it("gives a narrow window the pages it had", async () => {
    width = 800;
    open();
    expect(await screen.findByText("What do you want to build?")).toBeTruthy();
    expect(document.querySelector(".ide-rail")).toBeNull();
  });
});
