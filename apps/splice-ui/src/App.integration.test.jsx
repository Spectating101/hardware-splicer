import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("./api", () => ({
  fetchScenes: vi.fn(async () => [{ project_id: "plotter", title: "Pen plotter scene", geometry_status: "available", revisions: ["v1"] }]), fetchSceneManifest: vi.fn(), fetchSceneRecords: vi.fn(async () => ({ records: [] })),
  fetchHealth: vi.fn(async () => ({ ok: true, version: "1.1.0" })),
}));

import App from "./App.jsx";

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
    // a new idea is described on the project screen only
    for (const other of ["Start from a goal", "Start from parts you have", "Describe a design", "New project"]) expect(screen.queryByRole("button", { name: other })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Examples" }));
    expect(await screen.findByTestId("examples-page", {}, { timeout: 20000 })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "New" }));
    expect(await screen.findByRole("heading", { name: "New project" }, { timeout: 20000 })).toBeInTheDocument();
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

  it("lists every scene manifest for whoever works on HS", async () => {
    window.history.replaceState(null, "", "/advanced");
    render(<App />);
    expect(await screen.findByRole("button", { name: "Pen plotter scene" })).toBeInTheDocument();
  });
});
