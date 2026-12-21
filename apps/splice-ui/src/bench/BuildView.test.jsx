import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import BuildView from "./BuildView.jsx";
import { didWhat, meaning, outcome } from "./buildWords.js";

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
  answers = { "GET /v1/builds": { designers: [{ id: "x:skip", label: "Helium" }], builds: [{ ...DONE, ok: true }] },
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
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Build page", () => {
  it("sends what a person has and wants, then follows that build", async () => {
    const user = userEvent.setup();
    answers["POST /v1/builds"] = DONE;
    render(<BuildView engine="connected" />);
    const go = screen.getByRole("button", { name: "Design it" });
    expect(go).toBeDisabled();
    await user.type(screen.getByLabelText("What it should do"), "Dry my frames at 40 C");
    await user.type(screen.getByLabelText("Thing 1"), "broken printer");
    await user.type(screen.getByLabelText("Budget, NT$ (optional)"), "6,000");
    await user.click(go);
    expect(sent.find(([k]) => k === "POST /v1/builds")[1]).toEqual({ goal: "Dry my frames at 40 C", have: [{ name: "broken printer", condition: "" }], budget_ntd: 6000 });
    expect(await screen.findByRole("heading", { name: "Frame dryer" })).toBeInTheDocument();
    expect(window.location.search).toContain(`build=${DONE.id}`);
  });

  it("warns plainly before anyone opens something that can kill them", async () => {
    render(<BuildView engine="connected" />);
    await userEvent.setup().type(screen.getByLabelText("Thing 1"), "microwave");
    expect(await screen.findByText("Do not take this apart.", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByText(/Its capacitor can kill\./)).toBeInTheDocument();
  });

  it("keeps what was typed when a build cannot start, and says why", async () => {
    const user = userEvent.setup();
    answers["POST /v1/builds"] = { fail: 422, detail: "The budget must be an amount in NT$." };
    render(<BuildView engine="connected" />);
    await user.type(screen.getByLabelText("What it should do"), "Dry my frames at 40 C");
    await user.click(screen.getByRole("button", { name: "Design it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The budget must be an amount");
    expect(screen.getByLabelText("What it should do")).toHaveValue("Dry my frames at 40 C");
  });

  it("shows a finished build's parts, steps, tests and files", async () => {
    const user = userEvent.setup();
    render(<BuildView engine="connected" />);
    await user.click(await screen.findByRole("button", { name: /Frame dryer/ }));
    expect(await screen.findByText("Reused from yours: Broken 3D printer")).toBeInTheDocument();
    expect(screen.getByText("You would need to find one: Household dehumidifier")).toBeInTheDocument();
    expect(screen.getByText(/1 reused part comes out of things you did not say you have/)).toBeInTheDocument();
    expect(screen.getByText(/not counting 1 part without a price/)).toBeInTheDocument();
    expect(screen.getByText(/1 thing you asked for was not tested/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Put it together" }));
    expect(screen.getByText("Fit the frame")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Tests" }));
    expect(within(screen.getByRole("tabpanel")).getByText("3 of 3")).toBeInTheDocument();
    expect(screen.getByText("every night")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Files" }));
    expect(screen.getByRole("link", { name: "box.step" })).toHaveAttribute("href", expect.stringContaining("path=design%2Fbox.step"));
    expect(screen.getByRole("button", { name: "Edit in SolidCraft" })).toBeInTheDocument();
    expect(screen.getByText("Nothing here was built.")).toBeInTheDocument();
  });

  it("takes a person's measurements and offers a redesign when one does not fit", async () => {
    const user = userEvent.setup();
    const row = { owned: "own-1", thing: "broken printer", part: "M", what: "motor shaft diameter", unit: "mm", assumed: 2.3, works_from: 2, works_to: 5, how: "calipers across the shaft" };
    answers[`GET /v1/builds/${DONE.id}/made`] = { ...MADE, measure_first: [row] };
    answers[`POST /v1/builds/${DONE.id}/measured`] = { measure_first: [] };
    window.history.replaceState({}, "", `/?build=${DONE.id}`);
    render(<BuildView engine="connected" />);
    expect(await screen.findByText(/It relies on 1 figure only you can measure/)).toBeInTheDocument();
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
    render(<BuildView engine="connected" />);
    expect(await screen.findByText("A heater cannot hold 25 C in a 30 C room.")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Change it and try again" }));
    await waitFor(() => expect(screen.getByLabelText("What it should do")).toHaveValue("Dry my frames at 40 C"));
  });

  it("says when an address has no build", async () => {
    window.history.replaceState({}, "", "/?build=000000000000");
    render(<BuildView engine="connected" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("There is no build at this address");
  });
});

describe("what the page says", () => {
  it("never calls an untested machine working", () => {
    expect(meaning({ result: { ok: true }, tests: { class: null } }, MADE)).toContain("had no test for whether this machine does its job");
    expect(outcome({ state: "done", stage: "finished", result: { ok: false } }).label).toBe("Did not pass");
    expect(outcome({ state: "interrupted" }).tone).toBe("error");
  });

  it("names what each turn did", () => {
    expect(didWhat({ kind: "tools", tools: ["hs_component_board", "hs_step_fit", "hs_new_thing"] })).toBe("Drew and routed a circuit board, checked that the parts fit, used new thing.");
    expect(didWhat({ kind: "submission", ok: false, failures: 1 })).toBe("Handed in the design. 1 check failed.");
  });
});
