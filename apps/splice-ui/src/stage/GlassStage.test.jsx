import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const stage = vi.hoisted(() => ({ api: null, args: null }));
vi.mock("./show.js", () => ({ show: vi.fn(async (el, args) => { stage.args = args; stage.api = { things: [{ key: "a", parts: ["axis", "supply"], assumed: ["its colour"] }], places: vi.fn(() => [{ part: "axis", at: [5, 5] }]), take: vi.fn(), back: vi.fn(), join: vi.fn(), handle: vi.fn(), casing: vi.fn(), run: vi.fn(), view: vi.fn(), probe: vi.fn(() => true), pull: vi.fn(), hear: vi.fn(), others: vi.fn(), apart: vi.fn(), together: vi.fn(), program: vi.fn(), clock: vi.fn(), paint: vi.fn(), call: vi.fn(), become: vi.fn(async ({ bodies }) => ({ groups: [{ id: "device own-1", kind: "device", key: "own-1", bodies: [bodies[0]] }, { id: "unsaid", kind: "unsaid", key: null, bodies: [bodies[1]] }], missing: [bodies[2]] })), mark: vi.fn(), dispose: vi.fn() }; return stage.api; }) }));
const { default: GlassStage, below, beside, clearOf, small, staysShut } = await import("./GlassStage.jsx");

const devices = [{ key: "a", name: "old printer", model: "/a.glb", modules: [{ id: "axis", name: "Slide: rod, belt", function: "Moves something light" }, { id: "supply", name: "Power supply", function: "Feeds it", offers: [{ what: "power", by: "output plug" }] }] },
  { key: "b", name: "old router", model: "/b.glb", modules: [{ id: "brick", name: "Mains adapter", function: "Gives 12 V", offers: [{ what: "power", by: "round plug" }] }] }];
const parts = [["a", "axis"], ["a", "supply"], ["b", "brick"]].map(([device, module]) => ({ key: `${device}:${module}`, device, module, fate: "unsaid" }));
const need = { key: "k1", what: "power", device: "old printer", module: "axis", part: "Slide", by: "two wires", figures: { v: [12, 24], a_max: 1.1 }, sources: [
  { name: "Mains adapter of old router", state: "not_known", why: "the voltage fits; the current only at the right end", gives_v: 12 }, { name: "Power supply of old printer", state: "refused", why: "it is given 42 V", gives_v: 42 }] };
const rows = [{ key: "n:k1", need, join: null }];
const made = () => ({ devices, parts, rows, onPick: vi.fn(), onTake: vi.fn(), onJoin: vi.fn() });
const open = async (p) => { const got = render(<GlassStage {...p} />); await waitFor(() => expect(stage.api).not.toBeNull()); await screen.findByRole("button", { name: "Stop" }); return got; };
const takeOut = async (key, part) => { await act(async () => { stage.args.onPick(key, part); }); fireEvent.click(screen.getByRole("button", { name: "Take this out" })); await act(async () => { stage.args.tell({ over: null, held: { key, part, at: [10, 10], needs: [{ by: "two wires", at: [20, 20] }] } }); }); };
const feed = async () => fireEvent.click(await screen.findByRole("button", { name: /^Feed it/ }));
beforeEach(() => { stage.api = null; vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ getExtension: () => null, RENDERER: 1, getParameter: () => "A real card" }); });

describe("where a word stands", () => {
  it("lets no words cover others: who comes later goes below, and what is clear stays where it was", () => {
    const boxes = [[130, 8, 250, 70], [300, 45, 260, 56], [345, 25, 260, 70], [375, 187, 230, 40], [700, 30, 100, 40]]; const high = below(boxes); expect(high[0]).toBe(8); expect(high[4]).toBe(30);
    const put = boxes.map(([x, , w, h], i) => [x, high[i], w, h]); for (const [i, p] of put.entries()) for (const q of put.slice(i + 1)) expect(p[0] < q[0] + q[2] && q[0] < p[0] + p[2] && p[1] < q[1] + q[3] && q[1] < p[1] + p[3]).toBe(false);
  });
  it("is beside the part and inside the window, never on the part", () => {
    const box = [200, 200, 700, 330]; const size = [900, 560];
    for (const [kind, at] of [["name", [450, 200]], ["need", [260, 230]], ["piece", [300, 300]]]) { const word = [150, 24]; const [x, y] = beside(kind, at, box, size, word); expect(x).toBeGreaterThanOrEqual(10); expect(x + word[0]).toBeLessThanOrEqual(890); expect(y + word[1] <= box[1] || y >= box[3]).toBe(true); }
  });
});

describe("devices of clear glass on the stage", () => {
  it("goes to the nearest place that is clear of other words, and says when there is none", () => {
    const box = [300, 180, 250, 60]; expect(clearOf([40, 100, 300, 24], [box], 8, 300)).toBe(100); expect(clearOf([40, 220, 300, 24], [box], 8, 300)).toBe(246); expect(clearOf([40, 190, 300, 24], [box, [0, 246, 400, 40]], 8, 300)).toBe(150); expect(clearOf([40, 190, 300, 24], [[0, 0, 400, 300]], 8, 300)).toBeNull();
  });
  it("chooses a part by a click and says what it is; it stays where it is until somebody takes it out", async () => {
    const p = made(); await open(p); await act(async () => { stage.args.onPick("a", "axis"); }); await act(async () => { stage.args.onPick("a", "axis"); }); // twice is not a yes
    const tag = screen.getByRole("group", { name: "Slide" }); expect(tag).toHaveTextContent("Moves something light"); expect(p.onPick).toHaveBeenLastCalledWith("a:axis"); expect(stage.api.take).not.toHaveBeenCalled(); expect(p.onTake).not.toHaveBeenCalled(); expect(stage.api.paint).toHaveBeenLastCalledWith("a", { axis: 0xbcd6ff });
    fireEvent.keyDown(window, { key: "Escape" }); expect(screen.queryByRole("button", { name: "Take this out" })).toBeNull(); expect(p.onPick).toHaveBeenLastCalledWith(null);
    fireEvent.change(screen.getByRole("combobox", { name: "Choose a part" }), { target: { value: "a\u0000axis" } }); expect(stage.api.take).not.toHaveBeenCalled(); fireEvent.click(screen.getByRole("button", { name: "Take this out" })); expect(stage.api.take).toHaveBeenCalledWith("a", "axis", false); expect(p.onTake).toHaveBeenCalledTimes(1);
  });
  it("comes out too when it is taken at the side", async () => {
    const p = made(); const { rerender } = await open(p); await act(async () => { stage.args.onPick("a", "axis"); }); rerender(<GlassStage {...p} parts={parts.map((x) => (x.module === "axis" ? { ...x, fate: "used" } : x))} />);
    await waitFor(() => expect(stage.api.take).toHaveBeenCalledWith("a", "axis", false)); expect(p.onTake).not.toHaveBeenCalled(); expect(screen.queryByRole("button", { name: "Take this out" })).toBeNull();
  });
  it("shows the map's figures beside a part that was taken out", async () => {
    const p = made(); await open(p); await takeOut("a", "axis");
    expect(stage.api.take).toHaveBeenCalledWith("a", "axis", false); expect(p.onTake).toHaveBeenCalledWith(parts[0], true); expect(p.onPick).toHaveBeenCalledWith("a:axis");
    expect(screen.getByText("12 to 24 V, up to 1.1 A")).toBeInTheDocument(); expect(screen.getByRole("heading", { name: "Slide" })).toBeInTheDocument();
  });
  it("feeds nothing unasked: it says what could, draws the lead when told, with HS's doubt, and joins only when told", async () => {
    const p = made(); await open(p); await takeOut("a", "axis");
    expect(screen.getByRole("status")).toHaveTextContent("Nothing feeds it yet. The mains adapter of old router could, with 12 V."); expect(stage.api.join.mock.calls.filter(([to]) => to)).toEqual([]); await feed();
    await waitFor(() => expect(stage.api.join).toHaveBeenLastCalledWith({ key: "b", part: "brick", by: "round plug", need: "two wires", home: false, state: "not_known", piece: null }, null), { timeout: 3000 });
    expect(screen.getByRole("status")).toHaveTextContent("12 V from the mains adapter of old router. Not certain."); expect(screen.getByRole("status")).toHaveTextContent("The voltage fits; the current only at the right end."); expect(p.onJoin).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Join them" })); expect(p.onJoin).toHaveBeenCalledWith(rows[0], need.sources[0]);
  });
  it("plays HS's answer and no other: its words, its figures, what it had to assume, and the piece that is missing", async () => {
    const run = { device: "old printer", module: "axis", state: "one_way", says: "It runs one way, meets the end and stands there.", tracks: { position_mm: [[0, 0], [1, 323]], current_a: [[0, 0.1], [1, 0.5]] }, assumed: ["how fast it runs"], next: { need: "old printer/axis/0", piece: { name: "Driver board" }, says: "To turn round it needs a driver. It costs little." } };
    const p = { ...made(), onTry: vi.fn(async () => ({ runs: [{ ...run, module: "other" }, run] })), onNext: vi.fn() }; await open(p); await takeOut("a", "axis"); await feed();
    await waitFor(() => expect(stage.api.join).toHaveBeenLastCalledWith(expect.objectContaining({ piece: { there: false } }), run), { timeout: 3000 });
    expect(p.onTry).toHaveBeenCalledWith(rows[0], need.sources[0]); const says = screen.getByRole("status"); for (const t of [run.says, "To turn round it needs a driver.", "not measured; 1 assumed", "how fast it runs"]) expect(says).toHaveTextContent(t);
    await act(async () => { stage.args.tell({ over: null, held: { key: "a", part: "axis", at: [1, 1], needs: [] }, does: { current: 0.5, position: 323 }, piece: [5, 5] }); });
    expect(document.querySelector(".gs-live b")).toHaveTextContent(/^0\.50 A$/); // nobody counts it, so no place is said
    expect(screen.queryByRole("button", { name: "Add the driver board" })).toBeNull(); // first one sees what goes wrong without it
    await act(async () => { stage.args.tell({ over: null, held: { key: "a", part: "axis", at: [1, 1], needs: [] }, does: { current: 0.5, position: 323, state: "end", says: "" }, piece: [5, 5] }); }); expect(screen.getByRole("status")).toHaveTextContent("It has met the end and is stalled there.");
    fireEvent.click(screen.getByRole("button", { name: "Add the driver board" })); expect(p.onNext).toHaveBeenCalledWith(run.next, { row: rows[0], source: need.sources[0] });
  });
  it("lets one turn the volts, swap the wires and slow the clock, and says when that is no longer the adapter", async () => {
    const run = { device: "old printer", module: "axis", state: "one_way", says: "It runs one way.", figures: { v: [12, 12] }, law: { ohm: [20, 28], start_v: 0.5, most_v: 24 }, tracks: { position_mm: [[0, 0], [1, 323]] }, assumed: [], next: null };
    await open({ ...made(), onTry: async () => ({ runs: [run] }) }); await takeOut("a", "axis"); await feed(); const knob = await screen.findByRole("slider", { name: /Volts/ }, { timeout: 3000 });
    expect(stage.api.handle).toHaveBeenLastCalledWith({ volts: 12, slow: 1 }); fireEvent.change(knob, { target: { value: "5" } }); expect(stage.api.handle).toHaveBeenLastCalledWith({ volts: 5, slow: 1 }); expect(screen.getByText("The supply gives 12 V: this takes a bench supply.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Swap the motor's wires" })); expect(stage.api.handle).toHaveBeenLastCalledWith({ volts: -5, slow: 1 }); fireEvent.click(screen.getByRole("button", { name: "Ten times slower" })); expect(stage.api.handle).toHaveBeenLastCalledWith({ volts: -5, slow: 0.1 });
    await act(async () => { stage.args.tell({ over: null, held: { key: "a", part: "axis", at: [1, 1], needs: [] }, does: { current: 0, position: 0, state: "refused", says: "30 V is more than the 24 V the map allows." } }); }); expect(screen.getByRole("status")).toHaveTextContent("Refused. 30 V is more than the 24 V the map allows.");
  });
  it("lets it stand still, and says so, where HS has worked out nothing", async () => {
    await open({ ...made(), onTry: async () => ({}) }); await takeOut("a", "axis"); await feed();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("HS has not worked out what it would do, so it stands still."), { timeout: 3000 }); expect(stage.api.join.mock.lastCall[1]).toBeNull();
  });
  it("lets one see why something is refused, and never offers to join it", async () => {
    await open(made()); await takeOut("a", "axis"); fireEvent.click(await screen.findByRole("button", { name: "42 V power supply, refused" }));
    expect(stage.api.join).toHaveBeenLastCalledWith(expect.objectContaining({ part: "supply", state: "refused" }), null); expect(screen.getByRole("status")).toHaveTextContent("Refused. It is given 42 V."); expect(screen.queryByRole("button", { name: "Join them" })).toBeNull();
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
  it("puts the meter where HS knows what stands there, says who knows it, and lets no probe near the mains", async () => {
    const contacts = [{ by: "two wires", is: "takes", what: "power", mains: false, known: true, shows: ["12 to 24 V"], never_above_v: 24, says: "Start at 12 V. An Epson chops 42 V.", from: [{ who: "somebody measured it", model: "MX340", url: "https://example.org/a" }] },
      { by: "spare pin", is: "takes", what: "signal", mains: false, known: false, shows: [], never_above_v: null, says: "Not settled.", from: [] }, { by: "wall socket", is: "takes", what: "power", mains: true, known: true, shows: ["110 V"], never_above_v: null, says: "Mains.", from: [] }];
    const p = { ...made(), onMeter: vi.fn(async () => ({ contacts })) }; await open({ ...p, devices: devices.map((d) => ({ ...d, map: `map-${d.key}` })) }); await takeOut("a", "axis"); fireEvent.click(screen.getByRole("button", { name: "Meter" }));
    const meter = await screen.findByRole("group", { name: "Meter" }); await waitFor(() => expect(meter).toHaveTextContent("Takes 12 to 24 V Never above 24 V.")); expect(p.onMeter).toHaveBeenCalledWith("map-a", "axis");
    expect(stage.api.probe).toHaveBeenLastCalledWith({ key: "a", part: "axis", by: "two wires", needs: true }); expect(screen.getByRole("link", { name: "MX340" })).toHaveAttribute("href", "https://example.org/a");
    fireEvent.click(screen.getByRole("button", { name: "spare pin" })); expect(meter).toHaveTextContent("HS does not know what stands here.");
    fireEvent.click(screen.getByRole("button", { name: "wall socket" })); expect(meter).toHaveTextContent("Mains voltage. No probe goes here."); expect(meter).not.toHaveTextContent("110 V Never"); expect(stage.api.probe).toHaveBeenLastCalledWith(null);
  });
  it("pulls plugs instead of taking parts out, and says of the rest what HS says, with its own sources only", async () => {
    const said = { then: "stops", why: "already without axis: No position, no start.", parts: [{ say: "It ran on.", models: ["A1"], rests_on: "measured" }, { say: "No position, no start.", models: ["C110"], rests_on: "maker" }] };
    const p = { ...made(), onWithout: vi.fn(async () => said) }; await open({ ...p, devices: devices.map((d) => ({ ...d, map: `map-${d.key}` })) }); fireEvent.click(screen.getByRole("button", { name: "Pull a plug" })); await act(async () => { stage.args.onPick("a", "axis"); });
    expect(p.onWithout).toHaveBeenCalledWith("map-a", ["axis"]); expect(stage.api.take).not.toHaveBeenCalled(); expect(p.onTake).not.toHaveBeenCalled(); await waitFor(() => expect(stage.api.pull).toHaveBeenLastCalledWith({ key: "a", parts: ["axis"], rest: "stops" }));
    const says = screen.getByRole("status"); expect(says).toHaveTextContent("Without the slide it stops."); expect(says).toHaveTextContent("Already without the slide: No position, no start. C110."); 
    await act(async () => { stage.args.onPick("a", "axis"); }); expect(stage.api.pull).toHaveBeenLastCalledWith(null); expect(says).toHaveTextContent("Click on a part to pull its plug.");
  });
  it("keeps a joined part out while another is fetched, and stops both when HS says that the supply cannot feed them together", async () => {
    const more = { ...need, key: "k2", module: "fan", part: "Fan", by: "", figures: { v: 12 }, sources: [need.sources[0]] }; const says = "Slide and Fan together draw at least 1.7 A, and Mains adapter of old router gives 1.5 A at best.";
    const wide = devices.map((d) => (d.key === "a" ? { ...d, colour: "#3a8", modules: [...d.modules, { id: "fan", name: "Fan", function: "Blows" }] } : d)); const runs = [{ device: "old printer", module: "axis", state: "blind", says: "It runs.", tracks: { position_mm: [[0, 0], [1, 323]] }, figures: { v: [12, 12] }, assumed: [] }];
    const joinedTo = (n, state) => ({ key: `n:${n.key}`, need: n, join: { a: need.sources[0].name, state, says } }); const load = (state, least) => [{ supply: need.sources[0].name, v: 12, gives_a: [1, 1.5], loads: [{ device: "old printer", module: "axis", part: "Slide", a: [0.5, 1.1] }, { device: "old printer", module: "fan", part: "Fan", a: null }], least_a: least, most_a: 2.9, state, says }];
    const p = { ...made(), devices: wide, parts: [...parts, { key: "a:fan", device: "a", module: "fan", fate: "unsaid" }], runs, supplies: load("not certain", 0.7), rows: [joinedTo(need, "not_known"), joinedTo(more, "not_known")] };
    const { rerender } = await open(p); await takeOut("a", "axis"); await screen.findByText("takes 0.7 to 2.9 A, it gives 1 to 1.5 A", {}, { timeout: 3000 }); await takeOut("a", "fan"); expect(stage.api.take).toHaveBeenLastCalledWith("a", "fan", true);
    await waitFor(() => expect(stage.api.others).toHaveBeenLastCalledWith([{ key: "a", part: "axis", refused: false, run: runs[0] }]));
    rerender(<GlassStage {...p} runs={[]} supplies={load("too much", 1.7)} rows={[joinedTo(need, "refused"), joinedTo(more, "refused")]} />);
    await waitFor(() => expect(stage.api.others).toHaveBeenLastCalledWith([{ key: "a", part: "axis", refused: true, run: null }]), { timeout: 3000 }); await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(`Too much. ${says}`), { timeout: 3000 }); expect(stage.api.join).toHaveBeenLastCalledWith(expect.objectContaining({ state: "refused" }), null);
  });
  it("puts a whole together out of its parts, says where each comes from and what nobody has said, and lets a hand take it apart", async () => {
    const whole = { name: "A small turntable", url: "/t.glb", things: { "own-1": "a dead oven" }, cost: "With delivery about NT$1,240, over the NT$700 asked.", away: [{ name: "Charger", why: "stands in the wall socket" }], bodies: [{ label: "plate", name: "Glass plate", from: { kind: "device", key: "own-1" } }, { label: "tape", name: "Tape" }, { label: "cable", name: "Cable", from: { kind: "buy" }, ntd: 49 }] };
    const p = made(); await open({ ...p, made: whole }); fireEvent.click(screen.getByRole("button", { name: "Put it together" })); await waitFor(() => expect(stage.api.become).toHaveBeenCalledWith({ url: "/t.glb", bodies: whole.bodies }));
    expect(await screen.findAllByText("Out of a dead oven")).toHaveLength(2); expect(screen.getAllByText("No paper says where it comes from")).toHaveLength(2); const says = screen.getByRole("status"); for (const t of ["A small turntable", whole.cost, "not the order of building", "2 things are not drawn", "Charger: stands in the wall socket", "Cable: not drawn"]) expect(says).toHaveTextContent(t);
    await act(async () => { stage.args.onPick("a", "axis"); }); expect(stage.api.take).not.toHaveBeenCalled(); // the old things rest meanwhile
    fireEvent.change(screen.getByRole("slider", { name: "How far it is together" }), { target: { value: "0.4" } }); expect(stage.api.together).toHaveBeenCalledWith(0.4); expect(screen.getByText("Held by hand.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back to the parts" })); expect(stage.api.apart).toHaveBeenCalled(); expect(screen.queryByRole("status")).toBeNull();
  });
  it("offers nothing to put together where there is no whole", async () => { await open(made()); expect(screen.queryByRole("button", { name: "Put it together" })).toBeNull(); });
  it("lets the finished thing do what HS's simulation says, counts it, holds it, and shows every run", async () => {
    const run = (did, tracks) => ({ says: "x", seconds: 9, hs_did: did, tracks }); const turn = { steps: [[0, 0], [2, 1], [4, 0]], half_steps: [[0, 0], [2, 0], [4, 1000]] };
    const playback = { ran: true, boundary: "Nothing was built or run for real.", signals: { motor: { body: "acts", says: "the motor", bodies: ["plate"], half_steps_a_turn: { value: 4000, basis: "The seller's gear." } }, key: { body: "acts", says: "the camera's key", bodies: [] } },
      runs: [run([{ t: 2, what: "start pressed" }, { t: 2.3, what: "start let go" }], { motor: turn, key: { steps: [[0, 0], [5, 1], [5.1, 0], [8, 1]] } }), run([{ t: 3, what: "stop pressed" }], { motor: turn, key: { steps: [[0, 0]] } })], rules: [{ id: "r1", says: "It turns twice", result: "passed", played: [0] }, { id: "r2", says: "Stop ends it", result: "failed", why: "it went on", played: [1] }] };
    await open({ ...made(), made: { name: "A turntable", url: "/t.glb", bodies: [{ label: "plate", name: "Plate" }, { label: "tape", name: "Tape" }, { label: "c", name: "C" }], playback } }); fireEvent.click(screen.getByRole("button", { name: "Put it together" })); await waitFor(() => expect(stage.api.program).toHaveBeenCalled());
    expect(screen.queryByRole("group", { name: "What its program does" })).toBeNull(); const p = stage.api.program.mock.lastCall[0]; expect(p.seconds).toBe(9); expect(p.at(4).turns).toBeCloseTo(0.25); expect([...p.at(3).on]).toEqual(["plate"]); expect([...p.at(5).on]).toEqual([]);
    await act(async () => { stage.args.tell({ over: null, held: null, made: { k: 1, t: 5.05, places: [], going: [] } }); }); const box = screen.getByRole("group", { name: "What its program does" }); expect(box).toHaveTextContent("the camera's key 1 of 2"); expect(box).toHaveTextContent("5.0 s of 9");
    expect(screen.getByRole("status")).toHaveTextContent("1 of 2 rules kept"); expect(screen.getByRole("status")).toHaveTextContent("Stop ends it: failed, it went on"); expect(screen.getByRole("status")).toHaveTextContent("The seller's gear.");
    fireEvent.click(screen.getByRole("button", { name: "Hold" })); expect(stage.api.clock).toHaveBeenLastCalledWith({ going: false }); fireEvent.click(screen.getByRole("button", { name: "Ten times faster" })); expect(stage.api.clock).toHaveBeenLastCalledWith({ pace: 10 });
    fireEvent.click(screen.getByRole("button", { name: "stop pressed" })); await waitFor(() => expect([...stage.api.program.mock.lastCall[0].at(3).on]).toEqual(["plate"])); expect(stage.api.program).toHaveBeenCalledTimes(2);
  });
  it("says that a program was not run, and lets the thing stand", async () => {
    await open({ ...made(), made: { name: "A turntable", url: "/t.glb", bodies: [{ label: "a", name: "A" }, { label: "b", name: "B" }, { label: "c", name: "C" }], playback: { ran: false, why: "it has no rules" } } }); fireEvent.click(screen.getByRole("button", { name: "Put it together" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("HS has not run its program: it has no rules. So it stands still.")); expect(stage.api.program).not.toHaveBeenCalled();
  });
  it("tells why a part stays shut, and takes nothing out of it, plugs nothing in and offers nothing", async () => {
    const p = made(); const why = "High voltage inside. The capacitor can hold up to 5,000 V after the plug is out."; const shut = devices.map((d) => (d.key === "a" ? { ...d, modules: d.modules.map((m) => (m.id === "supply" ? { ...m, stays: why } : m)) } : d));
    await open({ ...p, devices: shut }); await act(async () => { stage.args.onPick("a", "supply"); }); expect(screen.getByRole("status")).toHaveTextContent(`Power supply: not to be taken off or apart. ${why}`); expect(stage.api.take).not.toHaveBeenCalled(); expect(p.onTake).not.toHaveBeenCalled(); expect(p.onPick).toHaveBeenCalledWith("a:supply");
    fireEvent.click(screen.getByRole("button", { name: "Understood" })); expect(screen.queryByRole("status")).toBeNull();
    expect(staysShut(devices, [{ key: "a", danger: { modules: ["supply"], says: "It can kill." } }], "a", "supply")).toBe("It can kill."); expect(staysShut(devices, [], "a", "supply")).toBe("");
  });
  it("lets one turn the volts of a part that does not move, and keeps dark what may have died until it is put back", async () => {
    const bands = [{ from_v: 0, to_v: 3.2, does: "off", says: "Below 3.2 V it switches itself off." }, { from_v: 3.2, to_v: 3.6, does: "holds", says: "It goes on, but does not start." }, { from_v: 3.6, to_v: 4.4, does: "runs", says: "It gets what it asks for." }, { from_v: 4.4, to_v: null, does: "may die", says: "Above 4.4 V it is destroyed." }];
    await open({ ...made(), rows: [], fed: [{ device: "old printer", module: "axis", part: "Slide", need: "k1", by: "two wires", bands, given: null, does: null, says: "Nothing feeds it." }] }); await takeOut("a", "axis"); const knob = await screen.findByRole("slider", { name: /Volts/ }); const says = screen.getByRole("status"); const last = () => stage.api.handle.mock.calls.filter(([h]) => "does" in h).at(-1)[0].does;
    fireEvent.change(knob, { target: { value: "3.4" } }); expect(says).toHaveTextContent("It goes on, but does not start."); expect(last()).toBe("holds"); fireEvent.change(knob, { target: { value: "4" } }); expect(says).toHaveTextContent("It gets what it asks for."); expect(last()).toBe("runs");
    fireEvent.change(knob, { target: { value: "5" } }); await waitFor(() => expect(says).toHaveTextContent("At 5.00 V: Above 4.4 V it is destroyed. On the screen it stays dark from here; a real one might not come back. Put it back to try again.")); expect(knob).toBeDisabled(); expect(last()).toBe("may die");
    fireEvent.click(screen.getByRole("button", { name: "Put it back" })); await takeOut("a", "axis"); expect(await screen.findByRole("slider", { name: /Volts/ })).toBeEnabled(); expect(last()).toBe("off");
  });
  it("lets one choose a part by its name, for what lies covered and for whoever has no mouse", async () => {
    const p = made(); await open(p); const list = screen.getByRole("combobox", { name: "Choose a part" }); expect([...list.querySelectorAll("optgroup")].map((g) => g.label)).toEqual(["old printer", "old router"]);
    await act(async () => { fireEvent.change(list, { target: { value: "a\u0000axis" } }); }); expect(p.onPick).toHaveBeenCalledWith("a:axis"); expect(stage.api.take).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Take this out" })); expect(stage.api.take).toHaveBeenCalledWith("a", "axis", false);
  });
  it("shows one round out of the maps when asked, takes nothing out, and hands over at the first touch", async () => {
    const p = made(); await open(p); fireEvent.click(screen.getByRole("button", { name: "Show me round" })); expect(await screen.findByText("Moves something light")).toBeInTheDocument(); expect(stage.api.paint).toHaveBeenLastCalledWith("a", { axis: 0xbcd6ff });
    fireEvent.pointerDown(window); await waitFor(() => expect(screen.queryByText("Moves something light")).toBeNull()); expect(stage.api.paint).toHaveBeenLastCalledWith("a", {}); expect(stage.api.take).not.toHaveBeenCalled(); expect(p.onTake).not.toHaveBeenCalled();
  });
  it("says what would happen where something is refused, by HS's bands", async () => {
    const fed = [{ device: "old printer", module: "axis", part: "Slide", need: "k1", bands: [{ from_v: 0, to_v: 24, does: "runs", says: "It runs." }, { from_v: 24, to_v: null, does: "may die", says: "Above 24 V damage is possible." }] }];
    await open({ ...made(), fed }); await takeOut("a", "axis"); fireEvent.click(await screen.findByRole("button", { name: "42 V power supply, refused" })); expect(screen.getByRole("status")).toHaveTextContent("Refused. It is given 42 V. Above 24 V damage is possible.");
  });
  it("says before the first join what to mind for real, the danger openly and the rest with its sources a press away", async () => {
    const before = [{ say: "Never open the supply.", why: "It holds its charge.", about: "old printer", from: [{ who: "the maker's own papers", model: "R220", url: "https://example.org/r" }] }, { say: "Put a fuse of about 1 A in the way.", why: "", about: "Slide", from: [] }];
    await open({ ...made(), onTry: async () => ({ runs: [], before }) }); await takeOut("a", "axis"); expect(screen.queryByText(/Before you do it for real/)).toBeNull(); await feed(); const box = (await screen.findByText("Before you do it for real:")).closest("details");
    expect(box.querySelector("summary")).toHaveTextContent("It holds its charge. Never open the supply. And 1 more."); expect(box).toHaveTextContent("Put a fuse of about 1 A in the way."); expect(box.querySelector("a")).toHaveAttribute("href", "https://example.org/r");
  });
  it("writes a name into a sentence without breaking what is written in capitals", () => { expect([small("Mains adapter"), small("USB sockets"), small("LED"), small("")]).toEqual(["mains adapter", "USB sockets", "LED", ""]); });
  it("offers what fed it at home where nothing else can, and says of a mere plate that nothing on it is electrical", async () => {
    const own = [{ ...rows[0], need: { ...need, sources: [{ ...need.sources[1], state: "not_known" }] } }]; const { unmount } = await open({ ...made(), rows: own }); await takeOut("a", "axis"); expect(screen.getByRole("status")).toHaveTextContent("Nothing feeds it yet. Its own power supply could, with 42 V."); expect(screen.getByRole("button", { name: "Feed it 42 V from its own power supply" })).toBeInTheDocument(); unmount(); stage.api = null;
    await open({ ...made(), rows: [], devices: devices.map((d) => ({ ...d, modules: d.modules.map((m) => ({ ...m, needs: [{ what: "mechanical" }] })) })) }); await takeOut("a", "axis"); expect(screen.getByRole("status")).toHaveTextContent("By its map nothing on it is electrical.");
  });
  it("glows only where something here could feed the part, and a touch there feeds it", async () => {
    const { unmount } = await open(made()); await takeOut("a", "axis"); expect(stage.api.call).toHaveBeenLastCalledWith("two wires"); await act(async () => { stage.args.onFeed(); }); expect(stage.api.join).toHaveBeenLastCalledWith(expect.objectContaining({ part: "brick" }), null); expect(stage.api.call).toHaveBeenLastCalledWith(null); unmount(); stage.api = null;
    await open({ ...made(), rows: [{ ...rows[0], need: { ...need, sources: [need.sources[1]] } }] }); await takeOut("a", "axis"); expect(stage.api.call.mock.calls.every(([by]) => by == null)).toBe(true); // all there is would harm it
  });
  it("lets one go over to the plugs while a part is out", async () => {
    await open({ ...made(), onWithout: async () => ({ then: "works", why: "", parts: [] }) }); await takeOut("a", "axis"); fireEvent.click(screen.getByRole("button", { name: "Pull a plug" })); expect(stage.api.back).toHaveBeenCalled(); expect(await screen.findByText("Click on a part to pull its plug.")).toBeInTheDocument();
  });
});
