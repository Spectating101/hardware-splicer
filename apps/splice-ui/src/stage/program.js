/**
 * What a finished machine does at any moment, read out of HS's own simulation of its program (``playback.py``). Nothing is computed here that the tracks do not say:
 * a value holds until its next entry, a counted way runs evenly between two entries, and where there is no track there is no answer.
 */
const last = (track, t) => { let [lo, hi] = [0, track.length - 1]; if (hi < 0 || track[0][0] > t) return -1; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (track[m][0] <= t) lo = m; else hi = m - 1; } return lo; };

/** The runs one can look at, each once: several rules are often held against the same run. [{run, rules: [ids]}] */
export function runsOf(playback) {
  const by = new Map();
  for (const run of playback?.ran ? playback.runs : []) { const key = JSON.stringify([run.hs_did, run.tracks]); if (!by.has(key)) by.set(key, { run, rules: [] }); }
  for (const r of playback?.rules ?? []) for (const n of r.played ?? []) { const key = JSON.stringify([playback.runs[n].hs_did, playback.runs[n].tracks]); by.get(key)?.rules.push(r.id); }
  return [...by.values()];
}

/** What every signal is at ``t`` seconds: {name: {on, count, of}}, how often it has gone on by then and how often in the whole run. */
export function signalsAt(run, t) {
  return Object.fromEntries(Object.entries(run.tracks).filter(([, k]) => k.steps).map(([name, { steps }]) => {
    const n = last(steps, t); const rises = (to) => steps.slice(0, to + 1).filter(([, v], i) => v && !(i && steps[i - 1][1])).length;
    return [name, { on: Boolean(n >= 0 && steps[n][1]), count: rises(n), of: rises(steps.length - 1) }];
  }));
}

/** Where a counted way stands at ``t``: half steps of a stepper, or null where the run has none. */
export function stepsAt(run, name, t) {
  const k = run.tracks[name]?.half_steps; if (!k?.length) return null; const n = last(k, t); if (n < 0) return k[0][1]; if (n === k.length - 1) return k[n][1];
  const [[a, x], [b, y]] = [k[n], k[n + 1]]; return b > a ? x + ((y - x) * (t - a)) / (b - a) : y;
}

/** The signal that turns something round, as far as the design names its gear: {name, per_turn, basis}, else null. Without a gear nobody knows an angle. */
export function turning(playback) {
  for (const [name, s] of Object.entries(playback?.signals ?? {})) if (s.half_steps_a_turn?.value) return { name, per_turn: s.half_steps_a_turn.value, basis: s.half_steps_a_turn.basis ?? "" };
  return null;
}

/** How far it has turned at ``t``, in turns; null where HS cannot say it. */
export function turnsAt(playback, run, t) { const by = turning(playback); const n = by ? stepsAt(run, by.name, t) : null; return n == null ? null : n / by.per_turn; }

/** What one reads beside it: the signals that act, without those that only drive another one (four coils of a motor), each with the word HS has for it. */
export function acting(playback) {
  const all = Object.entries(playback?.signals ?? {}); const parts = new Set(all.flatMap(([, s]) => (s.half_steps_a_turn ? s.shares_bodies_with ?? [] : [])));
  return all.filter(([name, s]) => s.body === "acts" && !parts.has(name)).map(([name, s]) => ({ name, says: s.says ?? name, bodies: s.bodies ?? [] }));
}

/** What HS did to it up to ``t`` that has only just happened: "start pressed". */
export const didAt = (run, t, within = 1.2) => (run.hs_did ?? []).filter((d) => d.t <= t && t - d.t < within).map((d) => d.what);
