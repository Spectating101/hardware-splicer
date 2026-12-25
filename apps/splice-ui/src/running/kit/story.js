/**
 * HS's own simulation (``playback``) as a story: what a signal is at a moment, where something happens, and how fast the clock should run so that a person sees it.
 * Nothing here adds a value: between two entries of a line it goes straight, a step holds until the next. No React and no three.js, so it can be tested.
 */
export const step = (run, name, t) => { let v = 0; for (const [at, x] of run.tracks[name]?.steps ?? []) { if (at > t) break; v = x; } return v; };
export function line(run, name, t) {
  const l = run.tracks[name]?.line;
  if (!l?.length) return 0;
  for (let i = 1; i < l.length; i += 1) if (t < l[i][0]) { const [a, b] = [l[i - 1], l[i]]; return a[1] + ((b[1] - a[1]) * Math.max(0, t - a[0])) / Math.max(1e-6, b[0] - a[0]); }
  return l.at(-1)[1];
}
/** Every moment a signal changes, after its first entry. */
export const edges = (run, name) => (run.tracks[name]?.steps ?? []).slice(1);
/** The orders the program gives: at these the clock slows down. */
export const orders = (play, run) => Object.entries(play.signals ?? {}).filter(([, s]) => s.kind === "output").flatMap(([n]) => edges(run, n).map(([t]) => t)).sort((a, b) => a - b);
/** What HS did to it, and every change: near these there is something to see. */
export const moments = (run) => [...Object.keys(run.tracks).flatMap((n) => edges(run, n).map(([t]) => t)), ...(run.hs_did ?? []).map((d) => d.t), ...(run.faults ?? []).map((f) => f.t)].filter((t) => t != null).sort((a, b) => a - b);

/** How fast the clock runs at ``t``: about a twentieth right at an order, its own speed near anything else, and quicker where nothing happens (``quick``: nobody has touched it). */
export function pace(play, run, t, quick = false) {
  const off = (list, before, after) => list.reduce((n, m) => Math.min(n, t < m ? (m - t) * before : (t - m) * after), Infinity);
  const near = off([...orders(play, run), ...(run.faults ?? []).map((f) => f.t).filter((x) => x != null)], 1, 1.7);
  if (near < 0.16) return 0.05 + (near / 0.16) * 0.4;
  if (near < 0.6) return 0.45 + ((near - 0.16) / 0.44) * 0.55;
  if (!quick) return 1;
  const any = off(moments(run), 0.9, 0.7);
  return any > 0.55 ? Math.min(11, 1 + (any - 0.55) * 8) : 1;
}
/** Time HS jumped over is not played: the clock jumps with it. */
export const over = (run, t) => (run.skipped ?? []).find(([a, b]) => t > a && t < b)?.[1] ?? t;
/** Where a run begins to be worth watching: a little before the first thing that happens. */
export const opening = (run) => Math.max(0, (moments(run)[0] ?? 0) - 0.85);
