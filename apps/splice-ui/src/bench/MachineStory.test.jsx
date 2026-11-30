import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import MachineStory3D, { MachineStoryText } from "./MachineStory3D.jsx";
import { StageDetails, stageWorstStatus } from "./MachineCard.jsx";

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

describe("MachineStoryText", () => {
  it("renders sizing failure, unrun FEM checks, and stale items", () => {
    render(<MachineStoryText story={STORY} />);

    const shoulderRow = screen.getByText("Shoulder stall share").closest("tr");
    expect(shoulderRow).not.toBeNull();
    expect(shoulderRow).toHaveTextContent("0.493 share");
    expect(shoulderRow).toHaveTextContent("0.657 share");
    expect(within(shoulderRow).getByText("fails")).toBeInTheDocument();

    const stressStage = screen.getByRole("heading", { name: "Link stress (FEM)" }).closest("section");
    expect(stressStage).not.toBeNull();
    expect(within(stressStage).getAllByText("not run")).toHaveLength(2);

    expect(
      screen.getByText("HS-BUS-A servo bus protocol (follows ROBOTIS DYNAMIXEL TTL; not checked with Feetech STS3215)"),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Not checked for rev B" })).toBeInTheDocument();
    expect(within(shoulderRow).queryByText("checked")).toBeNull();
    expect(shoulderRow.querySelector("td")).toHaveAttribute(
      "title",
      "checked · projects/hs-arm-a/verification.json:static_torque.shoulder.stall_share",
    );
  });

  it("splits key facts, hides checked/given chips, and expands fit iteration source when selected", () => {
    const powerStage = {
      key: "power",
      title: "Power",
      facts: [
        {
          label: "Holding current (stretched)",
          a: 2.1,
          b: 1.8,
          unit: "A",
          status_a: "checked",
          status_b: "given",
          source_a: "fixture/power.json:hold_a",
          source_b: "fixture/power.json:hold_b",
        },
        {
          label: "Extra thermal margin",
          a: 12,
          b: 14,
          unit: "C",
          status_a: "checked",
          status_b: "checked",
          source_a: "fixture/power.json:extra",
          source_b: "fixture/power.json:extra",
        },
      ],
      prior_designs: [
        {
          name: "SO-100",
          what_was_taken: "bus fuse layout",
          source: "fixture/prior.json:so100",
        },
      ],
    };

    const { container } = render(<StageDetails stage={powerStage} rev="A" bothActive={false} />);
    expect(screen.getByText("Holding current (stretched)")).toBeInTheDocument();
    const details = container.querySelector("details.wb-machine-more");
    expect(details).not.toBeNull();
    expect(within(details).getByText("All figures (1)")).toBeInTheDocument();
    expect(within(details).getByText("Extra thermal margin")).toBeInTheDocument();
    expect(screen.queryByText("checked")).toBeNull();
    expect(screen.queryByText("given")).toBeNull();

    const priorItem = container.querySelector(".wb-machine-list li");
    expect(priorItem).toHaveAttribute("title", "fixture/prior.json:so100");
    expect(priorItem).toHaveTextContent("SO-100, bus fuse layout");

    const fitStage = {
      key: "fit",
      title: "Fit",
      facts: [],
      iterations: [
        {
          before: "jaw clash 1.2 mm",
          after: "jaw clear 0.8 mm",
          why: "widened clevis pocket",
          source: "fixture/fit.json:iter0",
        },
      ],
    };

    const { rerender } = render(
      <StageDetails stage={fitStage} rev="A" bothActive={false} selectedIter={null} onSelectIter={() => {}} />,
    );
    expect(screen.queryByText("fixture/fit.json:iter0")).toBeNull();

    rerender(
      <StageDetails stage={fitStage} rev="A" bothActive={false} selectedIter={0} onSelectIter={() => {}} />,
    );
    expect(screen.getByText("fixture/fit.json:iter0")).toBeInTheDocument();
  });

  it("computes stageWorstStatus per revision using fails > not run > stale > checked/given", () => {
    expect(stageWorstStatus(STORY.stages[0], "B")).toBe("fails");
    expect(stageWorstStatus(STORY.stages[0], "A")).toBe("checked");
    expect(stageWorstStatus(STORY.stages[1], "A")).toBe("not run");
    expect(stageWorstStatus(STORY.stages[1], "B")).toBe("not run");

    const mixedStage = {
      key: "mixed",
      title: "Mixed",
      facts: [
        { label: "F1", status_a: "given", status_b: "stale" },
        { label: "F2", status_a: "checked", status_b: "not run" },
      ],
    };
    expect(stageWorstStatus(mixedStage, "A")).toBe("checked");
    expect(stageWorstStatus(mixedStage, "B")).toBe("not run");

    const givenOnlyStage = {
      key: "given",
      title: "Given",
      facts: [{ label: "F1", status_a: "given", status_b: "stale" }],
    };
    expect(stageWorstStatus(givenOnlyStage, "A")).toBe("given");
    expect(stageWorstStatus(givenOnlyStage, "B")).toBe("stale");
  });

  it("renders the stage rail, rev caption, card eyebrow, separate units, and no nav dots in MachineStory3D", () => {
    const { container } = render(<MachineStory3D story={STORY} />);

    const rail = container.querySelector(".wb-machine-rail");
    expect(rail).not.toBeNull();
    expect(within(rail).getByRole("button", { name: "Actuator sizing, checked" })).toHaveAttribute(
      "aria-current",
      "step",
    );
    expect(within(rail).getByRole("button", { name: "Link stress (FEM), not run" })).toBeInTheDocument();
    expect(within(rail).getByText("Rev A · 3x XM430-W350-T, 3x XL430-W250-T")).toBeInTheDocument();

    expect(screen.getByText("Stage 1 of 3")).toBeInTheDocument();
    expect(container.querySelectorAll(".wb-tour-dot")).toHaveLength(0);
    expect(container.querySelector(".wb-machine-unit")).toHaveTextContent("share");

    fireEvent.click(within(rail).getByRole("button", { name: "Rev B" }));
    expect(within(rail).getByRole("button", { name: "Actuator sizing, fails" })).toBeInTheDocument();
    expect(within(rail).getByText("Rev B · 6x STS3215-12V")).toBeInTheDocument();
  });
});
