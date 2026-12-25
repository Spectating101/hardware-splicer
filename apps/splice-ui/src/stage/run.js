/**
 * What HS worked out for a part that is fed outside its device, played as it stands: ``runs`` of the joins (/v1/splice-maps/joins).
 * {device, module, state: still | refused | one_way | blind | counted | turns | not_known, says, figures, tracks: {position_mm: [[t, x]], current_a: [[t, a]]}, loops, assumed, next}.
 * Nothing is decided here. Without such an answer, or without its tracks, nothing moves.
 */

/** A track at a moment: straight from point to point, and the last value stays. null where there is none. */
export function at(track, t) {
  if (!track?.length) return null;
  if (t <= track[0][0]) return track[0][1];
  for (let i = 1; i < track.length; i += 1) if (t < track[i][0]) { const [a, b] = [track[i - 1], track[i]]; return a[1] + ((b[1] - a[1]) * (t - a[0])) / Math.max(1e-9, b[0] - a[0]); }
  return track.at(-1)[1];
}
export const lengthOf = (run) => Math.max(0, ...Object.values(run?.tracks ?? {}).map((t) => t?.at(-1)?.[0] ?? 0));
const GOES = new Set(["one_way", "blind", "counted", "turns"]);
/** Whether HS says that it moves, and how. */
export const moves = (run) => Boolean(run && GOES.has(run.state) && (run.tracks?.position_mm?.length > 1 || run.tracks?.turns?.length > 1));

/** The state at a moment since it was joined: {t, position, turns, current, done}. A run that does not repeat stays as it ended. */
export function now(run, since) {
  const long = lengthOf(run); const t = run?.loops && long > 0 ? since % long : Math.min(since, long);
  return { t, position: at(run?.tracks?.position_mm, t), turns: at(run?.tracks?.turns, t), current: at(run?.tracks?.current_a, t), done: !run?.loops && since >= long };
}
/** How long the way is that the places are given on: the end HS lets it meet is the end of the way in the model. */
export const wayOf = (run) => Math.max(1e-6, ...(run?.tracks?.position_mm ?? []).map(([, x]) => x));
/** The counts at a place, where HS says that it is counted: one for each strip such a device may have, [{per_inch, count}]. Empty where nobody counts. */
export function countsAt(run, position) {
  if (run?.state !== "counted" || position == null) return [];
  return (run.figures?.strips ?? []).map((s) => ({ per_inch: s.per_inch, count: Math.round((s.counts * position) / wayOf(run)) }));
}

/**
 * The way of a clip: the body in it that goes furthest, and one sweep of it from one end to the other, so that every place has its moment, with all that belongs to it (belt, pulleys, cables).
 * null for a clip in which nothing goes anywhere.
 */
export function sweepOf(clip) {
  let best = null;
  for (const k of clip.tracks) {
    if (!k.name.endsWith(".position")) continue;
    for (let axis = 0; axis < 3; axis += 1) { const v = []; for (let i = axis; i < k.values.length; i += 3) v.push(k.values[i]); const [min, max] = [Math.min(...v), Math.max(...v)]; if (!best || max - min > best.max - best.min) best = { times: k.times, v, min, max }; }
  }
  if (!best || best.max - best.min < 1e-6) return null;
  const { times, v, min, max } = best; const near = (max - min) * 0.002;
  let got = null; let from = null; // the first way from the low end to the high one without turning back
  for (let i = 0; i < v.length && !got; i += 1) { if (v[i] <= min + near) from = i; else if (from != null && v[i] < v[i - 1] - near) from = null; if (from != null && v[i] >= max - near) got = [from, i]; }
  if (!got) { from = null; for (let i = v.length - 1; i >= 0 && !got; i -= 1) { if (v[i] <= min + near) from = i; else if (from != null && v[i] < v[i + 1] - near) from = null; if (from != null && v[i] >= max - near) got = [from, i]; } }
  if (!got) return null;
  const step = Math.sign(got[1] - got[0]); const points = []; for (let i = got[0]; ; i += step) { points.push([(v[i] - min) / (max - min), times[i]]); if (i === got[1]) break; }
  points.shareAt = (time) => { let i = 0; while (i < times.length - 1 && times[i + 1] <= time) i += 1; return (v[i] - min) / (max - min); };
  return points;
}
/** The moment of the clip at which it stands at ``share`` (0 to 1) of its way. */
export function momentAt(sweep, share) {
  const s = Math.min(1, Math.max(0, share)); let [lo, hi] = [0, sweep.length - 1];
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (sweep[mid][0] <= s) lo = mid; else hi = mid; }
  const [a, b] = [sweep[lo], sweep[hi]]; return a[1] + (b[1] - a[1]) * (b[0] > a[0] ? Math.min(1, Math.max(0, (s - a[0]) / (b[0] - a[0]))) : 0);
}

/** The turning of a clip, for a motor without a way: the body in it that turns most, and the moment at which it has made so many turns. null where nothing makes a whole turn. */
export function turnOf(clip) {
  let best = null;
  for (const k of clip.tracks) {
    if (!k.name.endsWith(".quaternion")) continue;
    const q = k.values; const all = [0];
    for (let i = 4; i < q.length; i += 4) { const dot = Math.abs(q[i] * q[i - 4] + q[i + 1] * q[i - 3] + q[i + 2] * q[i - 2] + q[i + 3] * q[i - 1]); all.push(all.at(-1) + (2 * Math.acos(Math.min(1, dot))) / (2 * Math.PI)); }
    if (!best || all.at(-1) > best.all.at(-1)) best = { all, times: k.times };
  }
  if (!best || best.all.at(-1) < 1) return null;
  const { all, times } = best;
  return (turns) => { const want = turns % 1; const i = Math.max(1, all.findIndex((x) => x >= want)); const [a, b] = [all[i - 1], all[i]]; return times[i - 1] + (times[i] - times[i - 1]) * (b > a ? (want - a) / (b - a) : 0); };
}
