import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { STARTER_BRIEFS, scopeHardwareBrief } from "./aiBriefEngine.js";
import { OverviewView } from "./OverviewView.jsx";

describe("aiBriefEngine & OverviewView front-door alignment", () => {
  it("emits canonical hs-request CLI command alongside hs_prompt_to_job", () => {
    const starter = scopeHardwareBrief(STARTER_BRIEFS[0].brief);
    expect(starter.slug).toBe("usbc-sensor-node");
    expect(starter.hsRequestCommand).toBe(
      `hs-request '${STARTER_BRIEFS[0].brief}' --out jobs/usbc-sensor-node --second-reader --run`,
    );
    expect(starter.cliCommands[0]).toBe(starter.hsRequestCommand);
    expect(starter.cliCommands).toContain("hs-tool hs_prompt_to_job");
    expect(starter.agentPrompt).toContain("Canonical CLI command: hs-request ");

    const custom = scopeHardwareBrief("Heated yogurt incubator 42 C from salvaged kettle");
    expect(custom.slug).toBe("heated-yogurt-incubator-42");
    expect(custom.hsRequestCommand).toContain("--out jobs/heated-yogurt-incubator-42 --second-reader --run");

    const hazardous = scopeHardwareBrief("Owner's $500 pump `id` $(uname) !test");
    expect(hazardous.hsRequestCommand).toBe(
      `hs-request 'Owner'\\''s $500 pump \`id\` $(uname) !test' --out jobs/owner-s-500-pump --second-reader --run`,
    );
  });

  it("enables Scope job brief (hs_prompt_to_job) when local engine is connected and never auto-runs", () => {
    const onOpenTool = vi.fn();
    const onAskAi = vi.fn();
    render(
      <OverviewView
        measures={null}
        jobs={[]}
        boards={[]}
        engine="connected"
        aiStatus={{ mode: "live", configured: true }}
        onOpenTool={onOpenTool}
        onAskAi={onAskAi}
      />,
    );

    expect(screen.getByText(/CLI front door: hs-request /)).toBeInTheDocument();
    expect(screen.getByText(/hs-tool hs_prompt_to_job/)).toBeInTheDocument();

    const btn = screen.getByRole("button", { name: "Scope job brief (hs_prompt_to_job)" });
    expect(btn).toBeEnabled();
    fireEvent.click(btn);
    expect(onOpenTool).toHaveBeenCalledWith("hs_prompt_to_job", { prompt: STARTER_BRIEFS[0].brief });
    expect(onAskAi).not.toHaveBeenCalled();
  });

  it("falls back to onAskAi when onOpenTool is omitted and disables the action in static showcase mode", () => {
    const onAskAi = vi.fn();
    const { rerender } = render(
      <OverviewView measures={null} jobs={[]} boards={[]} engine="connected" aiStatus={null} onAskAi={onAskAi} />,
    );

    const btn = screen.getByRole("button", { name: "Scope job brief (hs_prompt_to_job)" });
    fireEvent.click(btn);
    expect(onAskAi).toHaveBeenCalledWith({
      action: "scope_brief",
      question: STARTER_BRIEFS[0].brief,
      tool: "hs_prompt_to_job",
    });

    onAskAi.mockClear();
    rerender(<OverviewView measures={null} jobs={[]} boards={[]} engine="static" aiStatus={null} onAskAi={onAskAi} />);
    const disabledBtn = screen.getByRole("button", { name: "Scope job brief (hs_prompt_to_job)" });
    expect(disabledBtn).toBeDisabled();
    fireEvent.click(disabledBtn);
    expect(onAskAi).not.toHaveBeenCalled();
  });
});
