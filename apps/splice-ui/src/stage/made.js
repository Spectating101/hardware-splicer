/** What a finished design brings to the stage. No three.js here, so that a page can ask without loading it. */

/** The design drawn for the stage, among its files: ``stage.glb`` in its own folder, or null. */
export const drawnForStage = (made) => (made?.files ?? []).find((f) => /(^|\/)stage\.glb$/.test(f.path)) ?? null;

/** What the design's record says of each body, in the form the stage reads. What it does not say stays "unsaid", and is called so. */
export const bodiesFrom = (record) => (record?.bodies ?? []).map((b) => ({ label: b.label, name: b.name ?? b.label, from: b.from ?? { kind: "unsaid" }, ntd: b.ntd ?? null }));
