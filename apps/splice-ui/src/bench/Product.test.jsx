import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Bench from "./Bench.jsx";
import { didWhat, meaning, outcome, whatIsWrong } from "./buildWords.js";

const DONE = { id: "aaaaaaaaaaaa", title: "Frame dryer", state: "done", stage: "finished", started_at: 1, finished_at: 2, turns: [],
  request: { goal: "Dry my frames at 40 C", have: [{ name: "broken printer", condition: "" }], budget_ntd: null },
  tests: { class: "heated_mass", not_checked: [{ quote: "every night", why: "not simulated" }], cannot: [] }, result: { ok: true } };
const MADE = { files: [{ path: "design/box.step", bytes: 2048, kind: "model", shows: true, edits: true }, { path: "design/fw/a.ino", bytes: 90, kind: "firmware" }],
  parts: { rows: [{ name: "Frame", qty: 1, unit_ntd: 0, reused: true, donor: "printer-3d-broken", donor_name: "Broken 3D printer", yours: true },
    { name: "Float switch", qty: 1, unit_ntd: 0, reused: true, donor: "dehumidifier-used", donor_name: "Household dehumidifier", yours: false },
    { name: "Relay", qty: 2, unit_ntd: null, reused: false, maker: "Songle", part_number: "SLA-05", link: "https://shop.example/relay" }], total_ntd: 0, unpriced: 1, reused: 2, to_find: 1 },
  assembly: "# Steps\n\n1. Fit the frame", test_first: "Check the supply", decisions: null, tested: [{ name: "cold start", runs: 3, passed: 3 }],
  failures: [], not_tested: DONE.tests.not_checked, gate_problems: [], claim_boundary: "Nothing here was built." };

let answers;
let sent;
beforeEach(() => {
  sent = [];
  answers = { "GET /v1/builds": { designers: [{ id: "x:skip", label: "Helium" }], builds: [{ ...DONE, ok: true, tested: true, untested: 1 }] },
    "GET /v1/bench/jobs": { jobs: [], heldout_jobs: [] }, "GET /v1/bench/design-boards": { boards: [] },
    "POST /v1/builds/salvage": { items: [{ name: "microwave", match: { name: "Microwave oven", gives: {}, first_tests: [], hazards: ["its capacitor can kill"] } }] },
    [`GET /v1/builds/${DONE.id}`]: DONE, [`GET /v1/builds/${DONE.id}/made`]: MADE };
  vi.stubGlobal("fetch", vi.fn(async (url, init = {}) => {
    const key = `${init.method || "GET"} ${String(url).replace(/^\/api/, "").split("?")[0]}`;
    if (init.body) sent.push([key, JSON.parse(init.body)]);
    const body = answers[key];
    return { ok: Boolean(body) && !body.fail, status: body?.fail || (body ? 200 : 404), json: async () => body ?? { detail: "No build with that id." } };
  }));
  window.localStorage.clear();
  window.history.replaceState({}, "", "/");
});
const toStep = async (user, name) => user.click(await screen.findByRole("button", { name: new RegExp(`^\\d ${name}`) }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Start page and project page", () => {
  it("sends what a person has and wants, then follows that build", async () => {
    const user = userEvent.setup();
    answers["POST /v1/builds"] = DONE;
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    const go = await screen.findByRole("button", { name: "Design it" });
    await screen.findByText(/It can take from half an hour to more than two hours/);
    expect(go).toBeDisabled();
    await user.type(screen.getByLabelText("What it should do"), "Dry my frames at 40 C");
    await user.type(screen.getByLabelText("Thing 1"), "broken printer");
    await user.type(screen.getByLabelText("Budget, NT$ (optional)"), "6,000");
    await user.click(go);
    expect(sent.find(([k]) => k === "POST /v1/builds")[1]).toEqual({ goal: "Dry my frames at 40 C", have: [{ name: "broken printer", condition: "" }], budget_ntd: 6000 });
    expect(await screen.findByRole("heading", { name: "Frame dryer" })).toBeInTheDocument();
    expect(window.location.search).toContain(`build=${DONE.id}`);
  });

  it("asks what a thing is where its name does not say, and sends what the person picked", async () => {
    const user = userEvent.setup();
    const kinds = [{ kind: "phone", say: "a phone" }, { kind: "wifi router", say: "a Wi-Fi router" }];
    answers["POST /v1/builds"] = DONE;
    answers["POST /v1/builds/salvage"] = { kinds, items: [{ name: "Xiaomi 4C", is: { kind: null, sure: false, choices: ["phone", "wifi router"], why: "" }, match: null }] };
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    await screen.findByText(/half an hour to more than two hours/);
    await user.type(screen.getByLabelText("What it should do"), "Watch my door");
    await user.type(screen.getByLabelText("Thing 1"), "Xiaomi 4C");
    const ask = await screen.findByRole("group", { name: "What is it?" }, { timeout: 3000 });
    expect(screen.queryByText(/Usually gives/)).not.toBeInTheDocument();
    answers["POST /v1/builds/salvage"] = { kinds, items: [{ name: "Xiaomi 4C", is: { kind: "wifi router", say: "a Wi-Fi router", sure: true, choices: [] }, match: null }] };
    await user.click(within(ask).getByRole("button", { name: "A Wi-Fi router" }));
    expect(await screen.findByText(/You said this is a Wi-Fi router/, {}, { timeout: 3000 })).toBeInTheDocument();
    expect(sent.filter(([k]) => k.endsWith("salvage")).at(-1)[1]).toEqual({ names: [{ name: "Xiaomi 4C", kind: "wifi router" }] });
    await user.click(screen.getByRole("button", { name: "Design it" }));
    expect(sent.find(([k]) => k === "POST /v1/builds")[1].have).toEqual([{ name: "Xiaomi 4C", condition: "", kind: "wifi router" }]);
  });

  it("says what it takes a thing for, and lets the person correct it", async () => {
    const user = userEvent.setup();
    answers["POST /v1/builds/salvage"] = { kinds: [{ kind: "phone", say: "a phone" }, { kind: "robot vacuum", say: "a robot vacuum" }], items: [{ name: "Mi 11", is: { kind: "phone", say: "a phone", sure: true, choices: [] }, match: null }] };
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    await screen.findByText(/half an hour to more than two hours/);
    await user.type(screen.getByLabelText("Thing 1"), "Mi 11");
    expect(await screen.findByText(/HS takes this for a phone/, {}, { timeout: 3000 })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "It is something else" }));
    await user.selectOptions(screen.getByLabelText("What it is"), "robot vacuum");
    await waitFor(() => expect(sent.filter(([k]) => k.endsWith("salvage")).at(-1)[1]).toEqual({ names: [{ name: "Mi 11", kind: "robot vacuum" }] }), { timeout: 3000 });
  });

  it("warns plainly before anyone opens something that can kill them", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    await screen.findByText(/It can take from half an hour to more than two hours/);
    await user.type(screen.getByLabelText("Thing 1"), "microwave");
    expect(await screen.findByText("Do not take this apart.", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByText(/Its capacitor can kill\./)).toBeInTheDocument();
  });

  it("keeps what was typed when a build cannot start, and says why", async () => {
    const user = userEvent.setup();
    answers["POST /v1/builds"] = { fail: 422, detail: "The budget must be an amount in NT$." };
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    await screen.findByText(/It can take from half an hour to more than two hours/);
    await user.type(screen.getByLabelText("What it should do"), "Dry my frames at 40 C");
    await user.click(screen.getByRole("button", { name: "Design it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The budget must be an amount");
    expect(screen.getByLabelText("What it should do")).toHaveValue("Dry my frames at 40 C");
  });

  it("shows a finished build's parts, steps, tests and files", async () => {
    const user = userEvent.setup();
    render(<Bench />);
    await user.click(await screen.findByRole("button", { name: /Frame dryer/ }));
    expect(await screen.findByText("Worked in simulation")).toHaveClass("is-partly"); // something was left out, so it is not green
    expect(screen.getByText(", 1 not tested")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/passed/i);
    expect(screen.getByText(/1 thing you asked for was not tested/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Parts and cost NT\$0 to buy, 1 from your things/ }));
    expect(screen.getByRole("tab", { name: "Parts and cost" })).toHaveAttribute("aria-selected", "true");
    expect(window.location.search).toContain("panel=parts");
    const group = (name) => within(screen.getByRole("tabpanel")).getByRole("heading", { name }).parentElement;
    expect(within(group(/From your own things 1/)).getByRole("row", { name: /Frame Broken 3D printer 1 yours, test it first/ })).toBeInTheDocument();
    expect(within(group(/To find second-hand 1/)).getByRole("row", { name: /Float switch Household dehumidifier 1 find one, test it first/ })).toBeInTheDocument();
    expect(within(group(/To buy 1/)).getByRole("row", { name: /Relay Songle SLA-05 Shop page 2 unknown no price/ })).toBeInTheDocument();
    expect(screen.getByText(/not counting 1 part without a price/)).toBeInTheDocument();
    expect(screen.getByText(/None of these prices was checked at a shop/)).toBeInTheDocument();
    await toStep(user, "Build and change");
    expect(screen.getByText("Fit the frame")).toBeInTheDocument();
    await toStep(user, "Checks");
    await user.click(screen.getByRole("tab", { name: "Tests" }));
    const panel = within(screen.getByRole("tabpanel"));
    expect(panel.getAllByRole("definition").map((d) => `${d.textContent} ${d.previousElementSibling.textContent}`)).toEqual(["1 ran and worked", "1 not tested", "0 figures assumed"]);
    expect(panel.getByText("every night")).toBeInTheDocument();
    expect(panel.getByRole("heading", { name: "Check with your own hands before you power it" }).nextElementSibling).toHaveTextContent("Check the supply");
    expect(panel.getByText(/Nobody has read this design a second time/)).toBeInTheDocument();
    expect(panel.getByText("Everything that ran, one by one").closest("details")).not.toHaveAttribute("open");
    expect(panel.getByText("3 of 3")).toBeInTheDocument();
    await toStep(user, "Build and change");
    await user.click(screen.getByRole("tab", { name: "Files" }));
    expect(screen.getByRole("link", { name: "Download box.step" })).toHaveAttribute("href", expect.stringContaining("path=design%2Fbox.step"));
    expect(screen.getByText("Nothing here was built.")).toBeInTheDocument();
  });

  it("takes a person's measurements and offers a redesign when one does not fit", async () => {
    const user = userEvent.setup();
    const row = { owned: "own-1", thing: "broken printer", part: "M", what: "motor shaft diameter", unit: "mm", assumed: 2.3, works_from: 2, works_to: 5, how: "calipers across the shaft" };
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, measure_first: [row] };
    answers[`POST /v1/builds/${DONE.id}/measured`] = { measure_first: [] };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByText(/It relies on 1 figure only you can measure/)).toBeInTheDocument();
    await toStep(user, "Build and change");
    await user.type(screen.getByLabelText(/Motor shaft diameter/), "6");
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, measure_first: [{ ...row, measured: 6, fits: false }] };
    await user.click(screen.getByRole("button", { name: "Check my measurements" }));
    expect(await screen.findByText("You measured 6. The design cannot use that.")).toBeInTheDocument();
    expect(sent.find(([k]) => k.endsWith("/measured"))[1]).toEqual({ values: [{ owned: "own-1", what: "motor shaft diameter", value: 6 }] });
    await user.click(screen.getByRole("button", { name: "Redesign with my measurements" }));
    expect(await screen.findByText(/You measured: motor shaft diameter \(mm\) 6/)).toBeInTheDocument();
  });

  it("asks the question instead of showing a design when the request cannot be met", async () => {
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, stage: "question", result: null, tests: { cannot: ["A heater cannot hold 25 C in a 30 C room."] } };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByText("A heater cannot hold 25 C in a 30 C room.")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Change it and try again" }));
    await waitFor(() => expect(screen.getByLabelText("What it should do")).toHaveValue("Dry my frames at 40 C"));
  });

  it("fills the form from an example, and gives back what was written before it", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    await user.type(screen.getByLabelText("What it should do"), "Dry my frames at 40 C");
    await user.click(screen.getByRole("button", { name: "My projects" }));
    await user.click(await screen.findByRole("button", { name: /Two cracked phones/ }));
    expect(screen.getByLabelText("What it should do").value).toContain("fold-up handheld");
    expect(screen.getByLabelText("Thing 2")).toHaveValue("Android phone");
    await user.click(screen.getByRole("button", { name: "Put back what I wrote" }));
    expect(screen.getByLabelText("What it should do")).toHaveValue("Dry my frames at 40 C");
    expect(screen.queryByLabelText("Thing 2")).toBeNull();
    expect(screen.queryByText(/HS filled this in/)).toBeNull();
  });

  it("shows what worked as pictures, drafts as a list under them, and old drafts folded", async () => {
    answers["GET /v1/builds"].builds = [{ ...DONE, ok: true, tested: true, untested: 1, picture: "design/box_open.step", have: ["phone", "phone"] },
      { ...DONE, id: "b", title: "Curtain", result: { ok: false }, picture: null, pins: [{ pin: "5", what: "motor", way: "out" }], have: [] },
      { ...DONE, id: "c", title: "Lamp", stage: "stopped", have: [] }, { ...DONE, id: "d", title: "Old one", result: { ok: false }, have: [], fold: true }];
    const { container } = render(<Bench />);
    expect(await screen.findByRole("button", { name: /Frame dryer From 2 × phone Worked in simulation ?, 1 not tested/ })).toBeInTheDocument();
    expect(container.querySelector("#my-projects .bd-cards img").src).toContain("small=true");
    const drafts = screen.getByRole("heading", { name: "Drafts that are not finished" }).nextElementSibling;
    expect(within(drafts).getByRole("button", { name: /Curtain.*drawn, does not work yet/ })).toBeInTheDocument();
    expect(within(drafts).getByRole("button", { name: /Lamp.*stopped early/ })).toBeInTheDocument();
    expect(container.querySelector(".bd-cards.is-mine")).not.toHaveTextContent(/Curtain|Lamp|Old one/);
    expect(screen.getByText("1 older draft").closest("details")).not.toHaveAttribute("open");
  });

  it("shows an earlier try of a request that is on its way as a draft, with its own words", async () => {
    const says = (kind, text) => ({ kind, says: text, next: null, do: [] });
    answers["GET /v1/builds"].builds = [{ ...DONE, id: "n", title: "Cat bowl", state: "waiting", stage: "own_agent", asks: "cat", started_at: 9, status: says("waiting", "Handed to your own agent.") },
      { ...DONE, id: "o", title: "Cat fountain", stage: "stopped", result: null, asks: "cat", started_at: 5, status: says("stopped", "You stopped this. What was designed so far is kept.") }];
    render(<Bench />);
    const drafts = (await screen.findByRole("heading", { name: "Drafts that are not finished" })).nextElementSibling;
    expect(within(drafts).getAllByRole("button").map((b) => b.textContent)).toEqual([expect.stringMatching(/^Cat fountainYou stopped this\. What was designed so far is kept\./)]);
    expect(within(screen.getByRole("list", { name: "Going on now" })).getByText("Handed to your own agent.")).toBeInTheDocument();
  });

  it("says at the top what is being designed and what waits for an answer", async () => {
    answers["GET /v1/builds"].builds = [{ ...DONE, id: "r", title: "Lamp", state: "running", stage: "designing" }, { ...DONE, id: "q", title: "Kettle", stage: "question", ok: null }];
    render(<Bench />);
    const now = within(await screen.findByRole("list", { name: "Going on now" }));
    expect(now.getByRole("button", { name: /Lamp ?It is being designed now/ })).toBeInTheDocument();
    expect(now.getByRole("button", { name: /Kettle ?It is waiting for you/ })).toBeInTheDocument();
  });

  it("shows the picture once it has come, and the model where there can be none", async () => {
    const shots = [];
    vi.stubGlobal("Image", class { constructor() { shots.push(this); } });
    const open = { path: "design/case_open.step", bytes: 9, kind: "model", shows: true, edits: true };
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, files: [open] };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    await screen.findByRole("button", { name: "3D" });
    expect(screen.queryByRole("button", { name: "Pictures" })).toBeNull(); // not offered before it is there
    act(() => shots[0].onload());
    await userEvent.setup().click(screen.getByRole("button", { name: "Pictures" }));
    expect(screen.getByAltText(/Frame dryer, drawn from/)).toBeInTheDocument();
    expect(screen.getByText("Computer picture. Nothing has been built.")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "3D" }));
    expect(screen.queryByAltText(/Frame dryer, drawn from/)).toBeNull();
    act(() => shots[0].onerror());
    expect(screen.queryByRole("button", { name: "Pictures" })).toBeNull();
  });

  it("draws the wiring from the design's pins, with the part and wire colour where the design names them", async () => {
    const user = userEvent.setup();
    const open3d = { path: "design/box.stl", bytes: 9, kind: "model", shows: true };
    const pin = (p) => ({ also: null, signal: p.what, to: null, way: "in", on: "low", ...p });
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, files: [open3d], wiring: { controllers: [
      { name: "top", board: "Arduino Leonardo", tells: ["gamepad A"], pins: [pin({ pin: "14", also: "MISO", what: "R button pressed" }), pin({ pin: "2", what: "lid is closed" })] },
      { name: "bottom", board: "Arduino Uno", tells: [], pins: [pin({ pin: "5", what: "motor", way: "out", on: "high", to: { part: "motor driver", terminal: "IN1", colour: "green" } }), pin({ pin: "13", what: "status LED", way: null, on: null })] }],
      wires: [{ from: { id: "a", part: "Uno", terminal: "D5" }, to: { id: "b", part: "motor driver", terminal: "IN1" }, colour: "green" }] } };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    await toStep(user, "Build and change");
    const top = screen.getByRole("table", { name: "Top: Arduino Leonardo" });
    expect(within(top).getAllByRole("rowheader").map((c) => c.textContent).filter((c) => c.length < 8)).toEqual(["2", "14MISO", "USB"]);
    const bottom = screen.getByRole("table", { name: "Bottom: Arduino Uno" });
    expect(within(bottom).getByText("motor driver, terminal IN1, green wire")).toBeInTheDocument();
    expect(within(bottom).getByText("Also connected.")).toBeInTheDocument();
    expect(screen.getByText("Every wire, one by one (1)")).toBeInTheDocument();
  });

  it("shows no wiring for a build that declares none", async () => {
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    await toStep(userEvent.setup(), "Build and change");
    expect(screen.queryByRole("heading", { name: "Wiring" })).toBeNull();
  });

  it("asks for the measurements of two things of the same name apart", async () => {
    const row = { thing: "Android phone", part: "P", what: "body thickness", unit: "mm", assumed: 8, works_from: 6, works_to: 10, how: "calipers" };
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, request: { ...DONE.request, have: [{ name: "Android phone", condition: "cracked back" }, { name: "Android phone", condition: "dead port" }] } };
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, measure_first: [{ ...row, owned: "own-1" }, { ...row, owned: "own-2" }] };
    window.history.replaceState({}, "", `/?build=${DONE.id}&panel=steps`);
    render(<Bench />);
    expect(await screen.findByText("Android phone, cracked back: 1 to measure")).toBeInTheDocument();
    expect(screen.getByText("Android phone, dead port: 1 to measure")).toBeInTheDocument();
  });

  it("shows an unfinished design's draft and what is wrong with it, and never as a pass", async () => {
    const user = userEvent.setup();
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, result: { ok: false, submissions: 2, turns: 9 } };
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, failures: ["The pump runs dry"], tested: [{ name: "cold start", runs: 3, passed: 1 }] };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByText("Not finished")).toHaveClass("is-problems");
    expect(screen.getByText("This is a draft. It does not work in HS's tests yet.")).toBeInTheDocument();
    await user.click(screen.getByText("Other checks"));
    expect(screen.getByText("The pump runs dry.")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/passed|worked in simulation/i);
    await toStep(user, "Build and change");
    await user.click(screen.getByRole("tab", { name: "Files" }));
    expect(screen.getByRole("link", { name: "Download box.step" })).toBeInTheDocument();
    await toStep(user, "Design");
    await user.click(screen.getByRole("button", { name: "Change it and try again" }));
    expect(screen.getByLabelText("What it should do")).toHaveValue("Dry my frames at 40 C");
  });

  it("says how far a design got when it ended before anything was drawn", async () => {
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, stage: "stopped", result: null, error: "You stopped this build.", turns: [{ kind: "tools", tools: ["simulate"] }] };
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, files: [], wiring: null, tested: [], assembly: null };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByText("It ended before anything was drawn")).toBeInTheDocument();
    expect(screen.getByText("Simulated the machine.")).toBeInTheDocument();
    expect(screen.getByText("You stopped this build.")).toBeInTheDocument();
  });

  it("opens the expert tools on the project's own files, and comes back to it", async () => {
    const user = userEvent.setup();
    answers["GET /v1/toolbelt/tools"] = [{ name: "hs_step_fit", description: "Checks that parts fit.", input_schema: { type: "object", required: ["step"], properties: { project_id: { type: "string" }, step: { type: "string" } } } }];
    answers["POST /v1/toolbelt/jobs/hs_step_fit"] = { id: "j", state: "done", events: [], envelope: { ok: true, summary: "2 parts, 0 overlaps", problems: [], result: {} } };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    await user.click(await screen.findByRole("button", { name: "Expert tools" }));
    expect(screen.getByRole("button", { name: /Edit the shape/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Lift the board/ })).toBeNull(); // this design has no board
    await user.click(screen.getByRole("button", { name: /Run one tool yourself/ }));
    await user.type(await screen.findByLabelText("Find a tool"), "fit{Enter}");
    expect(await screen.findByRole("combobox", { name: /^3D model file/ })).toHaveValue("design/box.step");
    expect(screen.queryByLabelText(/project_id/)).toBeNull();
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(await screen.findByRole("heading", { name: "2 parts, 0 overlaps" })).toBeInTheDocument();
    expect(fetch.mock.calls.some(([u]) => String(u).endsWith(`/v1/toolbelt/jobs/hs_step_fit?build=${DONE.id}`))).toBe(true);
    await user.click(screen.getByRole("button", { name: "Frame dryer" }));
    expect(await screen.findByRole("tab", { name: "Overview" })).toBeInTheDocument();
  });

  it("lists projects of the older workspace beside the new ones", async () => {
    answers["GET /v1/projects"] = { projects: [{ project_id: "plotter", name: "pen_plotter", saved_at: "2026-11-20" }] };
    const opened = vi.fn();
    render(<Bench onOpenSaved={opened} />);
    await userEvent.setup().click(await screen.findByRole("button", { name: /Pen plotter/ }));
    expect(opened).toHaveBeenCalledWith("plotter");
  });

  const FAULT = { says: "The lid sensor is wired to the wrong pin.", more: "machine.json:40 says D4." };
  const READING = { readings: 2, tried: false, of_this: true, changed_since: false, by: "Gemini Neon", known: 1, open: [FAULT], earlier: [{ says: "The lead is too short.", is: "mended" }, { says: "The box is too small.", is: "not named again" }],
    says: "A second reader has read this design twice. In this version 1 serious fault is known.", line: "1 serious fault known" };
  const POINTS = [{ kind: "fault", blocks: true, says: "1 serious fault is known", next: "Let a designer mend it." }, { kind: "part", blocks: true, part: "Battery plug", says: "no product is found for the part \"Battery plug\"", next: "Find this part for sale first." }];

  it("shows what a second reader found, and does not dress it as a success", async () => {
    const user = userEvent.setup();
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, reading: READING, open_points: POINTS };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    await screen.findByText(FAULT.says);
    expect(screen.getByText(", 1 serious fault known")).toBeInTheDocument();
    expect(screen.getByText("Not finished")).toHaveClass("is-problems");
    expect(screen.queryByText(/Worked in simulation/)).toBeNull();
    expect(screen.getByRole("heading", { name: "What is missing" }).parentElement).toHaveTextContent(/No product is found for the part "Battery plug".*Find this part for sale first/);
    expect(screen.getByText(FAULT.says)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Read what it found" }));
    const tests = within(screen.getByRole("tabpanel"));
    expect(tests.getByRole("heading", { name: "Known in this version: 1 serious fault" })).toBeInTheDocument();
    expect(tests.getAllByRole("definition")[0].previousElementSibling).toHaveTextContent("serious fault known");
    expect(tests.getByText("The lead is too short.")).toHaveTextContent("Mended, says a later reader");
    expect(tests.getByText("The box is too small.")).toHaveTextContent("not named by the next reader");
    expect(tests.getByText(/Read by Gemini Neon, not by a person/)).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/Nobody has read/);
  });

  it.each([["being made", { state: "running", stage: "designing", result: null }, "Working on it"], ["stopped", { stage: "stopped", result: null }, "Not finished"], ["unfinished", { result: { ok: false } }, "Not finished"], ["waiting", { state: "waiting", stage: "allowance", result: null }, "Waiting"]])(
    "counts the known faults in the state line of a design that is %s", async (_, more, label) => {
      answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, ...more, reading: READING };
      window.history.replaceState({}, "", `/?build=${DONE.id}`);
      render(<Bench />);
      await screen.findAllByText(FAULT.says);
      expect(screen.getByText(", 1 serious fault known")).toBeInTheDocument();
      expect(screen.getAllByText(label)[0]).toBeInTheDocument();
      expect(document.body).not.toHaveTextContent(/Nobody has read/);
    });

  it("says what it costs with delivery, which part nobody sells, and where to look twice", async () => {
    const bill = { sellers: [{ shop: "Ruten", name: "seller 7", parts: 2, parts_ntd: 79, delivery_ntd: 65, estimated: false, at_least: false }, { shop: "PChome", name: "", parts: 1, parts_ntd: 11, delivery_ntd: 60, estimated: true, at_least: false }],
      no_shop: { parts: 1, parts_ntd: 80 }, parts_ntd: 170, delivery_ntd: 125, delivery_estimated: 1, total_ntd: 295, budget_ntd: 200, over_ntd: 95, basis: "HS reckons NT$60 for a parcel",
      elsewhere: [{ part: "Cable gland", shop: "Ruten", name: "seller 7", ntd: 15, link: "https://x.example", saves_ntd: 56 }] };
    const row = (name, more) => ({ name, qty: 1, unit_ntd: 80, reused: false, yours: false, link: null, ...more });
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, parts: { ...MADE.parts, total_ntd: 170, unpriced: 0, bill, rows: [row("Battery plug", { needed: true, price: { state: "estimate", why: "a guess" } }), row("Cable", { price: { state: "found", shop: "Ruten", look: "Look at the page before you buy: it has a plug on it." } })] } };
    window.history.replaceState({}, "", `/?build=${DONE.id}&panel=parts`);
    render(<Bench />);
    expect(await screen.findByText("About NT$295 with delivery.")).toBeInTheDocument();
    expect(screen.getByText(/about NT\$125 for delivery from 2 sellers, of which 1 is an estimate. That is NT\$95 over your NT\$200/)).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Battery plug No product found, and it does not work without this part/ })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Cable Look at the page before you buy: it has a plug on it/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "One parcel less" }).parentElement).toHaveTextContent("Cable gland: NT$15 at seller 7, saves about NT$56");
  });

  it("says the true time while it works, and who took over and why", async () => {
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, state: "running", stage: "designing", result: null, took: "2 h 1 min so far. The last 8 designs took between 14 min and 2 h 3 min.", move_says: "Gemini Neon has gone on with it in place of Claude since 22:55: its allowance is used up." };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByText(/2 h 1 min so far. The last 8 designs took between/)).toBeInTheDocument();
    expect(screen.getByText(/in place of Claude since 22:55/)).toBeInTheDocument();
  });

  it("says when the design was changed after it was read clean", async () => {
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, reading: { ...READING, of_this: false, known: 0, open: [], says: "A second reader has read this design twice, but it has changed since and nobody has read this version." } };
    window.history.replaceState({}, "", `/?build=${DONE.id}&panel=tests`);
    render(<Bench />);
    expect(await screen.findByRole("heading", { name: "Read before it was changed" })).toBeInTheDocument();
    expect(screen.queryByText(/and reviewed$/)).toBeNull();
  });

  it("says when the design is being read by a second model", async () => {
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, state: "running", stage: "reviewing", result: null, tests: { class: "behaviour", rules: [], not_checked: [] } };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByText("Having a second model read it")).toHaveAttribute("aria-current", "step");
  });

  it("never calls a design reviewed when the reader did not read it", async () => {
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, result: { ok: true, review: { blocking: null, by: "Gemini Neon", text: "Not read: too long" } }, reading: { readings: 0, tried: true, known: null, open: [], earlier: [], says: "A second reader was asked, but gave no verdict, so nobody has read this design a second time." } };
    window.history.replaceState({}, "", `/?build=${DONE.id}&panel=tests`);
    render(<Bench />);
    expect(await screen.findByText(/gave no verdict, so nobody has read this design/)).toBeInTheDocument();
    expect(screen.getByText("Worked in simulation")).toBeInTheDocument();
    expect(screen.queryByText(/and reviewed$/)).toBeNull();
  });

  it("follows a design while it is made: what must work, what works so far, its parts, and nothing it cannot know", async () => {
    const user = userEvent.setup();
    const rules = [{ says: "when dry: heater is off", quote: "stop when dry" }, { says: "too hot: heater is off", quote: "never over 60 C" }];
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, state: "running", stage: "designing", result: null, turns: [{ kind: "tools", tools: ["hs_price_parts"] }, { kind: "tools", tools: ["suite"] }],
      tests: { class: "behaviour", rules, not_checked: [{ quote: "every night", why: "not simulated" }] } };
    answers[`GET /v1/builds/${DONE.id}/progress`] = { round: 2, stopping: false, tested_in_round: 2, look: null, research: { ran: true, products: [{ name: "Peerless cabinet", why: "", seen_at: "https://x.example" }], lessons: [] },
      draft: { parts: MADE.parts, rules: [{ ...rules[0], result: "passed" }, { ...rules[1], result: "failed" }], tested: [], not_tested: [], failures: [], wiring: null, measure_first: [], files: 4 } };
    answers[`POST /v1/builds/${DONE.id}/stop`] = { ok: true };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByRole("heading", { name: "What HS understood it must do" })).toBeInTheDocument();
    expect(await screen.findByText("Round 2.")).toBeInTheDocument();
    expect(screen.getByText("1 of 2 things HS could try work, when it was last tested in round 2.")).toBeInTheDocument();
    expect(screen.getByText("When dry: heater is off.").closest("li")).toHaveTextContent("Works");
    expect(screen.getByText("Too hot: heater is off.").closest("li")).toHaveTextContent("Not yet");
    expect(screen.getByText("every night")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Peerless cabinet" })).toBeInTheDocument();
    expect(screen.getByText(/Also part prices/)).toBeInTheDocument();
    expect(screen.getByText(/3 parts, 2 reused, NT\$0 to buy/)).toBeInTheDocument();
    expect(screen.getByText(/It is safe to leave/)).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/%|minutes left|remaining/);
    await user.click(screen.getByRole("button", { name: "Stop designing" }));
    expect(sent.some(([k]) => k.endsWith("/stop"))).toBe(false); // it asks once first
    expect(screen.getByText(/It can take a few minutes to stop/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Stop it" }));
    expect(sent.some(([k]) => k.endsWith("/stop"))).toBe(true);
    expect(screen.getByText(/Stopping. This can take a few minutes/)).toBeInTheDocument();
  });

  it("keeps a design on the screen while HS tests what was kept", async () => {
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, state: "running", stage: "checking", result: null };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByText("HS is testing it")).toBeInTheDocument();
    expect(screen.queryByText("nothing yet")).toBeNull();
    expect(screen.queryByText("no steps yet")).toBeNull();
    expect(screen.getByRole("tab", { name: "Parts and cost" })).toBeInTheDocument();
  });

  it("follows a design on an engine that cannot say how far it is", async () => {
    answers[`GET /v1/builds/${DONE.id}`] = { ...DONE, state: "running", stage: "reading", result: null, turns: [], tests: null };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    expect(await screen.findByText("Dry my frames at 40 C")).toHaveClass("bd-goal");
    expect(screen.queryByText(/tests so far|Round/)).toBeNull();
  });

  it("opens the build steps on the steps, with what to measure folded above them", async () => {
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, assembly: "# Steps\n\n1. Open `own-1`", measure_first: [{ owned: "own-1", thing: "broken printer", what: "shaft", unit: "mm", assumed: 2, works_from: 1, works_to: 3, how: "calipers" }] };
    window.history.replaceState({}, "", `/?build=${DONE.id}&panel=steps`);
    render(<Bench />);
    const fold = (await screen.findByText("Measure these before you cut or buy")).closest("details");
    expect(fold).not.toHaveAttribute("open");
    expect(fold).toHaveTextContent("1 left");
    expect(fold).toBe(fold.parentElement.querySelector("details"));
    expect(screen.getByText("Open your broken printer")).toBeInTheDocument(); // not "own-1"
  });

  it("keeps the versions of one request on one card, and lets a person move between them", async () => {
    const user = userEvent.setup();
    const row = { ...DONE, result: undefined, ok: true, tested: true, untested: 0, asks: "k", have: [], started_at: 10 }; // a list row has no result
    answers["GET /v1/builds"].builds = [{ ...row, id: "bbbbbbbbbbbb", started_at: 20, ok: false, asks: "other", after: DONE.id }, row];
    answers["GET /v1/builds/bbbbbbbbbbbb"] = { ...DONE, id: "bbbbbbbbbbbb", title: "Frame dryer again", result: { ok: false } };
    answers["GET /v1/builds/bbbbbbbbbbbb/made"] = MADE;
    render(<Bench />);
    const cards = within((await screen.findByRole("heading", { name: "My projects" })).parentElement);
    await user.click(await cards.findByRole("button", { name: /Frame dryer 2 versions Worked in simulation/ })); // the one that worked, not the newest
    expect(cards.queryAllByRole("button")).toHaveLength(1);
    const pick = await screen.findByRole("combobox", { name: "Version" });
    expect(within(pick).getAllByRole("option").map((o) => o.textContent)).toEqual(["Version 1 of 2", expect.stringMatching(/^Version 2, .*: Not finished$/)]);
    await user.selectOptions(pick, "bbbbbbbbbbbb");
    expect(await screen.findByRole("heading", { name: "Frame dryer again" })).toBeInTheDocument();
  });

  it("starts a new version of the same project, and says so", async () => {
    const user = userEvent.setup();
    answers["POST /v1/builds"] = DONE;
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<Bench />);
    await user.click(await screen.findByRole("button", { name: "Start a new version from this request" }));
    expect(screen.getByText(/This becomes a new version of the same project/)).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "HS designs it alone" }));
    await user.click(screen.getByRole("button", { name: "Design it" }));
    expect(sent.find(([k]) => k === "POST /v1/builds")[1].after).toBe(DONE.id);
  });

  it("names the designer plainly, once, in the settings", async () => {
    answers["GET /v1/builds"].designers = [{ id: "h:skip", label: "Gemini Helium (skip)" }, { id: "h:b", label: "Gemini Helium (cms)" }, { id: "n:a", label: "Gemini Neon (main)" }];
    answers["POST /v1/builds"] = DONE;
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    await screen.findByText(/It can take from half an hour to more than two hours/);
    await user.click(screen.getByRole("button", { name: "Who designs it" }));
    expect(within(screen.getByRole("group", { name: "Who designs it" })).getAllByRole("radio").map((r) => r.parentElement.textContent)).toEqual([expect.stringMatching(/^HS picks/), "Gemini Helium", "Gemini Neon"]);
    expect(document.body).not.toHaveTextContent(/skip|cms/);
    await user.click(screen.getByRole("radio", { name: "Gemini Neon" }));
    await user.type(screen.getByLabelText("What it should do"), "Dry my frames at 40 C");
    await user.click(screen.getByRole("button", { name: "Design it" }));
    expect(sent.find(([k]) => k === "POST /v1/builds")[1].designer).toBe("n:a");
  });

  it("says when an address has no project", async () => {
    window.history.replaceState({}, "", "/?build=000000000000");
    render(<Bench />);
    expect(await screen.findByRole("alert")).toHaveTextContent("There is no project at this address");
  });
});

describe("what the page says", () => {
  it("gives the reason a design is not finished, and none for one that passed", () => {
    expect(whatIsWrong({ state: "done", stage: "finished", result: { ok: false, submissions: 0, turns: 11 } }, MADE)).toEqual(["The designer used all 11 turns before it had a design to hand in."]);
    expect(whatIsWrong(DONE, MADE)).toEqual([]);
  });

  it("never calls an untested machine working", () => {
    expect(meaning({ result: { ok: true }, tests: { class: null } }, MADE)).toContain("had no test for whether this machine does its job");
    for (const build of [{ state: "done", stage: "finished", result: { ok: false } }, { state: "done", stage: "stopped", result: null }, { state: "interrupted" }, { state: "error", stage: "designing" }]) {
      expect(outcome(build)).toEqual({ tone: "problems", label: "Not finished", faults: 0, draft: true });
    }
    expect(outcome({ state: "done", stage: "finished", ok: true, tested: false })).toEqual({ tone: "unknown", label: "Not tested" });
    expect(outcome({ state: "done", stage: "finished", ok: true, tested: true, untested: 2 })).toEqual({ tone: "partly", label: "Worked in simulation", open: 2 });
  });

  it("names what each turn did", () => {
    expect(didWhat({ kind: "tools", tools: ["hs_component_board", "hs_step_fit", "hs_new_thing"] })).toBe("Drew and routed a circuit board, checked that the parts fit, used new thing.");
    expect(didWhat({ kind: "submission", ok: false, failures: 1 })).toBe("Handed in the design. 1 check failed.");
  });
});
