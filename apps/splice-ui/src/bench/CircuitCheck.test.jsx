import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CircuitCheck } from "./CircuitCheck.jsx";
import { PreflightView } from "./PreflightView.jsx";

const REPORT = { claim_boundary: "Nothing is approved.", counts: { stop: 1, look: 0, note: 1 },
  lines: [{ tier: "stop", rule: "feedback_open", says: "U6 feedback pin 5 has no resistor on its net", found_by: ["HS netlist reader", "akcli"] },
    { tier: "note", rule: "x", says: "a small thing", found_by: ["HS netlist reader"] }],
  ran: [{ check: "HS netlist reader", found: 2 }, { check: "akcli", said: 10, in_the_list: 1 }], not_run: [{ check: "pcbkit", why: "pcbkit is not set up: run hs-tools install pcbkit" }] };
const answer = (body, ok = true, status = 200) => vi.stubGlobal("fetch", vi.fn(async () => ({ ok, status, statusText: "x", json: async () => body })));

afterEach(() => vi.unstubAllGlobals());

it("lists what was confirmed, who found it, and which tool did not run", async () => {
  answer(REPORT);
  render(<CircuitCheck name="hub.kicad_sch" text="(kicad_sch)" />);
  expect(await screen.findByRole("heading", { name: "1 thing to look at" })).toBeInTheDocument();
  expect(screen.getByText("Found by HS netlist reader, akcli")).toBeInTheDocument();
  expect(screen.getByText(/did not run: pcbkit is not set up/)).toBeInTheDocument();
  const [url, init] = fetch.mock.calls[0];
  expect(url).toMatch(/\/v1\/bench\/circuit-check$/);
  expect(JSON.parse(init.body)).toEqual({ name: "hub.kicad_sch", text: "(kicad_sch)" });
});

it("does not call an empty list a pass", async () => {
  answer({ ...REPORT, lines: [], counts: { stop: 0, look: 0, note: 0 } });
  render(<CircuitCheck name="hub.net" text="x" />);
  expect(await screen.findByRole("heading", { name: "Nothing found, which is not a pass" })).toBeInTheDocument();
});

it("says how many parts HS knows no voltage limit of", async () => {
  answer({ ...REPORT, lines: [], counts: { stop: 0, look: 0, note: 0 }, voltage_limits: { powered: ["U1", "U2"], unknown: ["U2"], no_voltage: [], says: "HS knows no voltage limit for 1 of 2 powered parts (U2)" } });
  render(<CircuitCheck name="hub.net" text="x" />);
  expect(await screen.findByText("HS knows no voltage limit for 1 of 2 powered parts (U2).")).toBeInTheDocument();
});

it("does not say that nothing was found where the quick check found something", async () => {
  answer({ ...REPORT, lines: [], counts: { stop: 0, look: 0, note: 0 } });
  render(<CircuitCheck name="hub.net" text="x" quick={2} />);
  expect(await screen.findByRole("heading", { name: "Nothing here, but the quick check below found 2 things" })).toBeInTheDocument();
});

it("says why it did not run", async () => {
  answer({ detail: "KiCad could not read the schematic" }, false, 422);
  render(<CircuitCheck name="hub.kicad_sch" text="x" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("The full check did not run: KiCad could not read the schematic");
});

it("runs for a KiCad file and not for a PLC program", async () => {
  answer(REPORT);
  const { unmount } = render(<PreflightView files={[{ name: "a.net", path: "a.net", read: async () => "(export (components) (nets))" }]} />);
  expect(await screen.findByLabelText("Full check")).toBeInTheDocument();
  unmount();
  render(<PreflightView files={[{ name: "p.st", path: "p.st", read: async () => "PROGRAM main END_PROGRAM" }]} />);
  await screen.findByLabelText("What it found");
  expect(screen.queryByLabelText("Full check")).toBeNull();
});

it("asks Claude only when pressed, and shows what both saw once", async () => {
  answer({ ...REPORT, can_read: true, not_run: [{ check: "Claude reading the whole circuit", why: "not asked for" }] });
  render(<CircuitCheck name="hub.net" text="x" />);
  const button = await screen.findByRole("button", { name: "Have Claude read the circuit" });
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(screen.queryByText(/did not run/)).toBeNull();
  answer({ ...REPORT, can_read: true, not_run: [], lines: [{ tier: "stop", rule: "model_read", says: "The buck has no feedback", also: ["U6 feedback pin 5 has no resistor"], why: "it sets the output", found_by: ["Claude reading the whole circuit", "HS netlist reader"] }],
    ran: [{ check: "Claude reading the whole circuit", found: 1, wrong_citations_dropped: 2 }] });
  fireEvent.click(button);
  expect(await screen.findByText("The rules say: U6 feedback pin 5 has no resistor")).toBeInTheDocument();
  expect(JSON.parse(fetch.mock.calls[0][1].body).read).toBe(true);
  expect(screen.getByText(/1 found, 2 thrown away/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Claude/ })).toBeNull();
});

it("says why Claude cannot read, and when it did not answer", async () => {
  const off = [{ check: "Claude reading the whole circuit", why: "Claude is switched off here" }];
  answer({ ...REPORT, can_read: false, not_run: off });
  const { unmount } = render(<CircuitCheck name="hub.net" text="x" />);
  expect(await screen.findByText(/did not run: Claude is switched off here/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Claude/ })).toBeNull();
  unmount();
  answer({ ...REPORT, can_read: true, not_run: [{ check: off[0].check, why: "Claude did not answer: the plan's limit is reached" }] });
  render(<CircuitCheck name="hub.net" text="x" />);
  fireEvent.click(await screen.findByRole("button", { name: "Have Claude read the circuit" }));
  expect(await screen.findByText(/the plan's limit is reached/)).toBeInTheDocument();
});

it("says that a large circuit was read in pieces, and what nobody read", async () => {
  const who = "Claude reading the whole circuit";
  answer({ ...REPORT, ran: [{ check: who, found: 0, wrong_citations_dropped: 0, pieces: 3, pieces_read: 2 }], not_run: [{ check: who, why: "1 of 3 pieces of this large circuit was not read, 40 parts (U7, U8 and more): the limit is reached" }] });
  render(<CircuitCheck name="hub.net" text="x" />);
  expect(await screen.findByText(/a large circuit, read in 3 pieces, 2 of them answered/)).toBeInTheDocument();
  expect(screen.getByText(/40 parts \(U7, U8 and more\)/)).toBeInTheDocument();
});
