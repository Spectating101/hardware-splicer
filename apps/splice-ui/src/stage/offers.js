/** What the stage says beside a part, out of the maps and HS's joins. No sentence is made up here, and no device is known. */

export const partName = (m) => m.name.split(/:| \(|, /)[0];
export const partKey = (device, id) => `${device}/${id}`;

/** An amount of current as a person says it: 1.09, 0.46, 0.0035. */
export const short = (a) => Number(a >= 0.1 ? a.toFixed(2) : a.toPrecision(2));
/** "up to 1.1 A", or "0.46 to 1.09 A by model" where the most it gives or takes is another one on each model seen; "" where nobody has said it. */
export function amps({ a_peak: peak, a_max: most, a } = {}) {
  const top = peak ?? most; if (Array.isArray(top) && top[0] !== top.at(-1)) return `${short(top[0])} to ${short(top.at(-1))} A by model`;
  const one = [top ?? a].flat().at(-1); return one != null ? `up to ${short(one)} A` : "";
}

/** "12 to 24 V, up to 1.1 A": the figures of a map, or "" where it has none. */
export function figures({ v, ...rest } = {}) {
  const volts = Array.isArray(v) ? (v[0] === v.at(-1) ? `${v[0]} V` : `${v[0]} to ${v.at(-1)} V`) : v != null ? `${v} V` : "";
  return [volts, amps(rest)].filter(Boolean).join(", ");
}

/** The first sentence of what HS says, whole: what makes it uncertain often stands behind a semicolon. What is missing and how it was reckoned stands under Joins. */
export const first = (says = "") => { const t = says.split(/\. (?=[A-Z])/)[0].replace(/[.;]$/, ""); return t ? `${t[0].toUpperCase()}${t.slice(1)}` : ""; };

/** What of the things on the stage could feed a need, by HS's answer: [{key, part, by, state, name, volts, why, source}], what HS does not refuse first, another device before its own. */
export function offersFor(row, devices) {
  const order = { fits: 0, reckoned: 0, not_known: 1, missing: 2, refused: 3 };
  return (row.need?.sources ?? []).flatMap((source) => {
    for (const d of devices) for (const m of d.modules) if (`${m.name.split(":")[0]} of ${d.name}` === source.name) {
      const gives = (m.offers ?? []).find((o) => o.what === "power");
      return [{ key: d.key, part: m.id, by: gives?.by ?? "", state: source.state, name: partName(m), device: d.name, volts: source.gives_v, why: source.why, missing: source.missing?.name ?? null, source, own: d.name === row.need.device }];
    }
    return [];
  }).sort((a, b) => (order[a.state] ?? 1) - (order[b.state] ?? 1) || a.own - b.own);
}

/** The needs of one part that want power, each with what could feed it. */
export const powerOf = (rows, device, id, devices) => rows.filter((r) => r.need?.what === "power" && r.need.device === device.name && r.need.module === id).map((row) => ({ row, by: row.need.by ?? "", asks: figures(row.need.figures), offers: offersFor(row, devices), joined: row.join ?? null }));
