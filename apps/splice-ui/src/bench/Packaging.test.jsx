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

  it("catches volatile Delta setpoint registers, blocking loops, and missing fault guards on PLC .st", () => {
    const sample = PREFLIGHT_SAMPLES.find((s) => s.id === "delta-plc-latch-bug");
    const res = runBrowserPreflight(sample.content, sample.filename);
    const rules = res.findings.map((f) => f.rule);
    expect(res.ok).toBe(false);
    expect(res.artifact?.kind).toBe("plc");
    expect(rules).toContain("plc_volatile_setpoint_register");
    expect(rules).toContain("plc_unbounded_loop");
    expect(rules).toContain("plc_missing_analog_fault_guard");
    expect(rules).toContain("plc_missing_safety_interlock");
  });

  it("passes clean Delta PLC Structured Text using latched D408 and fault interlocks", () => {
    const cleanSt = `PROGRAM main
  VAR
    di_safety_ok AT %IX0.0 : BOOL;
    pressure_raw AT %IW0   : INT;
    pump_1_out   AT %QX0.0 : BOOL;
    hmi_cmd      AT %MW0   : INT; (* D0: command word cleared each scan *)
    hmi_set_p    AT %MW408 : INT; (* D408: latched pressure setpoint *)
  END_VAR
  VAR
    wire_fault : BOOL;
  END_VAR
  wire_fault := INT_TO_REAL(pressure_raw) < 180.0;
  pump_1_out := di_safety_ok AND (NOT wire_fault) AND (hmi_cmd = 1) AND (hmi_set_p > 0);
END_PROGRAM`;
    const res = runBrowserPreflight(cleanSt, "clean_panel.st");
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
    }, {
      partsDriftPct: 20,
      contingencyPct: 10,
      pricing: {
        as_of: "2026-12-15",
        summary: { matched_lines: 1, total_lines: 1, adjusted_parts_ntd: 55000 },
        lifecycle_warnings: [],
        price_drifts: [],
        cross_job_spreads: [],
        lines: [{ matched_part: "R63", lifecycle: "active", price_status: "within_band", observed_price_native: "NT$50,000" }],
        claim_boundary: "Spot-checked designer estimate.",
      },
    });
    expect(html).toContain("2-tonne electric lift");
    expect(html).toContain("Not physically built");
    expect(html).toContain("parts +20%, contingency +10%");
    expect(html).toContain("re-checked");
    expect(html).toContain("predates the current acceptance suite");
    expect(html).toContain("skid");
    expect(html).toContain("Ex db IIC T4");
    expect(html).toContain("TSW_NC_85C, BREAKER_2P_50A");
    expect(html).toContain("Distributor spot-checks");
    expect(html).not.toMatch(/build-ready|\bready\b|verified/i);
  });
});

describe("A recorded copy, where hs-serve is not running", () => {
  afterEach(() => {
    setStaticSnapshot(false);
    vi.unstubAllGlobals();
    window.localStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("shows the examples and the checks that run in the browser, and offers nothing it cannot do", async () => {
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

    const snapBoards = {
      boards: [{
        name: "catsink-usbc-pd",
        title: "Cat-Sink USB-C PD 3.0 Sink",
        parts_count: 40,
        nets_count: 28,
        size_mm: [42, 28],
        has_preview: false,
        has_result: false,
        has_brief: false,
        source: "projects/design-loop/catsink-usbc-pd",
      }],
    };
    const snapBoardDesign = JSON.stringify({
      title: "Cat-Sink USB-C PD 3.0 Sink",
      board: { outline_mm: [0, 0, 42, 28] },
      parts: [{ ref: "U1", value: "CYPD3177", footprint: "QFN24" }],
      nets: { VBUS: [["U1", "1"]] },
      pours: [],
    });

    const snapMeasures = {
      checkers_dec: {
        question: "Real schematic bugs caught on unseen GitHub boards",
        cases: 61,
        repositories: 58,
        captured: "2026-12-06",
        rows: [
          { name: "HS model read (AI netlist review + refutation)", caught: 29 },
          { name: "KiCad ERC", caught: 13 },
        ],
        unique_model_catches: 16,
        shipped_boards: { total: 33, clean: 26, upheld: 8 },
        record: "examples/schematic_bug_benchmark/heldout3_benchmark_20261206.json",
      },
    };
    const snapAiStatus = {
      mode: "static",
      provider_mode: "static_browser",
      configured: false,
      cost_model: "zero-backend browser scoper + copyable AI agent handoff",
      claim_boundary: "Static showcase mode: local deterministic brief scoping and prompt handoff only.",
    };

    vi.stubGlobal("fetch", vi.fn((url) => {
      if (String(url).includes("/v1/")) return Promise.reject(new Error("connection refused"));
      if (String(url).endsWith("/snapshot/jobs.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve(snapJobs) });
      if (String(url).endsWith("/snapshot/jobs/electric-lift.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve(snapDetail) });
      if (String(url).endsWith("/snapshot/jobs/electric-lift/pricing.json")) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            as_of: "2026-12-15",
            summary: {
              matched_lines: 1, total_lines: 1, priced_lines: 1, lifecycle_alerts: 1,
              price_drift_count: 1, cross_job_spread_count: 0,
              designer_parts_ntd: 318930, adjusted_parts_ntd: 325000, priced_value_share_pct: 50,
            },
            lifecycle_warnings: [{ part_number: "DVP06XA-E2", lifecycle: "mixed_distributor_status", note: "EOL at DigiKey" }],
            price_drifts: [{ part_number: "DVP06XA-E2", designer_unit_ntd: 6200, observed_unit_ntd: 9050, delta_pct: 46, observed_price_native: "CNY 2057" }],
            cross_job_spreads: [],
            lines: [{ matched_part: "DVP06XA-E2", lifecycle: "mixed_distributor_status", price_status: "price_drift", delta_pct: 46, observed_price_native: "CNY 2057" }],
            claim_boundary: "Spot-checked against sourced distributor listings.",
          }),
        });
      }
      if (String(url).endsWith("/snapshot/tools.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
      if (String(url).endsWith("/snapshot/external_tools.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
      if (String(url).endsWith("/snapshot/spine.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve({ gates: [], steps: [] }) });
      if (String(url).endsWith("/snapshot/measures.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve(snapMeasures) });
      if (String(url).endsWith("/snapshot/ai_status.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve(snapAiStatus) });
      if (String(url).endsWith("/snapshot/design_boards.json")) return Promise.resolve({ ok: true, json: () => Promise.resolve(snapBoards) });
      if (String(url).endsWith("/snapshot/design_boards/catsink-usbc-pd/design.json")) {
        return Promise.resolve({ ok: true, text: () => Promise.resolve(snapBoardDesign) });
      }
      if (String(url).endsWith("/snapshot/design_boards/catsink-usbc-pd/pricing.json")) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            status: "ok",
            prices_as_of: "2026-12-14T09:27:37+00:00",
            summary: { total_groups: 1, total_parts: 1, matched_groups: 1, unmatched_groups: 0, out_of_stock_groups: 0, matched_parts_usd: 1.25, per_board_usd: 1.25 },
            lines: [{ refs: ["U1"], mpn: "CYPD3177-24LQXQ", lcsc: "C123456", stock: 500, qty: 1, unit_usd: 1.25, extended_usd: 1.25 }],
            claim_boundary: "JLCPCB/LCSC unit prices cover matched electronic parts only.",
          }),
        });
      }
      return Promise.reject(new Error(`unexpected ${url}`));
    }));

    const user = userEvent.setup();
    render(<Bench />);
    expect(await screen.findByText("Recorded copy: examples only")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Say what it should do/ })).toBeDisabled();
    expect(screen.queryByRole("heading", { name: "My projects" })).toBeNull();

    // An example's record: distributor prices beside the parts, and the load it stands
    await user.click(await screen.findByRole("button", { name: /2-tonne electric lift/ }));
    await user.click(await screen.findByRole("button", { name: "Expert tools" }));
    await user.click(screen.getByRole("button", { name: /The full record/ }));
    await screen.findByTestId("job-view");
    expect(screen.getByText(/not physically built/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Kit/i }));
    expect(await screen.findByTestId("job-pricing-audit")).toBeInTheDocument();
    expect(screen.getByText(/EOL at DigiKey/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Checks/i }));
    fireEvent.change(screen.getByLabelText("Load multiplier"), { target: { value: "2" } });
    expect(screen.getByText("45.4 MPa")).toBeInTheDocument();

    // What the checks missed is one expert tool away
    await user.click(screen.getByRole("button", { name: "Expert tools" }));
    await user.click(screen.getByRole("button", { name: /How good HS's checks are/ }));
    expect((await screen.findAllByText("29 / 61")).length).toBeGreaterThan(0);

    // A board example: its prices, and the circuit check opened on its own design
    await user.click(screen.getByRole("button", { name: "Examples" }));
    await user.click(await screen.findByRole("button", { name: /Cat-Sink USB-C PD 3\.0 Sink/ }));
    await user.click(await screen.findByRole("tab", { name: "Parts and cost" }));
    expect(await screen.findByTestId("board-pricing-audit")).toHaveTextContent(/US\$1\.25 \/ board/);
    await user.click(screen.getByRole("button", { name: "Expert tools" }));
    await user.click(screen.getByRole("button", { name: /Check a circuit/ }));
    expect(await screen.findByRole("heading", { name: "Cat-Sink USB-C PD 3.0 Sink" })).toBeInTheDocument();
    expect(screen.getByTestId("preflight-diagram")).toBeInTheDocument();

    // Built-in mistakes run in the browser and point at the circuit
    await user.click(screen.getByText("See it catch mistakes"));
    await user.click(screen.getByRole("button", { name: /program of a pump controller/i }));
    expect(screen.getByText(/PLC scan & I\/O block/i)).toBeInTheDocument();
    expect(screen.getByText(/volatile register D10/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /sensor board with a USB-C socket/i }));
    expect(screen.getByText(/USB-C \/USB_CC1 has no 5.1 kΩ Rd pull-down/)).toBeInTheDocument();
    expect(screen.getAllByText(/Why this fails in hardware:/).length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: /usbc_missing_rd.*\/USB_CC1/i }));

    // Epistemic copy invariant must hold across all new views too
    expect(document.body).not.toHaveTextContent(/build-ready|\bready\b|verified/i);
  }, 20000); // one long walk through the recorded copy
});
