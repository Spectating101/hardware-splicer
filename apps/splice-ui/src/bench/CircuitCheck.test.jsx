import { render, screen } from "@testing-library/react";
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
