import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Bench from "./Bench.jsx";
import { PREFLIGHT_SAMPLES, runBrowserPreflight } from "./preflightEngine.js";
import { buildJobDossierHtml } from "./dossierExport.js";
import { extractMarginPairs, parseBudgetNtd } from "./JobsView.jsx";
import { setStaticSnapshot } from "./benchApi.js";

describe("In-browser preflight engine", () => {
  it("catches missing USB-C 5.1k Rd, missing I2C pull-ups, and single-pin dangling nets on KiCad .net", () => {
    const sample = PREFLIGHT_SAMPLES.find((s) => s.id === "usbc-missing-rd");
    const res = runBrowserPreflight(sample.content, sample.filename);
    const rules = res.findings.map((f) => f.rule);
    expect(res.ok).toBe(false);
    expect(rules).toContain("usbc_missing_rd");
    expect(rules).toContain("i2c_missing_pullup");
    expect(rules).toContain("single_pin_net");
  });

  it("blocks SPICE world-model shadowing, disallowed .ic directives, ideal sources, and unknown subckts", () => {
    const sample = PREFLIGHT_SAMPLES.find((s) => s.id === "spice-sandbox-cheat");
    const res = runBrowserPreflight(sample.content, sample.filename);
    const rules = res.findings.map((f) => f.rule);
    expect(res.ok).toBe(false);
    expect(rules).toContain("spice_shadow_world_model");
    expect(rules).toContain("spice_disallowed_dot");
    expect(rules).toContain("spice_disallowed_element");
    expect(rules).toContain("spice_unknown_subckt");
  });

  it("catches design.json pour layer, edge clearance, missing footprint, and unplaced edge connector", () => {
    const sample = PREFLIGHT_SAMPLES.find((s) => s.id === "design-json-pour-bug");
    const res = runBrowserPreflight(sample.content, sample.filename);
    const rules = res.findings.map((f) => f.rule);
    expect(res.ok).toBe(false);
    expect(rules).toContain("pour_invalid_layer");
    expect(rules).toContain("pour_outside_outline");
    expect(rules).toContain("missing_footprint");
    expect(rules).toContain("edge_part_unplaced");
  });

  it("passes a clean SPICE panel netlist built from world models", () => {
    const clean = `.subckt PANEL l1 l2 out\nXCB l1 l2 a b BREAKER_2P_10A\nXPSU a b out 0 PSU_24V_5A\n.ends\n`;
    const res = runBrowserPreflight(clean, "clean.cir");
    expect(res.ok).toBe(true);
    expect(res.counts.error).toBe(0);
  });

  it("accepts TSW_NC_85C, CTR_AC_2A, and BREAKER_2P_50A from the current circuit world", () => {
    const panel = `.subckt H2_PANEL l1 l2 out temp\nXCB l1 l2 a b BREAKER_2P_50A\nXCT a b c d CTR_AC_2A\nXTSW c out temp TSW_NC_85C\n.ends\n`;
    const res = runBrowserPreflight(panel, "h2_panel.cir");
    expect(res.ok).toBe(true);
    expect(res.counts.error).toBe(0);
  });
});

describe("Dossier export and sensitivity helpers", () => {
  it("parses budget and structural margin pairs and renders a self-contained HTML dossier", () => {
    expect(parseBudgetNtd("Client budget NT$120,000-150,000.")).toBe(150000);
    const pairs = extractMarginPairs({
      mast: { stress_mpa: 22.7, allowed_mpa: 195.0 },
      carriage_arms: { stress_mpa: 56.5, allowed_mpa: 195.0, root_weld_mpa: 44.0, weld_allowed_mpa: 147.0 },
      drive: { motor: { motor_torque_nm: 3.48, rated_torque_nm: 8.18, power_needed_w: 633, power_w: 1500 } },
    });
    expect(pairs).toHaveLength(5);
    const html = buildJobDossierHtml({
      name: "electric-lift",
      title: "2-tonne electric lift",
      intro: "Budget NT$1,500,000.",
      source: "projects/make-it-work/electric-lift",
      ok: true,
      rounds: 4,
      rechecked: true,
      verdict_suite: "older",
      quote_ntd: 1180000,
      bom: [{
        part: "Ball screw",
        maker: "HIWIN",
        part_number: "R63",
        location: "skid",
        ex_marking: "Ex db IIC T4",
        model: ["TSW_NC_85C", "BREAKER_2P_50A"],
        qty: 1,
        unit_price_ntd: 50000,
        source: "TW",
      }],
      tally: { scenarios: { passed: 8, total: 8 } },
      report: { scenarios: { up: "pass" } },
      kit: [{ path: "wiring.md" }],
    }, { partsDriftPct: 20, contingencyPct: 10 });
    expect(html).toContain("2-tonne electric lift");
    expect(html).toContain("Not physically built");
    expect(html).toContain("parts +20%, contingency +10%");
    expect(html).toContain("re-checked");
    expect(html).toContain("predates the current acceptance suite");
    expect(html).toContain("skid");
    expect(html).toContain("Ex db IIC T4");
    expect(html).toContain("TSW_NC_85C, BREAKER_2P_50A");
    expect(html).not.toMatch(/build-ready|\bready\b|verified/i);
  });
});

describe("Workbench audience modes, static fallback, and preflight tab", () => {
  afterEach(() => {
    setStaticSnapshot(false);
    vi.unstubAllGlobals();
    window.localStorage.clear();
  });

  it("falls back cleanly to static snapshot when live API is unavailable and switches Learn / Build / Audit modes", async () => {
    const snapJobs = {
      jobs: [{
        name: "electric-lift", title: "2-tonne electric lift", intro: "Tasker budget NT$1,500,000.",
        rounds: 4, ok: true, failures: 0, quote_ntd: 1180000, parts_ntd: 318930, traces: false,
        verdict_suite: "current", traces_suite: null,
      }],
    };
    const snapDetail = {
      ...snapJobs.jobs[0],
      sections: [{ heading: "Client request", text: "2000 kg lift" }],
      report: {
        scenarios: { up: "pass" },
        mast: { stress_mpa: 22.7, allowed_mpa: 195.0 },
      },
      tally: { scenarios: { passed: 1, total: 1 } },
      rounds_detail: [{ round: 1, ok: true, failures: 0, grouped: [], said: "Passed" }],
      bom: [{ part: "Ball screw", maker: "HIWIN", part_number: "R63", qty: 1, unit_price_ntd: 318930, source: "TW" }],
      quote: { total_ntd: 1180000 },
      kit: [],
      source: "projects/make-it-work/electric-lift",
    };

    vi.stubGlobal("fetch", vi.fn((url) => {
      if (String(url).includes("/v1/")) return Promise.reject(new Error("connection refused"));
      if (String(url).endsWith("/snapshot/jobs.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve(snapJobs) });
      if (String(url).endsWith("/snapshot/jobs/electric-lift.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve(snapDetail) });
      if (String(url).endsWith("/snapshot/tools.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
      if (String(url).endsWith("/snapshot/external_tools.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
      if (String(url).endsWith("/snapshot/spine.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve({ gates: [], steps: [] }) });
      if (String(url).endsWith("/snapshot/measures.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
      if (String(url).endsWith("/snapshot/design_boards.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve({ boards: [] }) });
      return Promise.reject(new Error(`unexpected ${url}`));
    }));

    const user = userEvent.setup();
    render(<Bench />);
    await screen.findByTestId("job-view");
    expect(screen.getByRole("status")).toHaveTextContent("Static showcase");
    expect(screen.getByText(/not physically built/)).toBeInTheDocument();

    // Load sensitivity slider in Checks
    const loadSlider = screen.getByLabelText("Load multiplier");
    fireEvent.change(loadSlider, { target: { value: "2" } });
    expect(screen.getByText("45.4 MPa")).toBeInTheDocument();

    // Switch to Learn mode -> Explorer hides raw tool tree and shows Learn cue
    await user.click(screen.getByRole("button", { name: "Learn" }));
    expect(screen.getByText(/Learn mode keeps the full 70-tool catalogue tucked away/)).toBeInTheDocument();

    // Open in-browser Preflight tab -> runs built-in USB-C sample with zero upload
    await user.click(screen.getByRole("tab", { name: "Preflight" }));
    expect(await screen.findByTestId("preflight-view")).toBeInTheDocument();
    expect(screen.getByText(/USB-C \/USB_CC1 has no 5.1 kΩ Rd pull-down/)).toBeInTheDocument();
    expect(screen.getAllByText(/Why this fails in hardware:/).length).toBeGreaterThan(0);

    // Epistemic copy invariant must hold across all new views too
    expect(document.body).not.toHaveTextContent(/build-ready|\bready\b|verified/i);
  });
});
