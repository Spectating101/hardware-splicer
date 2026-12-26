import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { addressOf, readAddress } from "./address.js";
import { Home } from "./Home.jsx";
import { RepairPage, RepairStart } from "./Repair.jsx";

vi.mock("../stage/DeviceView.jsx", () => ({ default: ({ marks, onPick }) => <button type="button" data-testid="view" data-marks={JSON.stringify(marks)} onClick={() => onPick("paper_feed")}>view</button> }));

const LOOKERS = [{ id: "one", label: "Seer", goes_to: "Somewhere", ready: true, left: "80% left" }, { id: "two", label: "Other", goes_to: "Elsewhere", ready: false, why: "Switched off here." }];
const FAULT = { id: "f1", on: "paper_feed", between: null, by: "agent", what: "the pick-up roller is smooth", why: "It turns and slips.", points: 1, sure: true, because: [{ says: "It slides over the sheet", for: true }], mend: { skill: "anyone", minutes: 10, steps: [{ say: "Wipe the roller.", done: false }], buy: null } };
const STEP = { id: "s1", do: "volts", say: "Measure at the plug.", power: "on", opens: [], minutes: 3, needs: ["multimeter"], should: { v: [12, 12], own: false, from: [{ who: "the maker's own papers", model: "ABC-1", url: "https://a.example/x" }] }, outcomes: [] };
const REPAIR = {
  id: "r-1", let: "one", want: "repair", words: "It takes no paper.", name: "Canon iP3600", pictures: [{ n: 1, w: 800, h: 600 }], files: [], going: false, work: null, asked: true, map: "inkjet-printer", answered: [], left_out: [], never: [], cost: {},
  known: { name: "Canon iP3600", say: "an inkjet printer", map_name: "Inkjet printer", doubt: "", near: false }, inside: [{ id: "paper_feed", name: "Paper feed", function: "moves the sheet", gone: false }, { id: "main_board", name: "Main board", function: "runs it", gone: false }],
  feeds: [{ from: "main_board", to: "paper_feed", what: "power and signals" }], said: { paper_feed: { is: "dead", words: "It takes no paper", by: "words" } },
  look: { thing: { say: "An inkjet printer.", kind: "inkjet printer" }, parts: [{ id: "p1", name: "chip", does: "drives it", marking: "LM3?8", reads: "partly", read_twice: "differ", second_reading: "LM368", picture: 1, at: [0.1, 0.1, 0.2, 0.2], sure: "guess" }], closer: [{ picture: 1, at: [0.1, 0.1, 0.2, 0.2], ask: "The print on the chip, from above." }], symptom: { when: "not said" } },
  find: { end: null, says: "3 things can still be at fault.", next: STEP, left: [{ ...FAULT, points: 0, sure: false, because: [] }], out: [{ id: "part:main_board", on: "main_board", what: "the main board itself", because: [{ says: "Then the carriage could not work.", for: false }] }], fault: null },
};

let calls;
const answers = {};
beforeEach(() => {
  calls = [];
  Object.keys(answers).forEach((k) => delete answers[k]);
  answers["GET /v1/repairs"] = { repairs: [], lookers: LOOKERS };
  answers["GET /v1/repairs/r-1"] = REPAIR;
  answers["GET /v1/splice-maps/inkjet-printer"] = { id: "inkjet-printer", modules: [] };
  vi.stubGlobal("fetch", vi.fn(async (url, init = {}) => {
    const path = String(url).replace(/\?.*$/, "").replace(/^\/api/, "");
    const key = `${init.method ?? "GET"} ${path}`;
    calls.push({ key, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body });
    const body = answers[key] ?? REPAIR;
    return { ok: true, status: 200, json: async () => body };
  }));
  URL.createObjectURL = () => "blob:x";
  URL.revokeObjectURL = () => {};
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const picture = () => new File(["x"], "a.jpg", { type: "image/jpeg" });
const sent = (key) => calls.filter((c) => c.key === key);

describe("the way in", () => {
  it("stands beside the question what to build", () => {
    const onRepair = vi.fn();
    render(<Home engine="connected" maps={[]} list={{ builds: [], designers: [] }} saved={[]} repairs={[{ id: "r-1", name: "Canon iP3600", want: "repair", first: 1, changed_at: Date.now() / 1000 }]} jobs={[]} boards={[]} onRepair={onRepair} onOpenRepair={onRepair} onNew={() => {}} />);
    expect(screen.getByText("What do you want to build?")).toBeTruthy();
    fireEvent.click(screen.getByText("Add photographs from any side, and say what it does not do"));
    fireEvent.click(screen.getByText("A router that stays dark"));
    fireEvent.click(screen.getByText("Canon iP3600"));
    expect(onRepair.mock.calls[0]).toEqual([]);
    expect(onRepair.mock.calls[1][0]).toMatchObject({ want: "repair" });
    expect(onRepair.mock.calls[2]).toEqual(["r-1"]);
  });

  it("has an address that brings a person back", () => {
    for (const place of [{ at: "repair" }, { at: "repair", id: "r-1" }]) expect(readAddress(addressOf(place).slice(1))).toEqual(place);
  });
});

describe("the start", () => {
  const go = async (more) => { const onStarted = vi.fn(); answers["POST /v1/repairs"] = REPAIR; const got = render(<RepairStart onStarted={onStarted} {...more} />); return { ...got, onStarted }; };

  it("asks what it is and what it does not do, wants only one of them, and says why it cannot begin", async () => {
    const { onStarted } = await go();
    expect(screen.getByRole("button", { name: "Begin" }).disabled).toBe(true);
    expect(screen.getByText("One of these is enough to begin.")).toBeTruthy();
    expect(screen.getByText(/Do not open anything that plugs into the wall/)).toBeTruthy();
    expect(screen.queryByRole("radio")).toBeNull(); // who may see it is asked where one sees what HS knows already
    fireEvent.change(screen.getByLabelText(/What is it/), { target: { value: "Epson L3110" } });
    expect(screen.getByText("Everything stays on this computer.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Begin" }));
    await waitFor(() => expect(onStarted).toHaveBeenCalledWith("r-1", []));
    expect(sent("POST /v1/repairs")[0].body).toEqual({ want: "repair", words: "", name: "Epson L3110", kind: "" });
  });

  it("takes the photographs in and gives them to nobody", async () => {
    const { container, onStarted } = await go({ seed: { words: "It takes no paper." } });
    fireEvent.change(container.querySelector('input[type="file"]'), { target: { files: [picture(), picture()] } });
    expect(sent("POST /v1/repairs/r-1/pictures")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Begin" }));
    await waitFor(() => expect(onStarted).toHaveBeenCalledWith("r-1", []));
    expect(sent("POST /v1/repairs/r-1/pictures")).toHaveLength(2);
    expect(sent("POST /v1/repairs/r-1/look")).toHaveLength(0);
    expect("agent" in sent("POST /v1/repairs")[0].body).toBe(false); // the person was not asked, so nothing is written down as their answer
  });
});

describe("what HS was not told yet", () => {
  const NEW = { ...REPAIR, let: null, name: "", words: "", look: null, asked: false, map: null, inside: [], feeds: [], said: {}, known: { name: "", say: "", map_name: null, doubt: "", near: false }, which: [], strange: [], find: { end: "nothing", says: "", next: null, left: [], out: [], fault: null } };

  it("says whose computers the photographs go to before the one press that sends them, and that nobody else gets them", async () => {
    answers["GET /v1/repairs/r-1"] = NEW;
    render(<RepairPage id="r-1" />);
    const press = await screen.findByRole("button", { name: "Let Seer look at it" });
    expect(screen.getByText(/Your photograph goes to Seer on Somewhere's computers, and to nobody else. Place and time are taken out of the photograph first. It takes two to five minutes./)).toBeTruthy();
    expect(sent("POST /v1/repairs/r-1/look")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Somebody else" }));
    expect(screen.getByLabelText(/Other/).disabled).toBe(true); // and why stands beside it
    expect(screen.getByText("Switched off here.")).toBeTruthy();
    fireEvent.click(press);
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/look").map((c) => c.body)).toEqual([{ agent: "one", may: true }]));
  });

  it("keeps what is typed before it is sent on, and says then that the words go too", async () => {
    answers["GET /v1/repairs/r-1"] = { ...NEW, pictures: [] };
    render(<RepairPage id="r-1" />);
    const words = await screen.findByLabelText("What does it not do any more?");
    expect(screen.queryByRole("button", { name: /^Let / })).toBeNull(); // nothing is there yet that anybody could look at
    fireEvent.change(words, { target: { value: "It stays dark." } });
    expect(screen.getByText(/Your words go to Seer on Somewhere's computers/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Let Seer work it out" }));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/look")).toHaveLength(1));
    expect(calls.filter((c) => c.key.startsWith("POST")).map((c) => [c.key.split("/").at(-1), c.body])).toEqual([["words", { words: "It stays dark." }], ["look", { agent: "one", may: true }]]);
  });

  it("asks what it is only where the words leave it open, and lets one turn from understanding to mending", async () => {
    answers["GET /v1/repairs/r-1"] = { ...NEW, want: "understand", find: null, which: [{ kind: "wifi router", say: "a Wi-Fi router" }, { kind: "other power tool", say: "a power tool" }] };
    answers["POST /v1/repairs/r-1/words"] = { ...answers["GET /v1/repairs/r-1"], which: [] };
    render(<RepairPage id="r-1" />);
    fireEvent.click(within(await screen.findByRole("group", { name: "What is it?" })).getByRole("button", { name: "a Wi-Fi router" }));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/words").map((c) => c.body)).toEqual([{ kind: "wifi router" }]));
    await waitFor(() => expect(screen.getByRole("button", { name: "It does not work" }).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "It does not work" }));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/words").at(-1).body).toEqual({ want: "repair" }));
  });
});

describe("a repair", () => {
  it("shows the next step, never another model's figure as the person's own, and sends what was read", async () => {
    render(<RepairPage id="r-1" />);
    const step = await screen.findByTestId("next-step");
    expect(within(step).getByText("On other models it shows 12 V.")).toBeTruthy();
    expect(within(step).getByText(/Nobody published the figure for yours/)).toBeTruthy();
    fireEvent.change(within(step).getByLabelText("What the meter shows"), { target: { value: "11,9" } });
    fireEvent.click(within(step).getByText("Enter"));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/answer")[0].body).toEqual({ step: "s1", value: 11.9 }));
  });

  it("marks what is in doubt and what is cleared on the device", async () => {
    render(<RepairPage id="r-1" />);
    const view = await screen.findByTestId("view");
    expect(JSON.parse(view.dataset.marks)).toEqual({ main_board: "cleared", paper_feed: "suspect" });
    fireEvent.click(view);
    expect(await screen.findByText("Show everything again")).toBeTruthy();
  });

  it("stops at a swollen battery and shows no step beside it", async () => {
    answers["GET /v1/repairs/r-1"] = { ...REPAIR, find: { end: "stop", says: "The battery is swollen. Do not charge it.", stop: { danger: "swollen battery", say: "The back bulges.", picture: 1, sure: "guess" }, next: null, left: [], out: [], fault: null } };
    render(<RepairPage id="r-1" />);
    const stop = await screen.findByTestId("danger");
    expect(stop.textContent).toMatch(/Do not charge it/);
    expect(screen.queryByTestId("next-step")).toBeNull();
    expect(screen.queryByText("What can still be at fault")).toBeNull();
  });

  it("says how it is mended, what it costs, and takes the answer whether it helped", async () => {
    const found = { ...REPAIR, find: { ...REPAIR.find, end: "found", says: "It is the pick-up roller is smooth.", next: null, left: [FAULT], fault: FAULT } };
    answers["GET /v1/repairs/r-1"] = found;
    answers["POST /v1/repairs/r-1/cost"] = { ...found, cost: { f1: { worth: "no", says: "It is not worth it.", part: [{ name: "Roller", ntd: [300, 300], url: "https://x/1" }], whole: [], seen_on: "2026-12-26", note: "Look at each page." } } };
    render(<RepairPage id="r-1" />);
    expect(await screen.findByText("Wipe the roller.")).toBeTruthy();
    fireEvent.click(screen.getByText("What does it cost, and is it worth it?"));
    expect(await screen.findByText("It is not worth it.")).toBeTruthy();
    fireEvent.click(screen.getByText("That did not help"));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/answer")[0].body).toEqual({ fault: "f1", helped: false }));
  });

  it("leads on to something built out of it, with fields only", async () => {
    const onBuild = vi.fn();
    answers["GET /v1/repairs/r-1"] = { ...REPAIR, onward: { name: "Canon iP3600", kind: "inkjet printer", condition: "Without its paper feed, which is at fault.", mending: { worth: "yes", says: "Mending it costs about NT$242; a used one that works sells for about NT$1,500, so mending it is worth it." }, out: ["paper_feed"] }, find: { ...REPAIR.find, end: "found", says: "At fault: the roller.", next: null, left: [FAULT], fault: FAULT } };
    render(<RepairPage id="r-1" onBuild={onBuild} />);
    fireEvent.click(await screen.findByRole("button", { name: "Build something out of it" }));
    expect(onBuild).toHaveBeenCalledWith({ goal: "", have: [{ name: "Canon iP3600", kind: "inkjet printer", condition: "Without its paper feed, which is at fault.", mending: { worth: "yes", says: expect.stringContaining("NT$242") } }] });
    expect(screen.getByText(/so mending it is worth it/)).toBeTruthy();
    expect(JSON.stringify(onBuild.mock.calls)).not.toMatch(/It takes no paper/);
  });

  it("gives no steps where HS leads nobody", async () => {
    const shut = { ...FAULT, shut: "It is fed from the wall.", mend: { ...FAULT.mend, skill: "workshop", steps: [] } };
    answers["GET /v1/repairs/r-1"] = { ...REPAIR, find: { ...REPAIR.find, end: "found", says: "It is the supply.", next: null, left: [shut], fault: shut } };
    render(<RepairPage id="r-1" />);
    expect(await screen.findByText("HS does not lead you there yourself.")).toBeTruthy();
    expect(screen.getByText("It is fed from the wall.")).toBeTruthy();
    expect(screen.queryByText("Wipe the roller.")).toBeNull();
  });

  it("says that two readings of a print differ and asks for a closer photograph", async () => {
    render(<RepairPage id="r-1" />);
    expect(await screen.findByText(/two readings differ/)).toBeTruthy();
    expect(screen.getByText("One place a closer photograph would settle")).toBeTruthy();
  });

  const PLACES = { ...REPAIR, let: "", look: null, asked: false, find: { ...REPAIR.find, end: "one of", says: "HS cannot tell these 8 apart from here.", next: null, left: [FAULT, { ...FAULT, id: "f2", what: "the clear disc itself" }], out: [] } };

  it("never gives a bare list of places as the answer: what to do first stands there, large", async () => {
    answers["GET /v1/repairs/r-1"] = PLACES;
    render(<RepairPage id="r-1" />);
    const first = await screen.findByTestId("work-it-out");
    expect(within(first).getByText("Work out what to do first").dataset.big).toBeTruthy();
    expect(within(first).getByText("The clear disc itself").closest("details").open).toBe(false);
    expect(screen.queryByText(/cannot tell these 8 apart/)).toBeNull();
    expect(screen.queryByText("Mended?")).toBeNull();
  });

  it("asks whoever chose nobody before anything goes to an agent", async () => {
    answers["GET /v1/repairs/r-1"] = PLACES;
    render(<RepairPage id="r-1" />);
    fireEvent.click(await screen.findByText("Work out what to do first"));
    expect(sent("POST /v1/repairs/r-1/look")).toHaveLength(0);
    expect(screen.getByText(/go to Seer on Somewhere's computers, and to nobody else/)).toBeTruthy();
    fireEvent.click(screen.getByText("No, leave it"));
    expect(sent("POST /v1/repairs/r-1/look")).toHaveLength(0);
    fireEvent.click(screen.getByText("Work out what to do first"));
    fireEvent.click(screen.getByText("Yes, Seer may see it"));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/look").map((c) => c.body)).toEqual([{ agent: "one", may: true }]));
  });

  it("goes on by one press where the person let that agent see it before", async () => {
    answers["GET /v1/repairs/r-1"] = { ...PLACES, let: "one", look: REPAIR.look };
    render(<RepairPage id="r-1" />);
    fireEvent.click(await screen.findByText("Work out what to do first"));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/look").map((c) => c.body)).toEqual([{ agent: "one", again: true }]));
  });

  it("marks what stands out alone once it does, and calls nothing cleared that is only not ruled out", async () => {
    const weak = { ...FAULT, id: "weak", on: "main_board", what: "the main board" };
    answers["GET /v1/repairs/r-1"] = { ...REPAIR, find: { ...REPAIR.find, end: "found", says: "Most likely: the roller.", next: null, fault: FAULT, left: [FAULT, weak], out: [{ ...weak, id: "board" }] } };
    render(<RepairPage id="r-1" />);
    const view = await screen.findByTestId("view");
    expect(JSON.parse(view.dataset.marks)).toEqual({ [FAULT.on]: "fault" });
  });

  it("shows nothing to press while it is worked out for the first time", async () => {
    answers["GET /v1/repairs/r-1"] = { ...PLACES, let: "one", going: true, work: { since: 1, does: "reads what you wrote", failed: null } };
    render(<RepairPage id="r-1" />);
    expect(await screen.findByText(/reads what you wrote/)).toBeTruthy();
    expect(screen.queryByTestId("work-it-out")).toBeNull();
    expect(screen.queryByRole("group", { name: "Paper feed" })).toBeNull();
  });

  it("marks a part only by one of two clear answers, and takes it back by the same", async () => {
    render(<RepairPage id="r-1" />);
    const feed = await screen.findByRole("group", { name: "Paper feed" });
    fireEvent.click(within(feed).getByText("Paper feed"));
    expect(sent("POST /v1/repairs/r-1/said")).toHaveLength(0); // a press on the name says nothing
    expect(within(feed).getByText("Does not work").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(within(feed).getByText("Works"));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/said")[0].body).toEqual({ module: "paper_feed", is: "works" }));
    await waitFor(() => expect(within(feed).getByText("Does not work").disabled).toBe(false));
    fireEvent.click(within(feed).getByText("Does not work"));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/said")[1].body).toEqual({ module: "paper_feed", is: "" }));
  });

  it("says while it asks the shops, and does not tell again what was done", async () => {
    const mend = { ...FAULT.mend, steps: [{ say: "Wipe the roller.", done: true }, { say: "Fit a new one.", done: false }] };
    answers["GET /v1/repairs/r-1"] = { ...REPAIR, find: { ...REPAIR.find, end: "found", says: "At fault: the roller.", next: null, left: [FAULT], fault: { ...FAULT, mend } } };
    render(<RepairPage id="r-1" />);
    expect(await screen.findByText("You did this already while looking: wipe the roller.")).toBeTruthy();
    expect(screen.getByText("Fit a new one.").closest("ol").children).toHaveLength(1);
    let answer;
    const before = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn((url, init) => (String(url).endsWith("/cost") ? new Promise((done) => { answer = () => done({ ok: true, status: 200, json: async () => REPAIR }); }) : before(url, init))));
    fireEvent.click(screen.getByText("What does it cost, and is it worth it?"));
    expect(await screen.findByText(/HS asks a shop what the part costs/)).toBeTruthy();
    answer();
    await waitFor(() => expect(screen.queryByText(/HS asks a shop what the part costs/)).toBeNull());
  });

  it("lets a person say what it does that it should not", async () => {
    answers["GET /v1/repairs/r-1"] = { ...REPAIR, strange: [{ what: "noise", say: "makes a noise", on: false, words: null }] };
    render(<RepairPage id="r-1" />);
    fireEvent.click(await screen.findByText("makes a noise"));
    await waitFor(() => expect(sent("POST /v1/repairs/r-1/said")[0].body).toEqual({ strange: "noise", on: true }));
  });

  it("deletes it with its photographs only when asked twice", async () => {
    const onGone = vi.fn();
    answers["DELETE /v1/repairs/r-1"] = { gone: "r-1" };
    render(<RepairPage id="r-1" onGone={onGone} />);
    fireEvent.click(await screen.findByText("Delete this and its photographs"));
    expect(sent("DELETE /v1/repairs/r-1")).toHaveLength(0);
    fireEvent.click(screen.getByText("Delete it"));
    await waitFor(() => expect(onGone).toHaveBeenCalled());
  });

  it("shows what a thing is from the inside, without a search, to somebody who wants to understand it", async () => {
    answers["GET /v1/repairs/r-1"] = { ...REPAIR, want: "understand", find: null, look: { ...REPAIR.look, answer: [{ says: "The cell feeds the board.", rests_on: "picture", picture: 1 }, { says: "The board charges the cell.", rests_on: "usual" }] } };
    render(<RepairPage id="r-1" />);
    expect(await screen.findByText("From the inside")).toBeTruthy();
    expect(screen.queryByText("What works, what does not")).toBeNull();
    expect(screen.getByText("What feeds what, by the map")).toBeTruthy();
    expect(screen.getByText("The cell feeds the board.")).toBeTruthy();
    expect(screen.getByText("Seen in photograph 1")).toBeTruthy();
    expect(screen.getByText("How such things are mostly built. Nobody saw it in yours")).toBeTruthy();
  });
});
