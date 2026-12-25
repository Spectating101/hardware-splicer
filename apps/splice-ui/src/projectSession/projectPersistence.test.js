import { afterEach, expect, it, vi } from "vitest";
import { loadPersistentProject } from "./projectPersistence";

afterEach(() => vi.unstubAllGlobals());

it("reads a saved project, at a revision where one is named, and keeps the backend's words for a failure", async () => {
  const fetchMock = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ project: { revision: 2 } }) })
    .mockResolvedValueOnce({ ok: false, status: 404, statusText: "Not Found", json: async () => ({ detail: { type: "revision_not_found", message: "no revision 9" } }) });
  vi.stubGlobal("fetch", fetchMock);
  expect((await loadPersistentProject("robot drive", { revision: 2 })).project.revision).toBe(2);
  expect(fetchMock.mock.calls[0][0]).toContain("/v1/projects/robot%20drive?revision=2");
  await expect(loadPersistentProject("robot")).rejects.toMatchObject({ status: 404, type: "revision_not_found", message: "no revision 9" });
  expect(fetchMock.mock.calls[1][0]).toMatch(/\/v1\/projects\/robot$/);
});
