/**
 * What glows inside a thing, and why. A light always says something, and goes out when it is said: a part was chosen, the power is on, a join would destroy something,
 * a question is open. The ways it runs along are drawn on the board between contacts HS knows; the route itself is assumed, and the key says so.
 * No React and no three.js here, so it can be tested.
 */
export const SAYS = { power: "battery supply", charge: "charging, 5 V", low: "5 V", data: "data", signal: "signals", radio: "radio", ground: "minus", unknown: "not known what runs here", refused: "would destroy it", question: "open question", on: "on in the simulation", fault: "fault in the simulation" };

const joined = (r) => r.join && r.need?.what === "power";

/**
 * {ways: [{unit, kind, mode}], marks: [{unit, kind, says}], key: [[kind, words]], assumed}
 * ``facts``: what the model says of its bodies; ``rows``: the joins as HS judged them; ``looked``: the bodies of the chosen part; ``power``: whether the person has switched it on;
 * ``question``: {units, says} of the one open question that is shown now; ``deviceOf``: which old device a body belongs to.
 * mode: "flow" runs the way the current goes, "still" only shines, "burn" is a supply that would destroy what it reaches.
 */
export function glowOf({ facts = {}, rows = [], looked = new Set(), power = false, question = null, deviceOf = () => null }) {
  const ways = new Map();
  const marks = [];
  const all = Object.entries(facts).filter(([, f]) => f.glow);
  for (const [unit, { glow }] of all) {
    const way = { unit, kind: glow.kind, mode: glow.flows ? "flow" : "still" };
    if (glow.touches?.some((t) => looked.has(t)) || (power && glow.flows)) ways.set(unit, way);
  }
  for (const r of rows) {
    if (!joined(r) || !["refused", "fits", "reckoned", "not_known"].includes(r.state)) continue;
    for (const [unit, { glow }] of all) {
      if (glow.need?.[0] !== r.need.module || glow.need?.[1] !== r.need.by || deviceOf(glow.touches[0]) !== r.need.device) continue;
      if (r.state === "refused") { ways.set(unit, { unit, kind: "refused", mode: "burn" }); marks.push({ unit: glow.touches[0], kind: "refused", says: r.join.says ?? r.says ?? "" }); }
      else if (!ways.has(unit)) ways.set(unit, { unit, kind: glow.kind, mode: "still" }); // it would fit: calm, in its own colour
    }
  }
  if (question?.units?.length) marks.push({ unit: question.units[0], kind: "question", says: question.says });
  const kinds = [...new Set([...ways.values(), ...marks].map((x) => x.kind))];
  return { ways: [...ways.values()], marks, key: kinds.map((k) => [k, SAYS[k] ?? k]), assumed: ways.size > 0 };
}
