import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("./api", () => ({
  fetchScenes: vi.fn(async () => []), fetchSceneManifest: vi.fn(), fetchSceneRecords: vi.fn(async () => ({ records: [] })),
  fetchHealth: vi.fn(async () => ({
    ok: true,
    version: "1.1.0",
    llm_policy: { qwen_llm_first: false },
  })),
  fetchExamples: vi.fn(async () => ({ examples: [] })),
  fetchDonorFixtures: vi.fn(async () => ({ fixtures: [] })),
  fetchJobs: vi.fn(async () => ({ jobs: [] })),
  fetchVisionCapabilities: vi.fn(async () => null),
  fetchJobResult: vi.fn(),
  benchStatus: vi.fn(async () => ({ open_gate_count: 0, power_on_authorized: false })),
  benchSubmit: vi.fn(),
  benchSubmitCapture: vi.fn(),
  renderProjectPackage: vi.fn(),
  composeAgentLoop: vi.fn(),
  fetchDesignQuality: vi.fn(),
  fetchModuleCatalog: vi.fn(async () => ({ modules: [] })),
  clarifyIntent: vi.fn(),
  donorBoardVision: vi.fn(),
  visionEnrichIntake: vi.fn(),
  jobBundleUrl: (id) => `/v1/jobs/${id}/bundle.zip`,
  buildPackageArchiveUrl: (dir) => `/v1/build-files/package-archive?build_dir=${encodeURIComponent(dir)}`,
  submitComposeJob: vi.fn(),
  submitSpliceJob: vi.fn(),
  fetchJob: vi.fn(),
}));

vi.mock("./hooks/useSpliceJob.js", () => ({
  useSpliceJob: () => ({
    job: null,
    result: null,
    error: null,
    active: false,
    elapsedSec: 0,
    stageLabel: "",
    jobKind: "splice",
    startBuild: vi.fn(),
    startCompose: vi.fn(),
    reset: vi.fn(),
    clearError: vi.fn(),
  }),
}));

vi.mock("./components/InterfaceLabPanel.jsx", () => ({
  default: function MockLab() {
    return <div data-testid="interface-lab-inner">lab</div>;
  },
}));

vi.mock("./components/PipelineVisual.jsx", () => ({
  default: function MockPipe() {
    return <div>pipeline</div>;
  },
}));

import App from "./App.jsx";
import { isAdvancedView, VIEWS } from "./nav.js";

describe("App navigation integration", () => {
  beforeEach(() => {
    cleanup();
    window.history.replaceState(null, "", "/library");
    vi.stubGlobal("fetch", vi.fn(async (url, options = {}) => {
      let body = { builds: [], designers: [], jobs: [], boards: [], projects: [], cases: [], assessments: [], reviews: [], revisions: [] };
      if (String(url).endsWith("/health")) body = { ok: true };
      if (options.method === "PUT") body = { project: { revision: 1, saved_at: "2026-11-18" } };
      if (String(url).includes("/engineering/assurance")) body = { revision: 1, assurance: { claims: [], outputs: [] } };
      return { ok: true, json: async () => body };
    }));
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("has the product's one bar on the older screens too, and it leads back to the start page", async () => {
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Reference designs" })).toBeInTheDocument();
    // doors that opened on a white page or on "not packaged in this build" are not in a person's way
    for (const dead of ["nav-complete-assembly", "nav-sortcell", "nav-product-explorer"]) expect(screen.queryByTestId(dead)).toBeNull();
    expect(screen.queryByRole("button", { name: "Quick demo" })).toBeNull();
    // a new idea is described on the project screen only
    for (const other of ["Start from a goal", "Start from parts you have", "Describe a design", "New project"]) expect(screen.queryByRole("button", { name: other })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Examples" }));
    expect(await screen.findByTestId("examples-page", {}, { timeout: 4000 })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "New" }));
    expect(await screen.findByRole("heading", { name: "New project" }, { timeout: 4000 })).toBeInTheDocument();
    expect(window.location.pathname + window.location.search).toBe("/?view=new");
  });

  it("says when HS cannot be reached, and nothing when it can", async () => {
    const api = await import("./api");
    render(<App />);
    await screen.findByRole("heading", { name: "Reference designs" });
    expect(screen.queryByText("HS is not running")).toBeNull();
    cleanup();
    api.fetchHealth.mockRejectedValueOnce(new Error("refused"));
    render(<App />);
    expect(await screen.findByText("HS is not running")).toBeInTheDocument();
  });

  it("Interface Lab is reachable only through the developer screens", async () => {
    render(<App />);
    expect(screen.queryByTestId("interface-lab")).not.toBeInTheDocument();
    cleanup();
    window.history.replaceState(null, "", "/advanced");
    render(<App />);
    expect(await screen.findByTestId("advanced-hub")).toBeInTheDocument();
    expect(isAdvancedView(VIEWS.lab)).toBe(true);
    await userEvent.click(screen.getByTestId("advanced-lab"));
    expect(await screen.findByTestId("interface-lab")).toBeInTheDocument();
  });
});
