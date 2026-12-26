import { useState } from "react";
import { Do } from "./AtAGlance.jsx";
import { keyOf, runsOf } from "./circuit.js";
import { Icon } from "./icons.jsx";

const volt = (n) => (n.kind === "ground" ? "0 V" : n.volts != null && !/\dV|V\d/.test(n.name) ? `${n.volts_from ? "about " : ""}${n.volts} V` : "");
const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;
const KIND = { power: "Power", ground: "Ground", signal: "Signal" };

function Net({ c, n, net, onPick }) {
  const at = c.nets.find((x) => x.net === net);
  return at ? <button type="button" className="ct-net" data-kind={at.kind} onClick={(e) => { e.stopPropagation(); onPick(keyOf(n, "net", net)); }}>{at.name}</button> : <span className="ct-off">not joined</span>;
}

/** The circuit under the work: how the power runs, then every component by what it does, or every wire by what it carries. */
export function CircuitDock({ circuits, chosen, onPick, shown = null, onShow }) {
  const [own, setOwn] = useState(0); const n = onShow ? shown : own; const setN = onShow ?? setOwn; // where a board is shown beside it, both are of the same one
  const [by, setBy] = useState("parts"); const [said, setSaid] = useState("");
  const c = circuits[n] ?? circuits[0]; const at = circuits.indexOf(c);
  if (c.failed) return <p className="ide-none">HS could not read {c.name}: {c.failed}</p>;
  const has = (...words) => words.join(" ").toLowerCase().includes(said.trim().toLowerCase());
  const parts = new Map(c.parts.map((p) => [p.ref, p]));
  const groups = c.blocks.map((b) => ({ ...b, rows: b.parts.map((r) => parts.get(r)).filter((p) => has(p.ref, p.value, p.what, p.does ?? "", p.says ?? "", b.name)) })).filter((b) => b.rows.length);
  const lit = (key) => chosen === key || undefined;
  return <div className="ct">
    <div className="ct-bar">{circuits.length > 1 && <select aria-label="Which circuit" value={at} onChange={(e) => setN(Number(e.target.value))}>{circuits.map((x, i) => <option key={x.name + i} value={i}>{x.name}</option>)}</select>}
      <span className="bd-ways" role="group" aria-label="Show"><button type="button" aria-pressed={by === "parts"} onClick={() => setBy("parts")}>Components</button><button type="button" aria-pressed={by === "nets"} onClick={() => setBy("nets")}>Wires</button></span>
      <input type="search" aria-label="Find in the circuit" placeholder="Find U1, 5 V, pump" value={said} onChange={(e) => setSaid(e.target.value)} /></div>
    {by === "parts" && !said && c.way.length > 0 && runsOf(c.way).map((line, i) => <p key={i} className="ct-way"><strong>{i ? "" : "Power"}</strong>{line.map((s, k) => <span key={k}>{k > 0 && <i aria-hidden="true">→</i>}{s.ref && <button type="button" onClick={() => onPick(keyOf(at, "part", s.ref))}>{s.ref}</button>}<Net c={c} n={at} net={s.net} onPick={onPick} /></span>)}</p>)}
    {by === "parts" ? <table className="ide-table is-plain"><thead><tr><th scope="col">Part</th><th scope="col">What it is</th><th scope="col">What it does here</th></tr></thead>{groups.map((b) => <tbody key={b.name}>
      <tr className="ct-block" data-on={lit(keyOf(at, "block", b.name))} onClick={() => onPick(keyOf(at, "block", b.name))}><td colSpan={3}><button type="button" onClick={(e) => { e.stopPropagation(); onPick(keyOf(at, "block", b.name)); }}>{b.name}</button><small> {b.parts.length}</small></td></tr>
      {b.rows.map((p) => { const key = keyOf(at, "part", p.ref); return <tr key={p.ref} data-on={lit(key)} onClick={() => onPick(key)}><td><button type="button" aria-pressed={chosen === key} onClick={(e) => { e.stopPropagation(); onPick(key); }}>{p.ref}</button></td><td>{p.value && p.value !== p.ref ? p.value : cap(p.what)}</td><td>{p.does ?? (p.says ? cap(p.says) : <span className="ct-off">The connections do not say</span>)}</td></tr>; })}</tbody>)}</table>
      : <table className="ide-table is-plain"><thead><tr><th scope="col">Wire</th><th scope="col">Carries</th><th scope="col">Between</th></tr></thead><tbody>{c.nets.filter((x) => has(x.name, x.says, KIND[x.kind], ...x.ends.map((e) => e.ref))).map((x) => { const key = keyOf(at, "net", x.net); return <tr key={x.net} data-on={lit(key)} onClick={() => onPick(key)}><td><Net c={c} n={at} net={x.net} onPick={onPick} /> {volt(x)}</td><td>{x.says}</td><td>{[...new Set(x.ends.map((e) => e.ref))].slice(0, 8).join(", ")}{new Set(x.ends.map((e) => e.ref)).size > 8 && " …"}</td></tr>; })}</tbody></table>}
    {by === "parts" && !groups.length && <p className="ide-none">Nothing in the circuit is called that.</p>}</div>;
}

/** Where every pin goes. */
export function Pins({ c, n, part, onPick }) {
  const others = (net) => [...new Set((c.nets.find((x) => x.net === net)?.ends ?? []).map((e) => e.ref).filter((r) => r !== part.ref))];
  const rows = part.pins.filter((p) => p.net); const free = part.pins.length - rows.length;
  return <section><h3>Its pins</h3><table className="ct-pins"><tbody>{rows.map((p) => { const to = others(p.net); return <tr key={p.pin}><th scope="row">{p.pin}{p.name && p.name !== p.pin && <small> {p.name}</small>}</th><td><Net c={c} n={n} net={p.net} onPick={onPick} /></td><td>{to.slice(0, 3).map((r) => <button key={r} type="button" className="bd-link" onClick={() => onPick(keyOf(n, "part", r))}>{r}</button>)}{to.length > 3 && <small>+{to.length - 3}</small>}</td></tr>; })}</tbody></table>
    {free > 0 && <p className="bd-quiet">{free} {free === 1 ? "pin is" : "pins are"} not used.</p>}</section>;
}

/** One component, wire or group of the circuit: what it does, then where everything goes. */
export function CircuitSheet({ at, onPick, onClose }) {
  const { circuit: c, n, kind, thing } = at;
  const head = kind === "part" ? [thing.value && thing.value !== thing.ref ? `${thing.ref}, ${thing.value}` : thing.ref, cap(thing.what)] : kind === "net" ? [thing.name, [KIND[thing.kind], volt(thing)].filter(Boolean).join(", ")] : [thing.name, `${thing.parts.length} components`];
  const ends = kind === "net" ? [...thing.ends.reduce((m, e) => m.set(e.ref, [...(m.get(e.ref) ?? []), e.name || e.pin]), new Map())] : [];
  const of = (r) => c.parts.find((p) => p.ref === r);
  return <div className="dk-sheet" data-testid="circuit-sheet"><header className="dk-sheet-head"><div><h2>{head[0]}</h2><p>{head[1]}</p></div><button type="button" className="wb-btn" aria-label="Close" onClick={onClose}><Icon name="close" size={14} /></button></header>
    <div className="dk-sheet-body">
      {kind === "part" ? <p className="ct-does">{thing.does ?? (thing.says ? cap(thing.says) : "The connections do not say what it is there for.")}</p> : kind === "net" && <p className="ct-does">{thing.says}.</p>}
      {kind === "part" && thing.says && thing.does && <p className="bd-quiet">{cap(thing.says)}</p>}
      <Do label="What you can do with it" items={[thing.sheet && ["file", "Data sheet", thing.sheet], kind === "part" && thing.number && ["cart", "Look it up at LCSC", `https://www.lcsc.com/search?q=${encodeURIComponent(thing.number)}`]]} />
      {kind === "part" && thing.pins.length > 0 && <Pins c={c} n={n} part={thing} onPick={onPick} />}
      {kind === "net" && <section><h3>Joins</h3><table className="ct-pins"><tbody>{ends.map(([ref, pins]) => <tr key={ref}><th scope="row"><button type="button" className="bd-link" onClick={() => onPick(keyOf(n, "part", ref))}>{ref}</button></th><td>{[...new Set(pins)].slice(0, 4).join(", ")}</td><td>{of(ref)?.value !== ref && of(ref)?.value}</td></tr>)}</tbody></table>{thing.volts_from && <p className="bd-quiet">{cap(thing.volts_from)}.</p>}</section>}
      {kind === "block" && <ul className="ct-list">{thing.parts.map(of).map((p) => <li key={p.ref}><button type="button" className="bd-link" onClick={() => onPick(keyOf(n, "part", p.ref))}>{p.ref}</button> {p.does ?? p.says ?? p.what}</li>)}</ul>}
      <p className="bd-quiet">Worked out from how the parts are connected, not measured.</p>
    </div></div>;
}
