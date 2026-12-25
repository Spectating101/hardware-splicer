import { useState } from "react";
import { Icon } from "./icons.jsx";
import { BuyInstead } from "./Reading.jsx";
import { shortName } from "./splice.js";

const SAYS = { reckoned: "Holds by the design's own figures", fits: "It fits", refused: "Refused", not_known: "Not known", missing: "Something is missing", open: "Still needed", drawn: "The design has it so. Nobody has measured it" };
const ASKS = { power: "power", signal: "a signal", cooling: "cooling" };
/** "Main board needs power, battery connector". */
const asks = (n) => `${n.part} needs ${ASKS[n.what] ?? n.what}${n.by ? `, ${n.by}` : ""}`;
const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;
const THEN = { works: "works", "works less well": "works less well", stops: "stops", "not known": "nobody knows" };

/** The old devices this design starts from. */
export function Have({ model, onPick, chip: Chip }) {
  if (!model.devices.length) return <p>No old device is named for this project.</p>;
  return <ul className="dk-rows">{model.devices.map((d) => { const n = model.parts.filter((p) => p.device === d.key && !p.inside && p.fate !== "unsaid").length;
    return <li key={d.key}><button type="button" onClick={() => onPick(d.key)}><Chip device={d} /><span><strong>{d.name}</strong><small>{d.map ? "HS has a map of it" : "No map: measure before you use it"}. {n ? `This design says what becomes of ${n} of its parts.` : "Nothing is said of its parts yet."}</small></span><Icon name="chevron" size={14} /></button></li>; })}</ul>;
}

/** Every join as one row: what a part still needs, what feeds it, and what a device does without what came out of it. */
export function joinRows(found, parts = []) {
  if (!found) return [];
  // a design names its lines by their numbers ("LEAD-1 identity contact"); a person reads what the thing is
  const plain = (text = "") => { const first = parts.some((x) => x.number && x.number === text) ? text : text.split(" ")[0]; const p = parts.find((x) => x.number && x.number === first); return p ? `${shortName(p.name)}${text.slice(first.length)}` : text; };
  const joined = new Map((found.joins ?? []).filter((j) => j.need).map((j) => [j.need, j]));
  return [
    ...(found.needs ?? []).map((n) => { const j = joined.get(n.key); return { key: `n:${n.key}`, need: n, join: j ?? null, state: j ? j.state : "open", title: j ? `${shortName(j.a)} → ${n.part}${n.by ? `, ${n.by}` : ""}` : asks(n), on: [n.device, n.part, j?.a] }; }),
    ...(found.without ?? []).map((w) => { const own = w.models.some((m) => m.length > 4 && w.device.toLowerCase().includes(m.toLowerCase().replace(/^xiaomi /, "").replace(/ \(.*/, "")));
      return { key: `w:${w.device}`, without: w, own, state: w.then === "stops" ? "refused" : w.then === "works" && own ? "fits" : "not_known", title: `${w.device} without ${w.names.map((n) => n.split(/ with | \(/)[0].toLowerCase()).join(", ")}`, on: [w.device, ...w.names] }; }),
    ...(found.joins ?? []).filter((j) => !j.need).map((j, i) => ({ key: `j:${i}`, join: { ...j, a: plain(j.a), b: plain(j.b) }, lines: j.lines, state: j.state === "not_known" && j.claimed === "fits" ? "drawn" : j.state ?? "not_known", // the design says so, and HS has nothing to hold it against
      title: `${plain(j.a)} → ${plain(j.b)}`, on: [plain(j.a), plain(j.b)] })),
  ];
}

/** What tells one row from another that reads the same: whose part it is, or what is passed on. */
const under = (r) => r.carries ?? r.need?.device ?? r.join?.short ?? null;

export function JoinList({ rows, chosen, onPick }) {
  const groups = [["Refused", ["refused"]], ["Still needed", ["open", "missing"]], ["In the design, not measured", ["drawn"]], ["Not known", ["not_known"]], ["Holds by its figures, not measured", ["reckoned"]], ["Fits", ["fits"]]];
  return <section className="dk-list" aria-label="Joins"><h2 className="dk-list-head">What is joined to what</h2><div className="dk-list-body">
    {!rows.length && <p className="dk-none">No join is written down for this design.</p>}
    {groups.map(([name, states]) => { const mine = rows.filter((r) => states.includes(r.state)); return mine.length > 0 && <div key={name} className="dk-group"><h3 className="dk-group-head"><strong>{name}</strong><small>{mine.length}</small></h3>
      <ul>{mine.map((r) => <li key={r.key}><button type="button" data-drawn="" className="dk-join" data-state={r.state} aria-pressed={chosen === r.key} onClick={() => onPick(r.key)}><i className="dk-mark" aria-hidden="true">{r.state === "reckoned" ? "≈" : r.state === "fits" ? <Icon name="tick" size={12} /> : r.state === "refused" ? "!" : r.state === "not_known" ? "?" : ""}</i><span>{r.title}{under(r) && <small>{under(r)}</small>}</span></button></li>)}</ul></div>; })}</div></section>;
}

/** The two ends and what stands between them. */
function Ends({ from, to, state, missing, names = ["Gives", "Needs"] }) {
  return <div className="dk-ends" data-state={state}><div><small>{names[0]}</small><strong>{from}</strong></div><p>{state === "reckoned" ? "holds by the design's figures; nothing is measured" : state === "fits" ? "fits" : state === "refused" ? "does not go" : state === "drawn" ? "in the design; nobody has measured it" : "not known"}{missing && <em>missing: {missing}</em>}</p><div><small>{names[1]}</small><strong>{to}</strong></div></div>;
}

/** HS's own sum of a supply at full load: what arrives, what is taken on the way, what of it nobody has measured, and the setting with more room. */
function LoadSum({ f }) {
  return <section><h3>HS&apos;s own sum at {f.at_a} A</h3>
    <dl className="dk-facts"><div><dt>Arrives</dt><dd>{f.least_v} to {f.most_v} V, set to {f.set_v} V</dd></div><div><dt>Allowed</dt><dd>{f.asked_v[0]} to {f.asked_v[1]} V</dd></div>{f.wanted && <div><dt>You asked</dt><dd>{f.wanted.v} V up to {f.wanted.a} A</dd></div>}<div><dt>Room left</dt><dd>{f.margin_v} V. It holds while the way costs less than {f.holds_up_to_mohm} thousandths of an ohm; reckoned with {f.mohm}</dd></div></dl>
    <table className="wb-table"><thead><tr><th scope="col">On the way</th><th scope="col" className="num">0.001 ohm</th></tr></thead><tbody>{f.way.map((w, i) => <tr key={i}><th scope="row">{w.part}{w.basis && <small>{w.basis}</small>}</th><td className="num">{w.mohm}</td></tr>)}</tbody></table>
    <details className="bd-fold"><summary>Assumed, not measured <span className="bd-n">{f.assumed.length}</span></summary><ul>{[...f.assumed, ...f.left_out].map((a) => <li key={a}>{a}</li>)}</ul></details>
    {f.better && <p><strong>Set to {f.better.set_v} V it has more room:</strong> {f.better.least_v} to {f.better.most_v} V would arrive.</p>}</section>;
}

/** One join: whether it holds and why; for a need, everything here that could feed it. What would destroy a part cannot be joined. */
export function JoinSheet({ row, onClose, onJoin, onPart, onAdd, busy, error }) {
  const [open, setOpen] = useState(null);
  const n = row.need;
  const w = row.without;
  return (
    <div className="dk-sheet" data-testid="join-sheet">
      <header className="dk-sheet-head"><div><h2>{n ? asks(n) : row.title}</h2><p>{n ? `${n.device}${row.join ? `. ${SAYS[row.state]}` : ""}` : SAYS[row.state]}</p></div><button type="button" className="wb-btn" aria-label="Close" onClick={onClose}><Icon name="close" size={14} /></button></header>
      <div className="dk-sheet-body">
        {w && <><p><strong>{row.own || w.then !== "works" ? w.then === "not known" ? "What it does without that nobody knows." : `It ${THEN[w.then] ?? w.then}.` : "It works on others; nobody has shown it on yours."}</strong> {w.why}</p>{w.models.length > 0 && <p className="bd-quiet">Seen on {w.models.join(", ")}.</p>}</>}
        {row.drawn && <><Ends from={row.on[0]} to={row.on[1]} state="drawn" names={row.flows ? undefined : ["One end", "Other end"]} /><dl className="dk-facts"><div><dt>Passes on</dt><dd>{row.carries}</dd></div>{row.way.length > 0 && <div><dt>By way of</dt><dd>{row.way.join(", ")}</dd></div>}</dl></>}
        {n && !row.join && <p>{n.say}</p>}
        {row.join && <Ends from={shortName(row.join.a, 60)} to={n ? `${n.part}${n.by ? `, ${n.by}` : ""}` : row.join.b} state={row.state} missing={row.join.missing?.name ?? (typeof row.join.missing === "string" ? row.join.missing : null)} />}
        {row.join?.figures?.least_v != null && <LoadSum f={row.join.figures} />}
        {row.join?.fails && <section className={row.join.fails.answered ? undefined : "bd-wrong"}><h3>What happens when it breaks?</h3><p>{row.join.fails.from} gives {row.join.fails.gives_v} V, and {n?.part ?? "the part"} stands {row.join.fails.stands_v} V. {row.join.fails.answered ? `${row.join.fails.by_name} stops it at ${row.join.fails.stops_at_v} V. ` : ""}{row.join.fails.why}</p>{row.join.fails.how && <p>{row.join.fails.how}</p>}</section>}
        {row.join?.figures?.ohm != null && <dl className="dk-facts"><div><dt>Resistor</dt><dd>{row.join.figures.ohm.toLocaleString("en-US")} ohm</dd></div><div><dt>Allowed</dt><dd>{row.join.figures.asked_ohm.map((x) => x.toLocaleString("en-US")).join(" to ")} ohm</dd></div></dl>}
        {row.join?.claimed === "fits" && row.state !== "drawn" && <p>The design says that it fits. HS has nothing to hold that against.</p>}
        {row.join?.says && <p>{cap(row.join.says.replace(/\.$/, ""))}.</p>}
        {row.join?.from && !n && <p className="bd-quiet">It stands in: {row.join.from}.</p>}
        {row.join && n && <details className="bd-fold"><summary>What it needs, from the map</summary><p>{n.say}</p></details>}
        {row.join && n && row.join.by !== "design" && <button type="button" className="wb-btn" disabled={busy} onClick={onPart}>Take this join apart</button>}
        {n && !row.join && (n.what !== "power" ? <p className="bd-quiet">HS has no list of what could serve this. It stays open until somebody says how it is met.</p> : <section><h3>What could feed it</h3>
          {!n.sources.length && <p>Nothing you have here gives a supply.</p>}
          <ul className="dk-feeds">{n.sources.map((s) => <li key={s.name} data-state={s.state}>
            <button type="button" aria-expanded={open === s.name} onClick={() => setOpen((o) => (o === s.name ? null : s.name))}><strong>{s.name}</strong><em>{cap(s.verdict)}</em></button>
            {(open === s.name || s.state === "refused" && n.sources.length === 1) && <div><p>{cap(s.why)}.</p>
              {s.state === "refused" ? s.missing ? <><p>Put between them: <strong>{s.missing.name}</strong></p><button type="button" className="wb-btn is-primary" disabled={busy} onClick={() => onAdd(s.missing)}>Add it</button></> : <p>No single piece mends this.</p>
                : <button type="button" className="wb-btn is-primary" disabled={busy} onClick={() => onJoin(s)}>{s.state === "fits" ? "Join them" : "Join them, not known yet"}</button>}</div>}</li>)}</ul></section>)}
        {error && <p className="bd-error" role="alert">{error}</p>}
        <p className="bd-quiet">{row.drawn ? "From the design's own 3D model." : row.state === "drawn" ? "The design's own word." : "From the maps and the figures named."} Nothing here was measured.</p>
      </div>
    </div>
  );
}

/** Before anything is drawn: what is known already. Whether it can be bought finished, then each used part with what it needs, and the nearest thing at hand with its verdict. */
export function KnownSoFar({ goal, rows, onPick, bought }) {
  const needs = rows.filter((r) => r.need);
  return <div className="bd-drawn"><div className="dk-known">{bought?.answer ? <BuyInstead answer={bought} /> : <p className="bd-goal">{goal}</p>}
    {needs.length === 0 ? <p className="bd-quiet">Nothing is drawn yet. What is made shows up here, piece by piece.</p> : <>
      <h2>Known so far</h2>
      <ul>{needs.map((r) => { const n = r.need; const near = r.join ? null : n.sources?.find((s) => s.missing) ?? n.sources?.[0]; return <li key={r.key}><button type="button" onClick={() => onPick(r.key)}>
        <strong>{asks(n)}</strong>
        {r.join ? <Ends from={r.join.a} to={n.part} state={r.state} missing={r.join.missing?.name} /> : near ? <Ends from={near.name} to={`${n.part}, ${n.by ?? n.what}`} state={near.state} missing={near.missing?.name} /> : <span>Still open.</span>}</button></li>; })}</ul>
      <p className="bd-quiet">Nothing is drawn yet. What is made shows up here, piece by piece.</p></>}</div></div>;
}

/** What the step says before a join is chosen. */
export function Joins({ found, rows }) {
  const n = (s) => rows.filter((r) => r.state === s).length;
  if (!rows.length) return <p>{found?.unsaid?.length ? `Nobody has said which parts of ${found.unsaid.join(" and ")} this design uses, so HS cannot say what they need. Take a part in step 1.` : "Nobody has written down what is joined to what, so HS cannot say whether it fits."}</p>;
  return <><p className="bd-says">{[n("refused") && `${n("refused")} refused`, n("open") && `${n("open")} still needed`, n("drawn") && `${n("drawn")} in the design, not measured`, n("not_known") && `${n("not_known")} not known`, n("reckoned") && `${n("reckoned")} hold by the figures`, n("fits") && `${n("fits")} fit`].filter(Boolean).join(", ").replace(/^./, (c) => c.toUpperCase())}.</p>
    <p>Choose one on the left: it lights up in the model. HS refuses a join that would destroy something and offers the missing piece.</p>{found?.unsaid?.length > 0 && <p className="bd-quiet">Nothing is said yet of the parts of {found.unsaid.join(" and ")}.</p>}</>;
}
