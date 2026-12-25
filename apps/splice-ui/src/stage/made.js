/** What a finished design brings to the stage. No three.js here, so that a page can ask without loading it. */

/** The design drawn for the stage, among its files: ``stage.glb`` in its own folder, or null. */
export const drawnForStage = (made) => (made?.files ?? []).find((f) => /(^|\/)stage\.glb$/.test(f.path)) ?? null;

/**
 * What the design's record says of each body, in the form the stage reads. What it does not say stays "unsaid", and is called so; what it says to be in no line of the parts list ("-") is "none".
 * ``alone``: its own name, where several bodies stand on one line of the list and the line's name would not tell them apart.
 */
export function bodiesFrom(record) {
  const all = record?.bodies ?? []; const on = (b) => b.number != null && all.filter((x) => x.number === b.number).length > 1;
  return all.map((b) => { const from = b.from ?? { kind: "unsaid" }; return { label: b.label, name: b.name ?? b.label, from: from.kind === "unsaid" && record.drawn?.[b.label] === "-" ? { kind: "none" } : from, ntd: b.ntd ?? null, ...(b.number != null ? { number: b.number } : {}), ...(on(b) ? { alone: b.label.replaceAll("_", " ") } : {}) }; });
}

/** The lines of the parts list that these bodies stand on, each once: ``ntd`` is the price of the whole line, and several bodies may stand on one line (``number``). Never to be added up body by body. */
export const linesOf = (bodies) => { const seen = new Set(); return bodies.filter((b) => { const line = b.number ?? b.label; if (seen.has(line)) return false; seen.add(line); return true; }); };
