import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Bench from "./Bench.jsx";

const TOOLS = [{name: "hs_what_can_i_build", description: "Explore owned modules", input_schema: {type:"object",properties:{have:{type:"array"}},required:["have"]}}, {
  name: "hs_trace_current",
  description: "Check a routed board's narrowest track per net against a current.",
  input_schema: { type: "object", properties: { pcb: { type: "string" }, net_currents_a: { type: "object" } }, required: ["pcb", "net_currents_a"] },
}];
const REGISTRY = { tool: "hs_external_tools", ok: true, result: { tools: [
  { role: "routing", name: "KiCadRoutingTools", licence: "MIT", how: "separate program", status: "integrated", measured: "3 of 3 boards connected", record: "examples/r.json", source: "https://github.com/drandyhaas/KiCadRoutingTools" },
] } };
const SPINE = {
  gates: [11],
  run: { name: "HS-BUS-A", revision: "A", kicad: "9.0.2", record: "projects/hs-bus-a/verification.json", not_checked: ["Nothing has been fabricated or powered"], renders: [], claim_boundary: "Software checks only." },
  steps: [
    { n: 8, key: "krt", title: "Route fallback", runs: ["KiCadRoutingTools"], gate: false, stops_on: null, tool: "hs_component_board", run: { line: "not run on this build", outcome: "not_run" } },
    { n: 11, key: "drc", title: "DRC + parity", runs: ["KiCad"], gate: true, stops_on: "any DRC error", tool: "hs_component_board", run: { line: "0 errors · 2 warnings", outcome: "clean" } },
  ],
};
const TOUR = {
  board: "HS-BUS-A",
  summary: "A 70 x 56 mm two-layer board that replaces the ROBOTIS U2D2.",
  stops: [{ id: "buffers", title: "Half-Duplex Bus Buffers", refs: ["U2"], nets: ["TXD"], flow: "data",
    what: "Tri-state buffers share one data wire.", why: "The FT232R only guarantees 3.2 V high.",
    checked: [{ says: "TXD margin +1.2 V", source: "verification.json:electrical.logic_levels" }] }],
  story: [],
};
const STORY = {
  schema: "hardware_splicer.machine_story.v1",
  machine: "HS-ARM-A",
  board: "HS-BUS-A",
  revisions: [
    { id: "A", servos: "3x XM430-W350-T, 3x XL430-W250-T" },
    { id: "B", servos: "6x STS3215-12V" },
  ],
  stages: [
    {
      key: "sizing",
      title: "Actuator sizing",
      shows: "static torque and stall share per joint",
      facts: [
        {
          label: "Shoulder stall share",
          a: 0.493,
          b: 0.657,
          unit: "share",
          source_a: "projects/hs-arm-a/verification.json:static_torque.shoulder.stall_share",
          source_b: "projects/hs-arm-a/rev-b/verification.json:static_torque.shoulder.stall_share",
          status_a: "checked",
          status_b: "fails",
          note: "rule: <= 0.5 max_stall_share",
        },
      ],
      iteration: {
        before: "Rev A shoulder stall share 0.493",
        after: "Rev B shoulder stall share 0.657",
        why: "STS3215-12V shoulder exceeds HS's 0.5 max_stall_share rule",
        source: "projects/hs-arm-a/rev-b/verification.json:static_torque.shoulder.stall_share",
      },
    },
    {
      key: "stress",
      title: "Link stress (FEM)",
      shows: "printed link meshes with no FEM overlay",
      facts: [
        {
          label: "Link structural FEM",
          a: null,
          b: null,
          unit: null,
          source_a: "projects/hs-arm-a/README.md:Not modelled yet (check before printing)",
          source_b: "projects/hs-arm-a/README.md:Not modelled yet (check before printing)",
          status_a: "not run",
          status_b: "not run",
          note: "no FEM on the links yet; not recorded",
        },
      ],
      iteration: null,
    },
    {
      key: "revision",
      title: "Revision A to B",
      shows: "side-by-side rev A and rev B assemblies",
      facts: [],
      iteration: null,
      stale: [
        "HS-BUS-A servo bus protocol (follows ROBOTIS DYNAMIXEL TTL; not checked with Feetech STS3215)",
      ],
    },
  ],
};
const RUN = { tool: "hs_trace_current", ok: false, summary: "4 nets checked; hottest /VIN +30 C at 7.5 A", problems: ["/VIN: 2.5 mm rises 30 C"], result: { nets: [] }, sources: [], claim_boundary: "Chart fit, not measured." };

const JOB = { id: "j1", tool: "hs_trace_current", state: "done", seconds: 2.4, envelope: RUN, events: [
  { t: 0.1, event: "mesh_start", index: 1, of: 1, mesh_size_mm: 2.5 },
  { t: 2.3, event: "mesh_done", index: 1, of: 1, mesh_size_mm: 2.5, peak_mpa: 8.2, nodes: 41000, solve_seconds: 1.9 },
] };

const JOBS = { jobs: [{ name: "pump-alternation", title: "three-pump alternating pressure control panel",
  intro: "A real request posted on Tasker, budget NT$30,000.", rounds: 2, ok: true, failures: 0, quote_ntd: 28140,
  parts_ntd: 17200, traces: true, verdict_suite: "older", traces_suite: "current" }] };
const JOB_DETAIL = { ...JOBS.jobs[0],
  sections: [{ heading: "The client's request (original)", text: "三台泵浦交替運轉" }],
  report: { program: { "a working day": "pass {'pressure_bar': [3.4, 4.75]}", "transmitter fails high": "FAIL {}" },
    drive: { screw_rpm: 120, life: { hours: 9000 } }, quote_ntd: 28140 },
  tally: { program: { passed: 1, total: 2 } },
  rounds_detail: [
    { round: 1, ok: true, failures: 0, grouped: [], said: "First pass", suite: "older" },
    { round: 2, ok: false, failures: 1, grouped: ["program, a working day: pressure low"], said: "Raised the **start** point", suite: "current" },
    { round: 3, ok: true, failures: 0, grouped: [], said: "Done", suite: "older" },
    { round: 0, recheck: true, ok: true, failures: 0, grouped: [], said: "", suite: "current" },
  ],
  controller: { part: "CONTROLLINO MINI" }, bom: [{ part: "Contactor", maker: "CHINT", part_number: "NC1", qty: 3, unit_price_ntd: 600, source: "TW" }],
  quote: { total_ntd: 28140, warranty_months: 12, assumptions: ["220 V three-phase"] },
  kit: [{ path: "wiring.md", bytes: 2048, type: "text/markdown" }], source: "projects/make-it-work/pump-alternation" };
const TRACES = { format: "hs-acceptance-trace/1", job: "pump-alternation", note: "Header pressure against its band.", suite: "abc",
  scenarios: [{ name: "a working day", ok: true, failures: [], events: [{ t: 1, label: "SET P 3.0" }], t: [0, 1, 2],
    lanes: [{ key: "pressure", label: "Header pressure", unit: "bar", kind: "analog", values: [0, 3.9, 4.1], band: [3.2, 4.8], limit: 5 },
      { key: "pump1", label: "Pump 1", unit: "", kind: "digital", values: [0, 1, 1] }] },
  { name: "transmitter fails high", ok: false, failures: ["t=205.0s: the alarm output is off"], events: [], t: [0, 1],
    lanes: [{ key: "pressure", label: "Header pressure", unit: "bar", kind: "analog", values: [4, 0] }] }] };

function respond(body) {
  return Promise.resolve({ ok: true, status: 200, statusText: "OK", json: () => Promise.resolve(body) });
}

describe("Workbench", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn((url, init) => {
      if (url.endsWith("/v1/toolbelt/tools")) return respond(TOOLS);
      if (url.endsWith("/v1/toolbelt/hs_external_tools")) return respond(REGISTRY);
      if (url.endsWith("/v1/bench/spine")) return respond(SPINE);
      if (url.endsWith("/v1/bench/measures")) return respond({});
      if (url.endsWith("/v1/bench/tour")) return respond(TOUR);
      if (url.endsWith("/v1/bench/machine")) return respond(STORY);
      if (url.endsWith("/v1/bench/jobs")) return respond(JOBS);
      if (url.endsWith("/v1/bench/jobs/pump-alternation")) return respond(JOB_DETAIL);
      if (url.endsWith("/v1/bench/jobs/pump-alternation/traces")) return respond(TRACES);
      if (url.endsWith("/v1/bench/design-boards")) return respond({ boards: [] });
      if (url.endsWith("/v1/bench/ai-status")) return respond({ mode: "live", configured: true, cost_model: "flat-rate CLI" });
      if (url.endsWith("/v1/toolbelt/jobs/hs_what_can_i_build") && init?.method === "POST") return respond({state:"done",envelope:{tool:"hs_what_can_i_build",ok:true,summary:"One candidate",result:{ready:[{controller:"a",parts:["b"],missing:[]}],one_part_away:[]},claim_boundary:"Not physically built"}});
      if (url.endsWith("/v1/toolbelt/jobs/hs_trace_current") && init?.method === "POST") return respond(JOB);
      return Promise.reject(new Error(`unexpected ${url}`));
    }));
  });
  afterEach(() => { vi.unstubAllGlobals(); window.localStorage.clear(); });

  it("keeps workspace navigation in Build mode and preserves the AI draft when switching panels", async () => {
    const nav=vi.fn(); const user=userEvent.setup();render(<Bench onNavigate={nav}/>);
    await screen.findByText(/Engine connected/, {selector:".wb-log-text"});
    await user.click(screen.getByRole("tab",{name:"Overview"}));
    await user.click(screen.getByRole("button",{name:"Build"}));
    await user.click(screen.getByRole("button",{name:"Projects"}));expect(nav).toHaveBeenCalledWith("home");
    await user.click(screen.getByRole("button",{name:"AI Co-Engineer"}));
    const input=screen.getByLabelText("Ask or paste a hardware goal");
    await user.type(input,"Keep this engineering draft");
    await user.click(screen.getByRole("button",{name:"Close AI Co-Engineer"}));
    await user.click(screen.getByRole("button",{name:"AI Co-Engineer"}));
    expect(screen.getByLabelText("Ask or paste a hardware goal")).toHaveValue("Keep this engineering draft");
    expect(screen.getByTestId("bench")).toHaveAttribute("data-pane","inspector");
  });

  it("keeps the engineer's panels away from the Build tab until they are asked for", async () => {
    const user = userEvent.setup();
    render(<Bench onNavigate={vi.fn()} />);
    const bench = screen.getByTestId("bench");
    expect(bench).toHaveAttribute("data-calm", "true");
    await user.click(screen.getByRole("button", { name: "Engineering workbench" }));
    expect(bench).not.toHaveAttribute("data-calm");
    expect(screen.queryByRole("button", { name: "Engineering workbench" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Inspector" }));
    await user.click(screen.getByRole("tab", { name: "Build" }));
    expect(bench).toHaveAttribute("data-calm", "true");
    expect(bench).toHaveAttribute("data-inspector", "closed");
  });

  it("prepares an isolated existing-job trial without launching it and recovers a server run", async () => {
    const original=fetch.getMockImplementation();
    fetch.mockImplementation((url,init)=>{
      if(url.endsWith("/v1/bench/agent/fork-job")) return respond({ok:true,job_dir:"/isolated/arm",slug:"arm",source_job:"pump-alternation",claim_boundary:"Fresh trial"});
      if(url.endsWith("/v1/bench/agent/runs")) return respond({runs:[{id:"old-run",state:"done",job_dir:"/isolated/older",model:"test"}]});
      if(url.endsWith("/v1/bench/agent/runs/old-run")) return respond({id:"old-run",state:"done",result:{ok:false,summary:"Candidate did not pass"},buildability_gate:{ok:false,problems:["missing evidence"]},turns:[]});
      return original(url,init);
    });
    const user=userEvent.setup();render(<Bench/>);
    await user.click(await screen.findByRole("tab",{name:"Jobs"}));
    await user.click(within(await screen.findByTestId("job-view")).getByRole("button",{name:"Ask AI"}));
    await user.click(await screen.findByRole("button",{name:"Prepare independent trial from brief"}));
    expect(await screen.findByText(/Independent trial · pump-alternation/)).toBeInTheDocument();
    expect(fetch.mock.calls.some(([u])=>u.endsWith("/v1/bench/agent/run"))).toBe(false);
    await user.click(screen.getByRole("button",{name:"Close AI Co-Engineer"}));
    await user.click(screen.getByRole("button",{name:"Ask AI"}));
    await user.selectOptions(await screen.findByLabelText(/Recover server run/),"old-run");
    expect(await screen.findByText("Candidate did not pass")).toBeInTheDocument();
    expect(screen.getByText("missing evidence")).toBeInTheDocument();
  });

  it("discovers held-out jobs separately and opens their read-only delivery pane", async () => {
    const original=fetch.getMockImplementation();
    fetch.mockImplementation((url,init)=>{
      if(url.endsWith("/v1/bench/jobs")) return respond({...JOBS,heldout_jobs:[{name:"new-mister",title:"New greenhouse mister"}]});
      if(url.endsWith("/v1/bench/heldout-jobs/new-mister/delivery")) return respond({name:"new-mister",title:"New greenhouse mister",brief_source:"projects/make-it-work/heldout/new-mister/brief.md",runs:[],unreadable_logs:0});
      return original(url,init);
    });
    const user=userEvent.setup(); render(<Bench/>);
    await user.click(await screen.findByText("New greenhouse mister",{selector:".wb-row-label"}));
    const view=await screen.findByTestId("heldout-delivery-view");
    expect(await within(view).findByText("No round log recorded in the available archive.")).toBeVisible();
    expect(within(view).queryByRole("button",{name:"Ask AI"})).toBeNull();
    await user.click(screen.getByTitle("Show or hide the Inspector panel"));
    const inspector=screen.getByRole("complementary",{name:"Inspector"});
    expect(screen.getByTestId("bench")).toHaveAttribute("data-inspector","open");
    expect(within(inspector).getByText("Archived delivery evidence. No live job selected.")).toBeVisible();
    await user.click(within(inspector).getByRole("button",{name:"Close inspector"}));
    expect(screen.getByTestId("bench")).toHaveAttribute("data-inspector","closed");
    expect(screen.getByTestId("bench")).toHaveAttribute("data-pane","view");
    expect(screen.getByTitle("Show or hide the Inspector panel")).toHaveAttribute("aria-pressed","false");
    expect(fetch.mock.calls.some(([url])=>url.includes("/v1/bench/jobs/new-mister") || url.includes("/v1/bench/agent/"))).toBe(false);
    await user.click(within(view).getByRole("button",{name:"Back to client jobs"}));
    expect(await screen.findByTestId("job-view")).toBeVisible();
  });

  it("shows a brief-only machine job as not run rather than zero failures", async () => {
    const original=fetch.getMockImplementation();
    const unrun={name:"unrun",title:"Unrun arm",intro:"Brief",rounds:0,ok:null,failures:null,traces:false,verdict_suite:"unrecorded"};
    fetch.mockImplementation((url,init)=>url.endsWith("/v1/bench/jobs") ? respond({jobs:[unrun]}) : url.endsWith("/v1/bench/jobs/unrun") ? respond({...unrun,source:"projects/make-it-work/unrun",sections:[],rounds_detail:[],report:{},tally:{},kit:[],bom:[]}) : original(url,init));
    const user=userEvent.setup();render(<Bench/>); await screen.findByText(/Engine connected/, {selector:".wb-log-text"});
    await user.click(screen.getByRole("tab",{name:"Jobs"})); const view=await screen.findByTestId("job-view");
    expect(within(view).getByText("Not run")).toBeInTheDocument();
    expect(within(view).queryByText("0 failures")).toBeNull();
    expect(within(view).getByRole("button",{name:"Export dossier"})).toBeDisabled();
  });

  it("opens the salvage workflow from Overview and logs its actual engine request", async () => {
    const user = userEvent.setup(); render(<Bench />);
    await screen.findByText(/Engine connected/, {selector:".wb-log-text"});
    await user.click(screen.getByRole("tab",{name:"Overview"}));
    await user.click(screen.getByRole("button",{name:"Start a salvage project"}));
    await user.type(screen.getByLabelText("Exact device-planner module IDs"),"a, b");
    await user.click(screen.getByRole("button",{name:"Find possible builds"}));
    expect(await screen.findByText("1 software candidates · 0 one part away")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining("/v1/toolbelt/jobs/hs_what_can_i_build"),expect.objectContaining({method:"POST",body:JSON.stringify({have:["a","b"]})}));
    await user.click(screen.getByRole("button",{name:"Inspect full result and evidence"}));
    expect(await screen.findByRole("heading",{name:"One candidate"})).toBeInTheDocument();
  });

  it("opens on the client jobs: the request, its verdict, and the closed-loop process the suite ran", async () => {
    const user = userEvent.setup();
    render(<Bench />);
    await user.click(await screen.findByRole("tab", { name: "Jobs" }));
    const view = await screen.findByTestId("job-view");
    expect(within(view).getByRole("heading", { name: JOBS.jobs[0].title })).toBeInTheDocument();
    expect(within(view).getByText("CONTROLLINO MINI")).toBeInTheDocument();
    expect(within(view).getByText("from an older suite")).toBeInTheDocument();
    expect(await screen.findByText("Header pressure")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Header pressure over 0 to 2 s" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /transmitter fails high/ }));
    const failure = screen.getByRole("button", { name: "t=205.0s: the alarm output is off" });
    await user.click(failure);
    expect(failure).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "Inspector" }));
    const inspector = screen.getByRole("complementary", { name: "Inspector" });
    expect(inspector).toHaveTextContent("CONTROLLINO MINI");
    expect(inspector).toHaveTextContent("1 of 2 pass");
    expect(inspector).not.toHaveTextContent("Scenarios scenarios");
    expect(document.body).not.toHaveTextContent(/build-ready|\bready\b|verified/i);
  });

  it("reads a job's checks, rounds and parts from its records", async () => {
    const user = userEvent.setup();
    render(<Bench />);
    await user.click(await screen.findByRole("tab", { name: "Jobs" }));
    await screen.findByTestId("job-view");
    await user.click(screen.getByRole("button", { name: /Checks/ }));
    expect(screen.getByText("1/2 pass")).toBeInTheDocument();
    expect(screen.getByText("hours 9000")).toBeInTheDocument();   // a measured section: values, no pass count
    await user.click(screen.getByRole("button", { name: /Design rounds/ }));
    expect(screen.getByText("1 failure")).toBeInTheDocument();
    expect(screen.getAllByText("earlier suite")).toHaveLength(2);   // rounds 1 and 3 passed a weaker suite: marked
    expect(screen.getByRole("button", { name: /Re-check/ })).toBeInTheDocument();   // not counted as a round 4
    await user.click(screen.getByRole("button", { name: /Round 2/ }));
    expect(screen.getByText("program, a working day: pressure low")).toBeInTheDocument();
    expect(screen.getByText("start", { selector: "strong" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^5\s*Kit/ }));
    expect(screen.getByText("NC1")).toBeInTheDocument();
    expect(screen.getAllByText("NT$1,800").length).toBeGreaterThan(0);
  });

  it("opens on the board itself: what it is and what each block does, with the reason", async () => {
    const user = userEvent.setup();
    render(<Bench />);
    await user.click(await screen.findByRole("tab", { name: "Board" }));
    expect(await screen.findByText(TOUR.summary)).toBeInTheDocument();
    expect(screen.getByText("Half-Duplex Bus Buffers")).toBeInTheDocument();
    expect(screen.getByText("The FT232R only guarantees 3.2 V high.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Engine connected");
  });

  it("opens an outside tool from the palette with its licence and measurement", async () => {
    const user = userEvent.setup();
    render(<Bench />);
    await screen.findByText(/Engine connected/, { selector: ".wb-log-text" });
    await user.keyboard("{Control>}k{/Control}");
    await user.keyboard("krt{Enter}");
    const inspector = screen.getByRole("complementary", { name: "Inspector" });
    expect(inspector).toHaveTextContent("KiCadRoutingTools");
    expect(inspector).toHaveTextContent("MIT");
    expect(inspector).toHaveTextContent("3 of 3 boards connected");
  });

  it("refuses to run with a required input missing, then shows the engine's problems verbatim", async () => {
    const user = userEvent.setup();
    render(<Bench />);
    await screen.findByText(/Engine connected/, { selector: ".wb-log-text" });
    await user.keyboard("{Control>}k{/Control}");
    await user.keyboard("trace");
    await user.keyboard("{Enter}");
    await user.click(screen.getByRole("button", { name: /^Run$/ }));
    expect(screen.getAllByText("Required")).toHaveLength(2);
    await user.type(screen.getByLabelText(/^pcb/), "b.kicad_pcb");
    await user.click(screen.getByLabelText(/^net_currents_a/));
    await user.paste('{"/VIN": 7.5}');
    await user.click(screen.getByRole("button", { name: /^Run$/ }));
    expect(await screen.findByText("/VIN: 2.5 mm rises 30 C")).toBeInTheDocument();
    expect(screen.getByText("problems reported", { selector: ".wb-runbar .wb-status" })).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Console" })).getByText(/hottest \/VIN/)).toBeInTheDocument();
    expect(screen.getByText("2.5 mm mesh (1 of 1)")).toBeInTheDocument();
    expect(screen.getByText("peak 8.2 MPa · 41,000 nodes · 2 s")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/build-ready|\bready\b/i);
  });

  it("renders the machine story text when clicking the Machine tab", async () => {
    const user = userEvent.setup();
    render(<Bench />);
    await screen.findByText(/Engine connected/, { selector: ".wb-log-text" });
    await user.click(screen.getByRole("tab", { name: "Machine" }));
    expect(await screen.findByText("Actuator sizing")).toBeInTheDocument();
    expect(screen.getByText("Shoulder stall share")).toBeInTheDocument();
    expect(
      screen.getByText("HS-BUS-A servo bus protocol (follows ROBOTIS DYNAMIXEL TTL; not checked with Feetech STS3215)"),
    ).toBeInTheDocument();
  });
});
