import { outcome } from "./buildWords.js";

/** Designs of one request, oldest first: those started from another, and those that ask for the same thing in the same words. */
export function families(builds) {
  const by = new Map(builds.map((b) => [b.id, b]));
  const root = (b) => { const seen = new Set(); let at = b; while (at.after && by.has(at.after) && !seen.has(at.id)) { seen.add(at.id); at = by.get(at.after); } return at; };
  const groups = new Map();
  for (const b of builds) {
    const first = root(b);
    const key = first.asks || first.id;
    groups.set(key, [...(groups.get(key) || []), b]);
  }
  return [...groups.values()].map((list) => list.slice().sort((a, b) => a.started_at - b.started_at));
}

const drawn = (b) => Boolean(b.picture || b.pins?.length);
const RANK = { ok: 3, partly: 3, unknown: 2, problems: 1, running: 0 };

/** The version a card shows: the newest of those that got furthest, and among equals one with something to look at. */
export function faceOf(versions) {
  const kept = versions.filter((b) => b.kept || outcome(b).tone === "ok" || outcome(b).tone === "partly");
  if (kept.some((b) => b.kept)) return kept[kept.length - 1]; // a kept project gives way only to a newer one that worked
  const worth = (b) => RANK[outcome(b).tone] * 2 + (drawn(b) ? 1 : 0);
  return versions.reduce((best, b) => (worth(b) >= worth(best) ? b : best));
}
