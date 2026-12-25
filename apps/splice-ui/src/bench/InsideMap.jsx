import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "./icons.jsx";
import { acrossOf, boardsOf, pathOf, signOf } from "./insideMap.js";
import { FATES } from "./splice.js";

const SIGNS = {
  chip: "M5 5h10v10H5zM8 5V2.5M12 5V2.5M8 17.5v-2.5M12 17.5v-2.5M5 8H2.5M5 12H2.5M17.5 8H15M17.5 12H15M8 8h4v4H8z",
  motor: "M4 5.5h9a4.5 4.5 0 0 1 0 9H4zM17.5 10h2M4 8.5H2M4 11.5H2M8 5.5v9",
  screen: "M3 4h14v10H3zM8 17h4M10 14v3M5.5 6.5h5M5.5 9h3",
  battery: "M3 6h12v8H3zM17 8.5v3M6 8.5v3M9 8.5v3M12 8.5v3",
  supply: "M11 2.5L5 11h4.5L9 17.5 15 9h-4.5z",
  camera: "M3 6h3l1.5-2h5L14 6h3v9.5H3zM10 13.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  air: "M10 16v-6M10 10a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM6 12.5a5.5 5.5 0 0 1 0-8M14 12.5a5.5 5.5 0 0 0 0-8M3.5 15a9.200 9.200 0 0 1 0-13M16.5 15a9.200 9.200 0 0 0 0-13",
  sound: "M3 8v4h3l4 3.5v-11L6 8zM13 7.5a3.5 3.5 0 0 1 0 5M15.5 5a7 7 0 0 1 0 10",
  light: "M7.5 13.5a5 5 0 1 1 5 0V15h-5zM8 17.5h4M10 9v4.5",
  sense: "M10 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM2 10s3-5 8-5 8 5 8 5-3 5-8 5-8-5-8-5z",
  keys: "M2.5 5.5h15v9h-15zM5.5 8.5h1M9.5 8.5h1M13.5 8.5h1M6.5 11.700h7",
  store: "M4 3h9l3 3v11H4zM7 3v4h5V3M7 17v-5h6v5",
  port: "M4 7h12v6H4zM7 7v3M10 7v3M13 7v3M10 13v4",
  fan: "M10 11.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM10 8.5C8 6 9 3 12 3c1 2.5 0 4.5-2 5.5zM11.5 10c2.5-2 5.5-1 5.5 2-2.5 1-4.5 0-5.5-2zM10 11.5c2 2.5 1 5.5-2 5.5-1-2.5 0-4.5 2-5.5zM8.5 10C6 12 3 11 3 8c2.5-1 4.5 0 5.5 2z",
  pump: "M10 3s5 5.5 5 9a5 5 0 0 1-10 0c0-3.5 5-9 5-9z",
  gear: "M10 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM10 2.5V5M10 15v2.5M2.5 10H5M15 10h2.5M4.700 4.700l1.800 1.800M13.5 13.5l1.800 1.800M4.700 15.300l1.800-1.800M13.5 6.5l1.800-1.800",
  case: "M3 6.5L10 3l7 3.5v7L10 17l-7-3.5zM3 6.5l7 3.5 7-3.5M10 10v7",
};
const volts = ({ v, a_peak: peak, a_max: most, a } = {}) => { const amps = peak ?? most ?? (Array.isArray(a) ? a.at(-1) : a); return [Array.isArray(v) ? `${v[0]} to ${v.at(-1)} V` : v != null ? `${v} V` : "", amps != null ? `${amps} A` : ""].filter(Boolean).join(", "); };
const WANTS = { power: "power", signal: "a signal", cooling: "cooling", "its own board": "a board that drives it" };
/** What a part asks for, in a few words, and what feeds it once something does. */
const asking = (r, giver) => (r.join ? `from ${giver ? `${giver.module.name.split(/:| \(/)[0]} (${giver.device.letter})` : r.join.a}` : `${volts(r.need.figures) || WANTS[r.need.what] || r.need.what}${volts(r.need.figures) ? "" : r.need.by ? `: ${r.need.by}` : ""}`);

/**
 * Old devices drawn from the inside. A part that is taken lights up in the colour of its device; what it still needs glows until something feeds it, and what feeds it
 * out of another device is joined to it by a lead. ``devices``: [{key, name, letter, colour, modules}], ``parts``: the parts of the splice, ``rows``: its joins. ``marks``: {module: a word for its state}, for looking for a fault. Without ``onTake`` nothing is taken out here; what must never be opened (``stays`` in the map) never is.
 */
export function InsideMap({ devices, parts, rows, marks = null, chosen, onPick, onTake = null, onJoin }) {
  const box = useRef(null);
  const [width, setWidth] = useState(720);
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === "undefined") return undefined;
    const see = new ResizeObserver(([e]) => setWidth(Math.max(320, Math.round(e.contentRect.width))));
    see.observe(box.current);
    return () => see.disconnect();
  }, []);
  const of = useMemo(() => new Map(parts.filter((p) => p.module).map((p) => [`${p.device}/${p.module}`, p])), [parts]);
  const asks = useMemo(() => { const by = new Map(); for (const r of rows) if (r.need) { const d = devices.find((x) => x.name === r.need.device); const k = `${d?.key}/${r.need.module}`; by.set(k, [...(by.get(k) ?? []), r]); } return by; }, [rows, devices]);
  const boards = useMemo(() => boardsOf(devices, { width, needs: (d, m) => asks.get(`${d}/${m}`)?.length ?? 0 }), [devices, width, asks]);
  const high = boards.length ? boards.at(-1).top + boards.at(-1).height : 0;
  /** The part of an old device that feeds a need, where one does: the engine calls it "<part> of <device>". */
  const giverOf = (r) => { for (const device of r.join ? devices : []) { const module = device.modules.find((x) => `${x.name.split(":")[0]} of ${device.name}` === r.join.a); if (module) return { device, module }; } return null; };
  const fed = [...asks].flatMap(([at, list]) => list.map((r) => ({ r, at, from: giverOf(r) }))).filter((x) => x.from);
  const giving = new Set(fed.map(({ from }) => `${from.device.key}/${from.module.id}`));
  const place = (at) => { const cut = at.indexOf("/"); return boards.find((x) => x.key === at.slice(0, cut))?.at[at.slice(cut + 1)]; };
  const leads = fed.map(({ r, at, from }) => ({ key: r.key, state: r.state, path: acrossOf(place(at), place(`${from.device.key}/${from.module.id}`), width) }));
  return (
    <div className="im" ref={box} style={{ height: high }} data-testid="inside-map">
      <svg className="im-traces" width={width} height={high} aria-hidden="true">
        {boards.map((b, n) => <g key={b.key} style={{ "--im": devices[n].colour }}>
          <rect className="im-board" x="0.5" y={b.top + 24.5} width={width - 1} height={b.height - 25} rx="10" />
          {b.traces.map((t) => { const [p, q] = [of.get(`${b.key}/${t.a}`), of.get(`${b.key}/${t.b}`)]; const [on, off] = [p?.fate === "used" || q?.fate === "used", p?.fate === "out" || q?.fate === "out"];
            const d = pathOf(t); const ends = t.straight ?? [t.points[0], t.points[2]];
            return <g key={`${t.a}/${t.b}`} data-is={p?.fate === "used" && q?.fate === "used" ? "kept" : on ? "cut" : off ? "off" : undefined}><path d={d} /><circle cx={ends[0][0]} cy={ends[0][1]} r="3.5" /><circle cx={ends[1][0]} cy={ends[1][1]} r="3.5" /></g>; })}
        </g>)}
        {leads.map((l) => <path key={l.key} className="im-lead" data-state={l.state} d={l.path} />)}
      </svg>
      {boards.map((b, n) => { const d = devices[n]; return <section key={b.key} aria-label={`Inside ${d.name}`} style={{ "--im": d.colour }}>
        <h3 className="im-name" style={{ top: b.top }}><i className="dk-chip" style={{ background: d.colour }} aria-hidden="true">{d.letter}</i>{d.name}</h3>
        {d.modules.map((m) => { const p = of.get(`${b.key}/${m.id}`); const r = b.at[m.id]; if (!p || !r) return null; const used = p.fate === "used"; const wants = asks.get(`${b.key}/${m.id}`) ?? [];
          return <div key={m.id} className="im-part" data-hub={m.id !== b.hub ? undefined : signOf(m.gives) === "chip" ? "board" : "middle"} data-fate={p.fate} data-gives={giving.has(`${b.key}/${m.id}`) || undefined} data-chosen={chosen === p.key || undefined} data-mark={marks?.[m.id]} data-shut={m.stays ? "" : undefined} style={{ left: r.x, top: r.y, width: r.w, height: r.h }}>
            <button type="button" className="im-pick" aria-pressed={chosen === p.key} title={m.function} onClick={() => onPick(p.key)}>
              <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true"><path d={SIGNS[signOf(m.gives)]} /></svg><span>{p.name}{p.fate !== "unsaid" && !used && <small>{FATES[p.fate]}</small>}{marks?.[m.id] && <small>{marks[m.id] === "fault" ? "at fault" : marks[m.id]}</small>}{m.stays && <small>not to be taken off</small>}</span></button>
            {onTake && !m.stays && <button type="button" className="im-take" aria-label={used ? `Put the ${p.name} back` : `Take the ${p.name}`} title={used ? "Put it back" : "Take this"} onClick={() => onTake(p, !used)}><Icon name={used ? "tick" : "plus"} size={14} /></button>}
            {m.id === b.hub && r.h - wants.length * 19 > 120 && <p>{m.function}</p>}
            {wants.length > 0 && <ul>{wants.map((w) => <li key={w.key}><button type="button" data-state={w.state} onClick={() => onJoin(w.key)} title={w.title}><i aria-hidden="true" /><span>{asking(w, giverOf(w))}</span></button></li>)}</ul>}</div>; })}
      </section>; })}
    </div>
  );
}
