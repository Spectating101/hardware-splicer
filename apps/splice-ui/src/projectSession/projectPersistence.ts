import { useCallback, useEffect, useRef, useState } from "react";
import { ACTIONS } from "./projectSession.js";

/** An API failure: Error plus the HTTP status, the backend's error type and the parsed body. */
export interface RequestError extends Error {
  status: number;
  type: string;
  body: unknown;
}

/** A saved project as the API returns it (`body.project`). */
export interface ProjectEnvelope {
  project_id?: string;
  revision?: number;
  saved_at?: string;
  snapshot?: Record<string, unknown>;
  recovery?: { used?: boolean };
  [key: string]: unknown;
}

export interface ProjectBody { project?: ProjectEnvelope }

/** The session fields this module reads. */
export interface SavedSession {
  projectId?: string | null;
  intake?: unknown;
  machineProject?: unknown;
  [key: string]: unknown;
}

export type SavedProjectAction =
  | { type: typeof ACTIONS.SET_MACHINE_PROJECT; machineProject: unknown }
  | { type: typeof ACTIONS.RESTORE_PROJECT_SNAPSHOT; projectId: string; snapshot: Record<string, unknown>; revision?: number };

export interface SavedProject {
  /** Set while the project is shown at a revision the address names: that one is read-only. */
  historicalProjectId: string | null;
  openProject: (projectId: string, options?: { revision?: number | null }) => Promise<ProjectEnvelope>;
}

const API_BASE =
  import.meta.env.VITE_API_BASE !== undefined
    ? import.meta.env.VITE_API_BASE
    : import.meta.env.DEV
      ? "/api"
      : "";

interface ErrorDetail { message?: string; type?: string; error?: { message?: string; type?: string } }

async function parseJson<T>(res: Response): Promise<T> {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = (body as { detail?: string | ErrorDetail } | null)?.detail;
    const error = new Error(
      typeof detail === "string"
        ? detail
        : detail?.message || detail?.error?.message || res.statusText || `Request failed (${res.status})`,
    ) as RequestError;
    error.status = res.status;
    error.type = (typeof detail === "object" && (detail?.type || detail?.error?.type)) || "request_failed";
    error.body = body;
    throw error;
  }
  return body as T;
}

export async function loadPersistentProject(projectId: string, { revision = null }: { revision?: number | null } = {}): Promise<ProjectBody> {
  const suffix = revision !== null && revision !== undefined ? `?revision=${revision}` : "";
  return parseJson(await fetch(`${API_BASE}/v1/projects/${encodeURIComponent(projectId)}${suffix}`));
}

export async function seedMachineProjectFromIntake(intake: unknown): Promise<{ project?: unknown }> {
  return parseJson(
    await fetch(`${API_BASE}/v1/machine-projects/from-intake`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ intake }),
    }),
  );
}

/** Opens a project the older workspace saved. It is read here and never written back. */
export function useSavedProject({ session, dispatch, enabled = true }: { session: SavedSession; dispatch: (action: SavedProjectAction) => void; enabled?: boolean }): SavedProject {
  const [historicalProjectId, setHistoricalProjectId] = useState<string | null>(null);
  const seededRef = useRef<string | null>(null);

  // A snapshot from before machine models gets one derived from its intake: shown, not saved.
  useEffect(() => {
    if (!enabled || !session.projectId || !session.intake || session.machineProject) return undefined;
    const projectId = session.projectId;
    if (seededRef.current === projectId) return undefined;
    seededRef.current = projectId;
    let cancelled = false;
    seedMachineProjectFromIntake(session.intake)
      .then((body) => { if (!cancelled) dispatch({ type: ACTIONS.SET_MACHINE_PROJECT, machineProject: body.project || null }); })
      .catch(() => { if (!cancelled) seededRef.current = null; }); // the page then says that the parts are not known
    return () => { cancelled = true; if (seededRef.current === projectId) seededRef.current = null; };
  }, [dispatch, enabled, session.intake, session.machineProject, session.projectId]);

  const openProject = useCallback(async (projectId: string, { revision = null }: { revision?: number | null } = {}) => {
    const envelope: ProjectEnvelope = (await loadPersistentProject(projectId, { revision })).project || {};
    setHistoricalProjectId(revision !== null && revision !== undefined ? envelope.project_id || projectId : null);
    seededRef.current = null;
    dispatch({ type: ACTIONS.RESTORE_PROJECT_SNAPSHOT, projectId: envelope.project_id || projectId, snapshot: envelope.snapshot || {}, revision: envelope.revision });
    return envelope;
  }, [dispatch]);

  return { historicalProjectId, openProject };
}
