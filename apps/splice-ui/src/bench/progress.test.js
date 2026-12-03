import { afterEach, describe, expect, it, vi } from "vitest";
import { runToolJob } from "./benchApi.js";
import { progressLines } from "./views.jsx";

const ok = (body) => Promise.resolve({ ok: true, status: 200, statusText: "OK", json: () => Promise.resolve(body) });
const missing = () => Promise.resolve({ ok: false, status: 404, statusText: "Not Found", json: () => Promise.resolve({ detail: "Not Found" }) });

describe("long tool runs", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("polls a job, hands over each batch of events, and resolves with the envelope", async () => {
    const replies = [
      { id: "j9", state: "running", seconds: 0, events: [] },
      { id: "j9", state: "running", seconds: 1, events: [{ t: 0.2, event: "mesh_start", index: 1, of: 3, mesh_size_mm: 2.5 }] },
      { id: "j9", state: "done", seconds: 2, events: [{ t: 0.2, event: "mesh_start", index: 1, of: 3, mesh_size_mm: 2.5 }], envelope: { ok: true, summary: "done" } },
    ];
    const fetch = vi.fn(() => ok(replies.shift()));
    vi.stubGlobal("fetch", fetch);
    const seen = [];
    const env = await runToolJob("hs_fem_link_check", { step: "a.step" }, { onProgress: (ev) => seen.push(ev.length), pollMs: 1 });
    expect(env.summary).toBe("done");
    expect(seen).toEqual([0, 1, 1]);
    expect(fetch.mock.calls[0][0]).toMatch(/\/v1\/toolbelt\/jobs\/hs_fem_link_check$/);
    expect(fetch.mock.calls[1][0]).toMatch(/\/v1\/toolbelt\/jobs\/j9$/);
  });

  it("runs the plain way on an engine without job routes", async () => {
    const fetch = vi.fn((url) => (url.includes("/jobs/") ? missing() : ok({ ok: true, summary: "plain" })));
    vi.stubGlobal("fetch", fetch);
    expect((await runToolJob("hs_trace_current", {}, { pollMs: 1 })).summary).toBe("plain");
  });

  it("reports a failed job as an error", async () => {
    vi.stubGlobal("fetch", vi.fn(() => ok({ id: "j1", state: "error", error: "ValueError: bad project", events: [] })));
    await expect(runToolJob("hs_trace_current", {}, { pollMs: 1 })).rejects.toThrow("bad project");
  });

  it("turns events into one line per case and per mesh, the running one left open", () => {
    const lines = progressLines([
      { t: 0, event: "case_start", index: 1, of: 2, case: "wrist · wrist roll stall" },
      { t: 1, event: "mesh_start", index: 1, of: 2, mesh_size_mm: 2.5, case_index: 1, cases: 2 },
      { t: 21, event: "mesh_done", index: 1, of: 2, mesh_size_mm: 2.5, peak_mpa: 5.85, nodes: 60761, case_index: 1, cases: 2 },
      { t: 21, event: "mesh_start", index: 2, of: 2, mesh_size_mm: 1.8, case_index: 1, cases: 2 },
      { t: 30, event: "mesh_stopped", index: 2, of: 2, mesh_size_mm: 1.8, error: "out of memory", case_index: 1, cases: 2 },
      { t: 30, event: "case_done", index: 1, of: 2, case: "wrist · wrist roll stall", factor_of_safety: 6.15 },
      { t: 30, event: "case_start", index: 2, of: 2, case: "gripper_jaw · gripper stall" },
      { t: 31, event: "mesh_start", index: 1, of: 2, mesh_size_mm: 2.5, case_index: 2, cases: 2 },
    ]);
    expect(lines.map((l) => [l.text, l.open ? "open" : l.result])).toEqual([
      ["Case 1 of 2: wrist · wrist roll stall", "factor of safety 6.15"],
      ["2.5 mm mesh (1 of 2)", "peak 5.85 MPa · 60,761 nodes · 20 s"],
      ["1.8 mm mesh (2 of 2)", "did not run: out of memory"],
      ["Case 2 of 2: gripper_jaw · gripper stall", "open"],
      ["2.5 mm mesh (1 of 2)", "open"],
    ]);
  });

  it("shows a finished part's note when it has no factor of safety (the print check)", () => {
    const lines = progressLines([
      { t: 0, event: "case_start", index: 1, of: 1, case: "gripper_jaw" },
      { t: 8, event: "case_done", index: 1, of: 1, case: "gripper_jaw", note: "print +z up: factor of safety 2.21, 17% support" },
    ]);
    expect(lines.map((l) => l.result)).toEqual(["print +z up: factor of safety 2.21, 17% support"]);
  });
});
