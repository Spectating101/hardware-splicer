import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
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

const SNAPSHOTS = {
  1: { projectId: "plotter", projectName: "Pen plotter", mode: "greenfield", goal: "Plot A4 pages",
    intake: { goal: "Plot A4 pages", project_name: "Pen plotter" } },
  2: { projectId: "plotter", projectName: "Pen plotter r2", mode: "greenfield", goal: "Plot A3 pages",
    intake: { goal: "Plot A3 pages", project_name: "Pen plotter r2", owned_units: [
      { unit_id: "unit-1", name: "Printer stepper", source: "owned", known_facts: "Declared type: motor" }, { unit_id: "unit-2", name: "Old fan", source: "owned", known_facts: "" }] } },
};

function respond(body, status = 200) {
  return { ok: status < 400, status, statusText: status === 404 ? "Not Found" : "OK", json: async () => body };
}

function projectRequests() {
  return fetch.mock.calls.map(([url]) => String(url).replace(/^.*(?=\/v1\/)/, ""))
    .filter((url) => /^\/v1\/projects\/[^/]+(\?|$)/.test(url));
}

describe("App URL routing", () => {
  beforeEach(() => {
    cleanup();
    vi.stubGlobal("fetch", vi.fn(async (url, options = {}) => {
      const text = String(url);
      if (text.endsWith("/health")) return respond({ ok: true });
      if (text.endsWith("/v1/builds")) return respond({ builds: [], designers: [] });
      if (text.endsWith("/v1/toolbelt/tools")) return respond([]);
      if (text.endsWith("/v1/toolbelt/hs_external_tools")) return respond({ok:true,result:{tools:[]}});
      if (text.endsWith("/v1/bench/jobs")) return respond({jobs:[]});
      if (text.endsWith("/v1/bench/spine")) return respond({steps:[]});
      if (text.endsWith("/v1/bench/design-boards")) return respond({boards:[]});
      if (options.method === "PUT") return respond({ project: { revision: 3, saved_at: "2026-11-20" } });
      const project = /\/v1\/projects\/([^/?]+)(?:\?revision=(\d+))?$/.exec(text);
      if (project) {
        if (project[1] !== "plotter") return respond({ detail: "Project not found" }, 404);
        const revision = Number(project[2] || 2);
        if (!SNAPSHOTS[revision]) return respond({ detail: "Revision not found" }, 404);
        return respond({ project: { project_id: "plotter", revision, saved_at: "2026-11-20", snapshot: SNAPSHOTS[revision] } });
      }
      if (text.endsWith("/v1/projects")) {
        return respond({ projects: [{ project_id: "plotter", name: "Pen plotter", latest_revision: 2, saved_at: "2026-11-20" }] });
      }
      return respond({ projects: [], cases: [], assessments: [], reviews: [], revisions: [] });
    }));
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    window.history.replaceState(null, "", "/");
  });

  it("asks an AI about one of a saved project's parts, with the question written and nothing sent", async () => {
    window.history.replaceState(null, "", "/projects/plotter");
    const user = userEvent.setup(); render(<App />);
    expect(await screen.findByTestId("project-bench",{},{timeout:8000})).toBeInTheDocument();
    await user.click(screen.getAllByRole("button",{name:"Select for review"})[0]);
    await user.click(screen.getByRole("button",{name:"Review with AI Co-Engineer"}));
    expect(await screen.findByRole("heading",{name:"Ask an AI"},{timeout:4000})).toBeInTheDocument();
    await waitFor(()=>expect(window.location.pathname + window.location.search).toBe("/?tool=ask")); // the heading can stand a moment before the address
    await waitFor(()=>expect(screen.getAllByRole("textbox").some(el=>el.value.includes("Printer stepper") && el.value.includes("project_revision"))).toBe(true));
    expect(fetch.mock.calls.some(([url,opts])=>String(url).includes("/v1/bench/ai") && opts?.method==="POST")).toBe(false);
  }, 15000); // the first test of the file also loads the workspace's code

  it.each(["/projects", "/projects/new"])("the old address %s leads to the start page, with the saved projects on it", async (path) => {
    window.history.replaceState(null, "", path);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "What do you want to build?" }, { timeout: 4000 })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Pen plotter/ })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
  });

  it("reopens the project named in the URL on a fresh load", async () => {
    window.history.replaceState(null, "", "/projects/plotter");
    render(<App />);
    expect(await screen.findByTestId("project-bench")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Pen plotter r2" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/projects/plotter");
  });

  it("opens the saved revision named by ?rev=", async () => {
    window.history.replaceState(null, "", "/projects/plotter?rev=1");
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "Pen plotter" })).toBeInTheDocument();
    expect(projectRequests()).toContain("/v1/projects/plotter?revision=1");
    expect(window.location.search).toBe("?rev=1");
    expect(screen.getByText(/opened from a revision link, read-only; changes here are not saved/)).toBeInTheDocument();
    // An older revision is never written back: saving it would fork the project's history.
    await new Promise((resolve) => setTimeout(resolve, 900));
    expect(fetch.mock.calls.filter(([, options]) => options?.method === "PUT")).toEqual([]);
  });

  it("shows a not-found state for an unknown project id or revision", async () => {
    window.history.replaceState(null, "", "/projects/no-such-project");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Project not found" })).toBeInTheDocument();
    expect(screen.getByText("no-such-project", { selector: "code" })).toBeInTheDocument();
    expect(screen.queryByTestId("project-bench")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Back to projects" }));
    expect(await screen.findByRole("heading", { name: "What do you want to build?" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    cleanup();

    window.history.replaceState(null, "", "/projects/plotter?rev=9");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Project not found" })).toBeInTheDocument();
    expect(screen.getByText(/at revision 9/)).toBeInTheDocument();
  });

  it("reports a malformed revision rather than opening the latest", async () => {
    window.history.replaceState(null, "", "/projects/plotter?rev=latest");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Project not found" })).toBeInTheDocument();
    expect(screen.getByText(/not a number/)).toBeInTheDocument();
    expect(projectRequests()).toEqual([]);
  });

  it("pushes history for in-app moves so Back and Forward work", async () => {
    const user = userEvent.setup();
    window.history.replaceState(null, "", "/");
    render(<App />);
    await user.click(await screen.findByRole("button", { name: /Pen plotter/ }, { timeout: 4000 }));
    expect(await screen.findByTestId("project-bench")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/projects/plotter");

    await user.click(screen.getByRole("button", { name: "Examples" }));
    expect(window.location.search).toBe("?view=examples");
    expect(screen.queryByTestId("project-bench")).toBeNull();

    window.history.back();
    expect(await screen.findByTestId("project-bench")).toBeInTheDocument();
    // Returning to the open project does not fetch it again.
    expect(projectRequests().filter((url) => url === "/v1/projects/plotter")).toHaveLength(1);

    window.history.back();
    expect(await screen.findByRole("heading", { name: "What do you want to build?" })).toBeInTheDocument();
    window.history.forward();
    expect(await screen.findByTestId("project-bench")).toBeInTheDocument();
  });

  it("opens the reference designs and the developer screens from their URLs", async () => {
    window.history.replaceState(null, "", "/library");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Choose a design to study" })).toBeInTheDocument();
    cleanup();
    window.history.replaceState(null, "", "/advanced/interface-lab");
    render(<App />);
    expect(await screen.findByTestId("interface-lab")).toBeInTheDocument();
    cleanup();
    window.history.replaceState(null, "", "/no/such/page");
    render(<App />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });
});
