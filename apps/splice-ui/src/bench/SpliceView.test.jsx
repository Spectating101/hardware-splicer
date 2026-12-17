import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SpliceView, parseInventory } from "./SpliceView.jsx";
const tools = ["hs_plan_salvage", "hs_what_can_i_build", "hs_salvage_spec_check", "hs_salvage_fit", "hs_prompt_to_job"].map(name => ({name}));
function setup(overrides = {}) {
  const props = {engine:"connected",tools,onExecute:vi.fn(),onOpenRun:vi.fn(),onOpenTool:vi.fn(),onAskAi:vi.fn(), ...overrides};
  return {...render(<SpliceView {...props}/>),...props,user:userEvent.setup()};
}
afterEach(()=>{cleanup();localStorage.clear();});
describe("salvage workflow",()=>{
  it("parses only declared inventory and never manufactures module IDs",()=>{
    expect(parseInventory(" Phone | phone\n\n DC motor\n | invalid")).toEqual([{name:"Phone",type:"phone"},{name:"DC motor"}]);
  });
  it("plans with exact inputs, shows HOLD and opens the existing result",async()=>{
    const onExecute=vi.fn().mockResolvedValue({id:"r1",env:{tool:"hs_plan_salvage",ok:false,summary:"Missing evidence",problems:["unverified donor"],result:{verdict:"hold"},claim_boundary:"No physical evidence"}});
    const {user,onOpenRun}=setup({onExecute});
    expect(screen.getByRole("button",{name:"Plan salvage"})).toBeDisabled();
    await user.click(screen.getByText("Paste or edit inventory as text"));
    await user.type(screen.getByLabelText("Available donor devices or parts"),"Old phone | phone");
    await user.type(screen.getByLabelText("What do you want to build?"),"Rover");
    await user.click(screen.getByRole("button",{name:"Plan salvage"}));
    expect(onExecute).toHaveBeenCalledWith("hs_plan_salvage",{goal:"Rover",parts:[{name:"Old phone",type:"phone"}]});
    expect(await screen.findByText("Issues / HOLD")).toBeInTheDocument();
    expect(screen.getByText("unverified donor")).toBeInTheDocument();
    await user.click(screen.getByRole("button",{name:"Inspect full result and evidence"}));expect(onOpenRun).toHaveBeenCalledWith("r1");
    await user.type(screen.getByLabelText("What do you want to build?")," v2");expect(screen.queryByText("Issues / HOLD")).not.toBeInTheDocument();
  });
  it("saves draft, deduplicates exact module IDs and forwards declared context only on request",async()=>{
    const onExecute=vi.fn().mockResolvedValue({id:"r2",env:{tool:"hs_what_can_i_build",ok:true,result:{ready:[{}],one_part_away:[]}}});
    const {user,unmount}=setup({onExecute});
    await user.type(screen.getByLabelText("Exact device-planner module IDs"),"a, b, a");
    await user.type(screen.getByLabelText("What do you want to build?"),"Logger");
    await user.click(screen.getByRole("button",{name:"Find possible builds"}));expect(onExecute).toHaveBeenCalledWith("hs_what_can_i_build",{have:["a","b"]});
    expect(await screen.findByText("1 software candidates · 0 one part away")).toBeInTheDocument();
    unmount();const second=setup();expect(screen.getByLabelText("What do you want to build?")).toHaveValue("Logger");
    await second.user.click(screen.getAllByRole("button",{name:"Open tool"})[2]);expect(second.onOpenTool).toHaveBeenCalledWith("hs_prompt_to_job",{prompt:expect.stringContaining("Logger")});expect(second.onExecute).not.toHaveBeenCalled();
  });
  it("adds and removes inventory entries without inferring module identity",async()=>{
    const {user,onExecute}=setup();
    await user.type(screen.getByLabelText("Donor name"),"Printer motor");
    await user.type(screen.getByLabelText("Donor type"),"stepper");
    await user.click(screen.getByRole("button",{name:"Add part"}));
    expect(screen.getByText("Printer motor")).toBeInTheDocument();
    expect(screen.getByText("stepper · Declared")).toBeInTheDocument();
    expect(screen.getByLabelText("Exact device-planner module IDs")).toHaveValue("");
    expect(onExecute).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button",{name:"Remove Printer motor"}));
    expect(screen.getByText("No parts declared yet")).toBeInTheDocument();
  });
  it("keeps live tools disabled in static mode",async()=>{
    const {user,onExecute}=setup({engine:"static"});await user.type(screen.getByLabelText("Exact device-planner module IDs"),"a");expect(screen.getByRole("button",{name:"Find possible builds"})).toBeDisabled();expect(onExecute).not.toHaveBeenCalled();
  });
});
