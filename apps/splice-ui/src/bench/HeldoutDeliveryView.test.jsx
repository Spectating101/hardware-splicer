import { render, screen, within, fireEvent } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HeldoutDeliveryView } from "./HeldoutDeliveryView.jsx";
import { fetchHeldoutDelivery } from "./benchApi.js";
vi.mock("./benchApi.js", async (importOriginal) => ({
  ...await importOriginal(), fetchHeldoutDelivery: vi.fn(),
}));
const jobs = [{name:"dryer",title:"Tea-drying cabinet"},{name:"sampler",title:"Water sampler"}];
const results = {
  name:"dryer", title:"Tea-drying cabinet", brief_source:"projects/make-it-work/heldout/dryer/brief.md",
  runs:[{archive:"heldout-outside-20261218", log:"loop_log.sonnet.jsonl", source:"docs/status/generated/heldout-outside-20261218/dryer/loop_log.sonnet.jsonl", malformed_lines:1,
    rounds:[
      {line:1,round:1,ok:false,failure_count:2,suite:"older",scenarios:[
        {name:"cold start",verdict:"FAIL",metrics:{air_c:[30,30.1],peak_w:46.9},recorded:"FAIL {'peak_w': 46.9}"},
        {name:"hot start",verdict:null,metrics:null,recorded:null},
        {name:"fan stalls",verdict:null,metrics:null,recorded:"program, fan stalls: did not run: simulator missing",not_run:true}],
        measurements:{},failures:[{message:"enclosure.closed_dimensions_mm: missing",named_fields:["enclosure.closed_dimensions_mm"],current_brief_fields:[]},
        {message:"enclosure: min wall 0.0 mm < 1.5 mm",named_fields:["enclosure"],current_brief_fields:["enclosure.min_wall_thickness_mm"]}],
        judge:null,designer_statement:"I believe the cabinet is fixed."},
      {line:3,round:2,ok:false,failure_count:1,suite:"older",scenarios:[
        {name:"cold start",verdict:"pass",metrics:{peak_w:999},recorded:"pass {'peak_w': 999}"},
        {name:"hot start",verdict:"pass",metrics:{heater_duty:0},recorded:"pass {'heater_duty': 0}"}],
        measurements:{physics:{warm_up_min:38.9,shelf_air_ms:[0.32,0.32]}},
        failures:[{message:"[gemini-neon] donor not justified",named_fields:[],current_brief_fields:[]}],
        judge:{items:17,objections:[{message:"[gemini-neon] donor not justified",judge:"gemini-neon"}]},designer_statement:"Changed the heater."},
      {line:4,round:3,ok:true,failure_count:0,suite:"older",scenarios:[
        {name:"cold start",verdict:"pass",metrics:{peak_w:46.9},recorded:"pass {'peak_w': 46.9}"}],
        measurements:{physics:{warm_up_min:38.9}},failures:[],judge:{items:17,objections:[]},designer_statement:"Done."}
    ]}],
  unreadable_logs:0
};
beforeEach(()=>{vi.resetAllMocks();fetchHeldoutDelivery.mockResolvedValue(results);});
describe("held-out delivery evidence",()=>{
  it("renders recorded scenario verdicts, historical failures and no inferred field values",async()=>{
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    expect(await screen.findByRole("heading",{name:"Design history"})).toBeInTheDocument();
    const history=screen.getByRole("group",{name:"Choose recorded round"});
    expect(within(history).getByRole("button",{name:/Round 3/})).toHaveAttribute("aria-pressed","true");
    expect(screen.getByText("17 items reviewed · 0 recorded objections")).toBeVisible();
    expect(screen.getByText(/Per-judge results not recorded/)).toBeVisible();
    fireEvent.click(within(history).getByRole("button",{name:/Round 1/}));
    const scenarios=screen.getByRole("list",{name:"Recorded firmware scenarios"});
    expect(within(scenarios).getByText("FAIL")).toBeVisible();
    expect(within(scenarios).getByText("Not recorded")).toBeVisible();
    expect(within(scenarios).getByText("Did not run")).toBeVisible();
    expect(within(scenarios).getByText("46.9 W")).toBeVisible();
    expect(screen.getByText("enclosure.closed_dimensions_mm: missing")).toBeVisible();
    expect(screen.getByText("enclosure.min_wall_thickness_mm")).toBeVisible();
    expect(screen.getByText(/Current brief reference \(not historical\)/)).toBeVisible();
    expect(screen.getByText("No judge result recorded in this round.")).toBeVisible();
    expect(screen.getByText(/malformed log line/)).toBeVisible();
    fireEvent.click(screen.getByText("Designer statement"));
    expect(screen.getByText("I believe the cabinet is fixed.")).toBeVisible();
    expect(screen.getByText(/designer's own statement, not a verified/)).toBeVisible();
  });
  it("labels controller-blocked scenarios as not run without a verdict",async()=>{
    const blocked={...results.runs[0].rounds[0],judge:null,scenarios:Array.from({length:7},(_,i)=>({
      name:"scenario "+i,verdict:null,metrics:null,recorded:null,not_run:true}))};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[blocked]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const scenarios=await screen.findByRole("list",{name:"Recorded firmware scenarios"});
    expect(within(scenarios).getAllByText("Not run this round")).toHaveLength(7);
    expect(scenarios.querySelector(".is-ok,.is-error")).toBeNull();
    expect(screen.getByText(/Controller validation stopped simulation/)).toBeVisible();
  });
  it.each([{scenarios:[]},{scenarios:[{name:"start",verdict:null,metrics:null,recorded:null,unreadable:true}]}])(
    "shows a malformed program report as unreadable even without scenario values (%s)",async({scenarios})=>{
      const row={...results.runs[0].rounds[0],program_unreadable:true,scenarios};
      fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
      render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
      expect(await screen.findByText("Firmware program report is unreadable.")).toBeVisible();
      if(scenarios.length) expect(screen.getByText("Unreadable",{exact:true})).toBeVisible();
      expect(screen.queryByText("Not run this round")).toBeNull();
    });
  it("shows an invalid recorded scenario as unreadable and never as a pass",async()=>{
    const bad = {...results.runs[0].rounds[2],scenarios:[
      {name:"skipped",verdict:null,recorded:"pass (skipped, no simulator)",metrics:null},
      {name:"truncated",verdict:null,recorded:"pass {'peak_w': 46",metrics:null}]};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[bad]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const scenarios=await screen.findByRole("list",{name:"Recorded firmware scenarios"});
    expect(within(scenarios).getAllByText("Unreadable")).toHaveLength(2);
    expect(within(scenarios).getByText("pass (skipped, no simulator)")).toBeVisible();
    expect(within(scenarios).getByText("pass {'peak_w': 46")).toBeVisible();
    expect(within(scenarios).queryByText("pass",{exact:true})).toBeNull();
    expect(scenarios.querySelector(".is-ok")).toBeNull();
  });
  it("does not calculate verdicts from measurements and identifies only recorded objections",async()=>{
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const history=await screen.findByRole("group",{name:"Choose recorded round"});
    fireEvent.click(within(history).getByRole("button",{name:/Round 2/}));
    const scenarios=screen.getByRole("list",{name:"Recorded firmware scenarios"});
    expect(within(scenarios).getAllByText("pass")).toHaveLength(2);
    expect(within(scenarios).getByText("999 W")).toBeVisible();
    expect(screen.getByText("Warm-up (reported only)")).toBeVisible();
    expect(screen.getByText("38.9 min")).toBeVisible();
    expect(screen.getByText("0.32, 0.32 m/s")).toBeVisible();
    expect(within(screen.getByRole("region",{name:"Independent salvage review"})).getByText("gemini-neon")).toBeVisible();
    expect(screen.queryByRole("button",{name:/approve|accept|build|run|assess|propose/i})).toBeNull();
  });
  it("shows each validated per-judge summary without replacing the merged objection list",async()=>{
    const row={...results.runs[0].rounds[1],judge:{items:5,
      objections:[{judge:"gemini-neon:b",message:"[gemini-neon:b] donor not justified"}],
      judges_unreadable:2,
      judges:[{judge:"claude-opus-5-5",items:5,objections:0,usd:0.04},
        {judge:"gemini-neon:b",items:5,objections:2,usd:0}]}};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const review=await screen.findByRole("region",{name:"Independent salvage review"});
    const list=within(review).getByRole("list",{name:"Recorded per-judge results"});
    const [claude,gemini]=within(list).getAllByRole("listitem");
    expect(claude).toHaveTextContent("claude-opus-5-5");
    expect(claude).toHaveTextContent("$0.04");
    expect(gemini).toHaveTextContent("gemini-neon:b");
    expect(gemini).toHaveTextContent("$0");
    expect(within(claude).getByText("5")).toBeVisible();
    expect(within(gemini).getByText("2")).toBeVisible();
    expect(within(review).getByText("5 items reviewed · 1 recorded objections")).toBeVisible();
    expect(within(review).getByText("[gemini-neon:b] donor not justified")).toBeVisible();
    expect(within(review).queryByText(/Per-judge results not recorded/)).toBeNull();
    expect(within(review).getByText("2 per-judge entries unreadable.")).toBeVisible();
    expect(within(review).getByText("Per-judge summary disagrees with merged objections: gemini-neon:b reports 2, merged record tags 1.")).toBeVisible();
    expect(within(review).queryByText(/claude-opus-5-5 reports/)).toBeNull();
  });
  it("flags summaries when merged objections are unrecorded and preserves the round result",async()=>{
    const row={...results.runs[0].rounds[1],judge:{items:5,objections:null,
      judges:[{judge:"claude-opus-5-5",items:5,objections:0,usd:0.04}]}};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const review=await screen.findByRole("region",{name:"Independent salvage review"});
    expect(within(review).getByText(/cannot be reconciled: merged objections are not recorded/)).toBeVisible();
    expect(within(review).getByText("5 items reviewed · Objections not recorded")).toBeVisible();
    expect(screen.getByText("Recorded overall round result").parentElement).toHaveTextContent("FAIL");
    expect(screen.queryByText(/Delivery suite passed/)).toBeNull();
  });
  it("reports dropped summaries even if there are no readable per-judge rows",async()=>{
    const row={...results.runs[0].rounds[2],judge:{items:5,objections:[],judges:[],judges_unreadable:2}};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const review=await screen.findByRole("region",{name:"Independent salvage review"});
    expect(within(review).getByText("2 per-judge entries unreadable.")).toBeVisible();
    expect(within(review).getByText(/Per-judge results not recorded/)).toBeVisible();
  });
  it("defensively filters malformed and duplicate snapshot judge entries without crashing",async()=>{
    const good={judge:"claude-opus-5-5",items:5,objections:0,usd:0.04};
    const bad=[null,[],Object.assign(new Date(),good),{...good,judge:{}},{...good,judge:" "},{...good,items:"5"},
      {...good,items:-1},{...good,objections:NaN},{...good,objections:1.5},
      {...good,usd:Infinity},{...good,usd:"0.04"},{...good,usd:-1},good];
    const row={...results.runs[0].rounds[2],judge:{items:5,objections:[],judges_unreadable:2,
      judges:[{...good,judge:"  claude-opus-5-5  "},...bad,{judge:"gemini-neon:b",items:5,objections:0,usd:0}]}};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const review=await screen.findByRole("region",{name:"Independent salvage review"});
    expect(within(within(review).getByRole("list",{name:"Recorded per-judge results"})).getAllByRole("listitem")).toHaveLength(2);
    expect(within(review).getByText("claude-opus-5-5",{exact:true})).toBeVisible();
    expect(within(review).getByText((bad.length+2)+" per-judge entries unreadable.")).toBeVisible();
    expect(within(review).getByText("5 items reviewed · 0 recorded objections")).toBeVisible();
    expect(within(review).queryByText(/disagrees with merged objections/)).toBeNull();
  });
  it.each([{objections:"bad merged list"},{objections:[null]}])("handles unreadable merged objection snapshot %s",async({objections})=>{
    const row={...results.runs[0].rounds[2],judge:{items:5,objections,
      judges:[{judge:"claude-opus-5-5",items:5,objections:0,usd:0.04}]}};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const review=await screen.findByRole("region",{name:"Independent salvage review"});
    expect(within(review).getByText("5 items reviewed · Objections not recorded")).toBeVisible();
    expect(within(review).getByText(/cannot be reconciled/)).toBeVisible();
    expect(screen.queryByText(/Delivery suite passed/)).toBeNull();
  });
  it("reports a malformed snapshot summary container instead of rendering fabricated entries",async()=>{
    const row={...results.runs[0].rounds[2],judge:{items:5,objections:[],judges:{judge:"not a list"}}};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const review=await screen.findByRole("region",{name:"Independent salvage review"});
    expect(within(review).getByText("1 per-judge entry unreadable.")).toBeVisible();
    expect(within(review).getByText(/Per-judge results not recorded/)).toBeVisible();
    expect(within(review).queryByRole("list",{name:"Recorded per-judge results"})).toBeNull();
  });
  it("separates judge-only failure from delivery suite pass, and shows merged objections clearing",async()=>{
    const objectionMessages=["[gemini-neon:b] supply donor not justified","[gemini-neon:b] fan donor not justified"];
    const blocked={...results.runs[0].rounds[1],failure_count:2,
      failures:objectionMessages.map(message=>({message:"independent salvage review: "+message,named_fields:[],current_brief_fields:[]})),
      judge:{items:5,objections:objectionMessages.map(message=>({judge:"gemini-neon:b",message}))}};
    const mixed={...blocked,line:2,round:1,failures:[...blocked.failures,{message:"enclosure: missing",named_fields:[],current_brief_fields:[]}]};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[mixed,blocked,results.runs[0].rounds[2]]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    const history=await screen.findByRole("group",{name:"Choose recorded round"});
    expect(screen.getByText("Delivery suite passed. Independent salvage review recorded no merged objections.")).toBeVisible();
    fireEvent.click(within(history).getByRole("button",{name:/Round 2/}));
    expect(screen.getByText("Delivery suite passed. Independent salvage review blocked the round with 2 merged objections.")).toBeVisible();
    const scenarios=screen.getByRole("list",{name:"Recorded firmware scenarios"});
    expect(within(scenarios).getAllByText("pass")).toHaveLength(2);
    expect(within(screen.getByRole("region",{name:"Independent salvage review"})).getAllByText("gemini-neon:b")).toHaveLength(2);
    expect(screen.getByText(/Per-judge results not recorded/)).toBeVisible();
    fireEvent.click(within(history).getByRole("button",{name:/Round 1/}));
    expect(screen.queryByText(/Delivery suite passed/)).toBeNull();
  });
  it.each([
    ["failed scenario",{scenarios:[{name:"bad",verdict:"FAIL",recorded:"FAIL"}]}],
    ["not-run scenario",{scenarios:[{name:"bad",verdict:null,not_run:true,recorded:null}]}],
    ["unreadable scenario",{scenarios:[{name:"bad",verdict:null,recorded:"pass truncated"}]}],
    ["unrecorded scenario",{scenarios:[{name:"bad",verdict:null,recorded:null}]}],
    ["unreadable program",{program_unreadable:true}],
    ["no scenarios",{scenarios:[]}], ["missing failures",{failures:null}],
    ["failure count mismatch",{failure_count:3}],
    ["merged count mismatch",{failure_count:2,failures:[
      {message:"independent salvage review: one",named_fields:[],current_brief_fields:[]},
      {message:"independent salvage review: two",named_fields:[],current_brief_fields:[]}
    ]}]
  ])("withholds suite-pass explanation for contradictory blocked round: %s",async(_,patch)=>{
    const row={...results.runs[0].rounds[1],failures:[{message:"independent salvage review: donor",named_fields:[],current_brief_fields:[]}],...patch};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    expect(await screen.findByText("Recorded overall round result")).toBeVisible();
    expect(screen.queryByText(/Delivery suite passed/)).toBeNull();
  });
  it.each([
    ["count not zero",{failure_count:1}],
    ["messages missing",{failures:null}],
    ["failed scenario",{scenarios:[{name:"bad",verdict:"FAIL",recorded:"FAIL"}]}],
    ["not run",{scenarios:[{name:"bad",verdict:null,not_run:true,recorded:null}]}],
    ["unreadable",{scenarios:[{name:"bad",verdict:null,recorded:"broken"}]}]
  ])("withholds suite-pass explanation for contradictory cleared round: %s",async(_,patch)=>{
    const row={...results.runs[0].rounds[2],...patch};
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[row]}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    expect(await screen.findByText("Recorded overall round result")).toBeVisible();
    expect(screen.queryByText(/Delivery suite passed/)).toBeNull();
  });
  it("reports a malformed-only log without inferring a pass or a failure count",async()=>{
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[{...results.runs[0],rounds:[],malformed_lines:2}]});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    expect(await screen.findByText("No readable round records in this archive.")).toBeVisible();
    expect(screen.getByText(/2 malformed log line/)).toBeVisible();
    expect(screen.queryByText("0 failures")).toBeNull();
    expect(screen.queryByText("pass",{exact:true})).toBeNull();
  });
  it("shows archive read errors without reporting an empty archive as complete",async()=>{
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[],error:"Archived delivery record unavailable."});
    const {rerender}=render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    expect(await screen.findByRole("alert")).toHaveTextContent("Archived delivery record unavailable.");
    expect(screen.queryByText("No round log recorded in the available archive.")).toBeNull();
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[],unreadable_archives:1});
    rerender(<HeldoutDeliveryView name="sampler" jobs={jobs} onSelectJob={vi.fn()}/>);
    expect(await screen.findByRole("status")).toHaveTextContent("1 archive folder(s) could not be read.");
  });
  it("reports an oversized log as skipped, not as a round result",async()=>{
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs:[],oversized_logs:1});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    expect(await screen.findByRole("status")).toHaveTextContent("1 archived log(s) skipped because they are too large (over 20 MB).");
    expect(screen.queryByText("pass",{exact:true})).toBeNull();
  });
  it.each([undefined,null,{}])("handles an absent or non-array runs value (%s)",async(runs)=>{
    fetchHeldoutDelivery.mockResolvedValueOnce({...results,runs});
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={vi.fn()}/>);
    expect(await screen.findByText("No round log recorded in the available archive.")).toBeVisible();
    expect(screen.queryByText("pass",{exact:true})).toBeNull();
  });
  it("clamps the selected run and round if the available arrays shrink",async()=>{
    // Simulate the existing response being shortened before a subsequent render.
    const payload=structuredClone(results);
    payload.runs.push({...structuredClone(payload.runs[0]),source:"second",log:"second.jsonl"});
    fetchHeldoutDelivery.mockResolvedValueOnce(payload);
    const props={name:"dryer",jobs,onSelectJob:vi.fn()};
    const {rerender}=render(<HeldoutDeliveryView {...props}/>);
    const select=await screen.findByLabelText("Archive run");
    fireEvent.change(select,{target:{value:"1"}});
    expect(select).toHaveValue("1");
    payload.runs.pop();
    rerender(<HeldoutDeliveryView {...props}/>);
    const history=screen.getByRole("group",{name:"Choose recorded round"});
    expect(within(history).getByRole("button",{name:/Round 3/})).toHaveAttribute("aria-pressed","true");
    fireEvent.click(within(history).getByRole("button",{name:/Round 3/}));
    payload.runs[0].rounds.pop();
    rerender(<HeldoutDeliveryView {...props}/>);
    expect(within(history).getByRole("button",{name:/Round 2/})).toHaveAttribute("aria-pressed","true");
    expect(screen.getByText(/Viewing round 2/)).toBeVisible();
  });
  it("selects a different job only by explicit navigation and reports unavailable archives",async()=>{
    const select=vi.fn();
    fetchHeldoutDelivery.mockRejectedValueOnce(new Error("not found"));
    render(<HeldoutDeliveryView name="dryer" jobs={jobs} onSelectJob={select}/>);
    expect(await screen.findByRole("alert")).toHaveTextContent("not found");
    fireEvent.change(screen.getByLabelText("Held-out job"),{target:{value:"sampler"}});
    expect(select).toHaveBeenCalledWith("sampler");
    expect(fetchHeldoutDelivery).toHaveBeenCalledTimes(1);
  });
});
