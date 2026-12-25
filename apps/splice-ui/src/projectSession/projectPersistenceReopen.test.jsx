import { act, renderHook, waitFor } from "@testing-library/react";
import { useReducer } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useSavedProject } from "./projectPersistence";
import { createEmptySession, projectSessionReducer } from "./projectSession.js";

const MACHINE = { project_id: "drone-build", components: [], constraints: [], artifacts: [] };
const STORED = {
  // As the older workspace saved it, with fields no page reads any more.
  full: { projectId: "drone-build", projectName: "Drone build", goal: "Fly", intake: { goal: "Fly", project_name: "Drone build" }, machineProject: MACHINE,
    graph: { nodes: [], edges: [] }, currentStage: "design", dirty: true, sessionOrigin: "new" },
  // A legacy snapshot written by a script: no defaults and no machine model.
  legacy: { projectId: "drone-build", projectName: "Drone build", mode: "greenfield", goal: "Fly",
    intake: { goal: "Fly", project_name: "Drone build" }, constraints: { location: "Taiwan" } },
};

function stubBackend(snapshot) {
  const fetchMock = vi.fn(async (url, options = {}) => {
    const text = String(url);
    let body = { projects: [] };
    if (options.method === "PUT") body = { project: { revision: 99, saved_at: "now" } };
    else if (text.includes("/machine-projects/from-intake")) body = { project: MACHINE };
    else if (/\/v1\/projects\/drone-build(\?|$)/.test(text)) {
      body = { project: { project_id: "drone-build", revision: 2, saved_at: "then", snapshot } };
    }
    return { ok: true, status: 200, json: async () => body };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function useHarness() {
  const [session, dispatch] = useReducer(projectSessionReducer, undefined, () => createEmptySession());
  return { session, project: useSavedProject({ session, dispatch }) };
}

afterEach(() => vi.unstubAllGlobals());

describe("reopening a saved project", () => {
  it.each(["full", "legacy"])("shows a %s snapshot with its machine model, and never writes a revision", async (kind) => {
    const fetchMock = stubBackend(STORED[kind]);
    const { result } = renderHook(() => useHarness());
    for (let open = 0; open < 3; open += 1) {
      await act(async () => { await result.current.project.openProject("drone-build"); });
      await waitFor(() => expect(result.current.session.machineProject).toEqual(MACHINE));
    }
    expect(result.current.session).toMatchObject({ projectName: "Drone build", snapshotRevision: 2 });
    expect(result.current.project.historicalProjectId).toBeNull();
    expect(fetchMock.mock.calls.filter(([url, options]) => options?.method && !String(url).includes("from-intake"))).toEqual([]);
  });
});
