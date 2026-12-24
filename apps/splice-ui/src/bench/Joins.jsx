import { Icon } from "./icons.jsx";

const SAYS = { fits: "It fits", refused: "Refused: it would destroy something", missing: "Something is missing between them", not_known: "Nobody knows yet" };

/** The old devices this design starts from. */
export function Have({ model, onPick, chip: Chip }) {
  if (!model.devices.length) return <p>No old device is named for this project.</p>;
  return <ul className="dk-rows">{model.devices.map((d) => { const n = model.parts.filter((p) => p.device === d.key).length;
    return <li key={d.key}><button type="button" onClick={() => onPick(d.key)}><Chip device={d} /><span><strong>{d.name}</strong><small>{d.map ? "HS has a map of it" : "No map: measure before you use it"}. {n ? `${n} ${n === 1 ? "part" : "parts"} in this design.` : "No part taken yet."}</small></span><Icon name="chevron" size={14} /></button></li>; })}</ul>;
}

/** What is joined to what, whether it fits, and what is missing. */
export function Joins({ joins }) {
  if (!joins.length) return <p>Nobody has written down what is joined to what in this design, so HS cannot say whether the joins fit.</p>;
  return <ul className="dk-joins">{joins.map((j, i) => <li key={i} data-state={j.state}><strong>{j.a} <span aria-hidden="true">→</span> {j.b}</strong><em>{SAYS[j.state] ?? SAYS.not_known}</em><p>{j.says}</p>{j.missing && <p>Put between them: {j.missing}</p>}</li>)}</ul>;
}
