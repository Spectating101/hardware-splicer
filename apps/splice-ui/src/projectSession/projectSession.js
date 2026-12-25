/** The saved project a page of the older workspace shows. Nothing here edits it. */

export function createEmptySession(overrides = {}) {
  const o = overrides && typeof overrides === "object" ? overrides : {};
  return {
    projectId: o.projectId || null,
    projectName: o.projectName || "",
    goal: o.goal || "",
    mode: o.mode || "greenfield",
    ...(o.partAssembly ? { partAssembly: o.partAssembly } : {}),
    ...(o.partSubstitution ? { partSubstitution: o.partSubstitution } : {}),
    intake: o.intake || null,
    constraints: o.constraints || null,
    machineProject: o.machineProject || null,
    snapshotRevision: Number.isInteger(o.snapshotRevision) ? o.snapshotRevision : 0,
  };
}

export const ACTIONS = Object.freeze({
  RESTORE_PROJECT_SNAPSHOT: "RESTORE_PROJECT_SNAPSHOT",
  SET_MACHINE_PROJECT: "SET_MACHINE_PROJECT",
});

export function projectSessionReducer(state, action) {
  switch (action.type) {
    case ACTIONS.RESTORE_PROJECT_SNAPSHOT: {
      const snapshot = action.snapshot && typeof action.snapshot === "object" ? action.snapshot : {};
      return createEmptySession({ ...snapshot, projectId: snapshot.projectId || action.projectId || null,
        snapshotRevision: Number.isInteger(action.revision) ? action.revision : 0 });
    }

    case ACTIONS.SET_MACHINE_PROJECT:
      return { ...state, machineProject: action.machineProject || null };

    default:
      return state;
  }
}
