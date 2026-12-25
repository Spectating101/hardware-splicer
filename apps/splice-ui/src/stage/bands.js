/** What a part that takes a voltage does at it: HS's own bands (``fed`` in the joins answer, bench_fed.py), looked up and nothing reckoned. A border belongs to the band below it, as in the engine. */
export const bandAt = (bands, volts) => (bands ?? []).find((b) => b.to_v == null || volts <= b.to_v * 1.0001) ?? null;

/** How far a knob has to go so that every band can be reached, the last one too. */
export const reach = (bands) => { const last = bands?.at(-1)?.from_v ?? 0; return Math.max(1, Math.ceil(last * 1.2 * 2) / 2); };

/** The same on the knob: [{does, from, to}] in shares of its way. */
export const marksOf = (bands) => { const most = reach(bands); return (bands ?? []).map((b) => ({ does: b.does, from: b.from_v / most, to: Math.min(1, (b.to_v ?? most) / most) })); };
