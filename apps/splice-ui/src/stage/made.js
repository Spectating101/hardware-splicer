/** What a finished design brings to the stage. No three.js here, so that a page can ask without loading it. */

/** The design drawn for the stage, among its files: ``stage.glb`` in its own folder, or null. */
export const drawnForStage = (made) => (made?.files ?? []).find((f) => /(^|\/)stage\.glb$/.test(f.path)) ?? null;

/** What the design's record says of each body, in the form the stage reads. What it does not say stays "unsaid", and is called so. */
export const bodiesFrom = (record) => (record?.bodies ?? []).map((b) => ({ label: b.label, name: b.name ?? b.label, from: b.from ?? { kind: "unsaid" }, ntd: b.ntd ?? null, ...(b.number != null ? { number: b.number } : {}) }));

/** The lines of the parts list that have a price, each once: ``ntd`` is the price of the whole line, and several bodies may stand on one line (``number``). Never to be added up body by body. */
export const pricedOnce = (bodies) => { const seen = new Set(); return bodies.filter((b) => { const line = b.number ?? b.label; if (!b.ntd || seen.has(line)) return false; seen.add(line); return true; }); };
