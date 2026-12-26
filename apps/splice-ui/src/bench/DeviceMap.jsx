import { lazy, Suspense, useEffect, useState } from "react";
import { Do, Figures } from "./AtAGlance.jsx";
import { Bay } from "./Bay.jsx";
import { InTitle, useIde } from "./ide.jsx";
import { thingNames } from "./buildWords.js";
import { getDeviceMap, howFarIsMap, lookUpDevice } from "./buildsApi.js";
import { addressOf } from "./address.js";

const DeviceView = lazy(() => import("../stage/DeviceView.jsx"));
const KIND = { measured: "Measured", maker: "From the maker", teardown: "Seen in a teardown", reported: "Reported", inferred: "Reasoned, not shown" };
const ORDER = Object.keys(KIND);
const ALONE = { yes: "Works by itself", "with its own board": "Keep it with its board", "with a bought driver": "Needs a bought driver", no: "Not outside the device" };
const THEN = { works: "It still works", "works less well": "It works less well", stops: "It stops", "not known": "Nobody knows" };
const ASKS = { power: "Power", signal: "Signal", "its own board": "A board", firmware: "Program", cooling: "Cooling", antenna: "Antenna", mechanical: "Mounting", picture: "Picture", sound: "Sound", data: "Data", network: "Network", motion: "Movement" };
const list = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);
export const mapAddress = (id) => addressOf({ at: "map", id }, window.location.search);

/** "Starting from ...", where a thing HS has a map of leads to it. */
export function StartingFrom({ have, maps = [] }) {
  if (!have.length) return null;
  return <p className="bd-quiet">Starting from {thingNames(have).map((name, i) => <span key={i}>{i > 0 && "; "}{maps[i] ? <>{name} (<a href={mapAddress(maps[i])}>what is inside</a>)</> : name}</span>)}.</p>;
}

const short = (name) => name.replace(/\s*\[made by HS.*\]$/, "").replace(/\s*\(.*\)\s*$/, "");

/** Every device HS knows from the inside, each leading to its map. */
export function MapList({ maps, title = "Devices HS knows from the inside" }) {
  if (!maps?.length) return null;
  return <section className="bd-list bd-map-list" aria-labelledby="bd-maps-title"><h2 id="bd-maps-title">{title}</h2>
    <p className="bd-quiet">What is in them, what each part needs, and what they can become.</p>
    <ul>{maps.map((m) => <li key={m.id}><a href={mapAddress(m.id)}><strong>{short(m.name)}</strong><span>{m.gives.slice(0, 5).join(", ")}{m.gives.length > 5 && ` and ${m.gives.length - 5} more`}</span><small>{m.splices} things it can become{m.made_by && ". Made by HS, not checked by a person"}</small></a></li>)}</ul></section>;
}

/** A device HS knows nothing of the inside of: it can be looked up, on the owner's plan, and never begins by itself. */
export function HaveItLookedUp({ name, kind }) {
  const [at, setAt] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const ctrl = new AbortController();
    setAt(null); setError("");
    howFarIsMap(name, ctrl.signal).then((got) => { if (!ctrl.signal.aborted) setAt(got); }).catch(() => { /* an engine from before this cannot */ });
    return () => ctrl.abort();
  }, [name]);
  const going = Boolean(at?.going);
  useEffect(() => {
    if (!going) return undefined;
    const ctrl = new AbortController();
    const timer = setInterval(() => howFarIsMap(name, ctrl.signal).then((got) => { if (!ctrl.signal.aborted) setAt(got); }).catch(() => { /* asked again in a moment */ }), 5000);
    return () => { clearInterval(timer); ctrl.abort(); };
  }, [going, name]);
  if (!at) return null;
  if (at.made) return <p>HS looked it up: <a href={mapAddress(at.made.id)}>what is inside</a>. {at.made.made_by[0].toUpperCase()}{at.made.made_by.slice(1)}.</p>;
  if (at.going) return <p role="status">It is being looked up: {at.going.does}. Ten to forty minutes; you can leave this page.</p>;
  if (at.claude) return <p className="bd-quiet">HS could have it looked up, but not now: {at.claude}</p>;
  return <><p><button type="button" className="wb-btn" onClick={() => { setError(""); lookUpDevice(name, kind).then(setAt).catch((err) => setError(err.message)); }}>Have it looked up</button> <span className="bd-quiet">The maker's papers, teardowns and forums are read. Ten to forty minutes, on your own plan.</span></p>
    {(error || at.failed) && <p className="bd-error" role="alert">{error || at.failed}</p>}</>;
}

/** The form filled in from a map: the device alone, or one of the things it can become. */
export function seedOf(map, splice) {
  const thing = map.start ?? { name: short(map.name) };
  const name = `${thing.name[0].toLowerCase()}${thing.name.slice(1)}`;
  const its = /\d|^(Android|Wi-Fi)/.test(thing.name) ? thing.name : name;
  const out = splice ? splice.leave_out.map((id) => id.replace(/_/g, " ")) : [];
  return { map: map.id, have: [{ name: thing.name, condition: "", ...(thing.kind ? { kind: thing.kind } : {}) }],
    goal: splice ? `Make this out of my ${its}: ${splice.function}.${out.length ? ` It runs without its ${list(out)}.` : ""}` : "" };
}

/** What a claim rests on, in one line: the kinds of evidence, best first. Opened, each piece with its page. */
function Proof({ map, refs }) {
  const rows = refs.map((r) => map.evidence[r]).filter(Boolean).sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind));
  const kinds = ORDER.map((k) => [k, rows.filter((e) => e.kind === k).length]).filter(([, n]) => n).map(([k, n]) => `${KIND[k]}${n > 1 ? ` (${n})` : ""}`);
  return <details className="bd-proof"><summary>{kinds.join(", ")}</summary><ul>{rows.map((e, i) => <li key={i}><strong>{KIND[e.kind]}{e.model && e.model !== "general" ? `, ${e.model}` : ""}.</strong> {e.says} {e.url && <a href={e.url} target="_blank" rel="noreferrer noopener">Open the page</a>}</li>)}</ul></details>;
}

function Asked({ rows }) {
  return <dl className="bd-asks">{rows.map((n, i) => <div key={i}><dt>{ASKS[n.what] ?? n.what}</dt><dd>{n.by && <strong>{n.by[0].toUpperCase() + n.by.slice(1)}. </strong>}{n.say}</dd></div>)}</dl>;
}

function Tests({ rows }) {
  return <ul className="bd-map-tests">{rows.map((q, i) => <li key={i}><details><summary>{q.question}</summary><p>{q.cheapest_test}</p>
    <p className="bd-quiet">About {q.minutes} minutes{q.ntd ? `, NT$${q.ntd}` : ", nothing to buy"}. If yes: {q.if_yes} If no: {q.if_no}</p></details></li>)}</ul>;
}

function ModuleBody({ map, m }) {
  const without = map.without.filter((w) => w.remove.includes(m.id));
  const tests = map.open.filter((q) => q.matters_for.includes(m.id));
  const name = (id) => map.modules.find((x) => x.id === id)?.name ?? id;
  return (
      <div className="bd-module-body">
        <p>{m.say}</p>
        <h3>What it needs</h3>{m.needs.length ? <Asked rows={m.needs} /> : <p className="bd-quiet">Nothing is noted.</p>}
        {m.offers?.length > 0 && <><h3>What it gives to another device</h3><Asked rows={m.offers} /></>}
        <h3>The device without it</h3>
        {without.length ? <ul className="bd-without">{without.map((w, i) => <li key={i} data-then={w.then}><strong>{THEN[w.then]}{w.remove.length > 1 ? `, with ${list(w.remove.filter((r) => r !== m.id).map(name))} gone too` : ""}.</strong> {w.say} <small>{w.models.join(", ")}</small><Proof map={map} refs={w.evidence} /></li>)}</ul>
          : <p className="bd-quiet">The map does not say.</p>}
        <h3>How it comes out</h3><p>{m.how_out}{m.size_mm && ` About ${m.size_mm.join(" x ")} mm.`}</p>
        {tests.length > 0 && <><h3>Find out first</h3><Tests rows={tests} /></>}
        <Proof map={map} refs={m.evidence} />
      </div>
  );
}

function Module({ map, m }) {
  return <details className="bd-module" data-testid={`module-${m.id}`}><summary><strong>{m.name}</strong><span>{m.function}</span><em data-alone={m.alone}>{ALONE[m.alone]}</em></summary><ModuleBody map={map} m={m} /></details>;
}

function SpliceBody({ map, s, name, onStart }) {
  return <div className="bd-module-body"><dl className="bd-asks">{[["Keep", list(s.keep.map(name))], ["Leave out", list(s.leave_out.map(name))], ["Power", s.supply], ["Control", s.control], ["Limits", s.limits], ["Done by", s.done_before]].filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          {onStart && <div><button type="button" className="wb-btn" onClick={() => onStart(seedOf(map, s))}>Start from this</button></div>}
          <Proof map={map} refs={s.evidence} /></div>;
}

const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;
/** The device on the workbench: itself in the middle, its parts and what it can become in the dock, what is chosen beside it. */
function MapBay({ map, name, onStart }) {
  const [chosen, setChosen] = useState(null);
  const [dock, setDock] = useState("parts");
  const part = map.modules.find((m) => m.id === chosen); const splice = map.splices.find((x) => x.function === chosen);
  const row = (key, cells) => <tr key={key} data-on={chosen === key || undefined} onClick={() => setChosen(key)}>{cells.map((c, i) => <td key={i}>{i ? c : <button type="button" aria-pressed={chosen === key} onClick={(e) => { e.stopPropagation(); setChosen(key); }}>{c}</button>}</td>)}</tr>;
  const short = (n) => n.split(":")[0].split(",")[0]; // the whole name stands beside it once it is chosen
  const table = (heads, rows) => <table className="ide-table is-plain"><thead><tr>{heads.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead><tbody>{rows}</tbody></table>;
  const bodies = {
    parts: table(["Part", "What it does", "By itself", "Needs"], map.modules.map((m) => row(m.id, [short(m.name), m.function, ALONE[m.alone], [...new Set(m.needs.map((n) => ASKS[n.what] ?? n.what))].join(", ")]))),
    becomes: table(["What it can become", "Keeps", "Effort", "Done before"], map.splices.map((x) => row(x.function, [cap(x.function), list(x.keep.map(name).map(short)), x.effort, x.done_before ? "Yes" : "Nobody found who did it"]))),
    never: <ul className="bd-never ide-pad">{map.hazards.map((h, i) => <li key={i}><strong>{h.rule}</strong> {h.say}</li>)}</ul>,
    open: <div className="ide-pad">{map.open.length ? <Tests rows={[...map.open].sort((a, b) => a.ntd - b.ntd || a.minutes - b.minutes)} /> : <p className="bd-quiet">Nothing is noted.</p>}</div>,
  };
  return <Bay className="bd-page" data-testid="device-map" sideName="What is chosen"
    work={<Suspense fallback={<p className="ide-none">Opening the device…</p>}><DeviceView map={map} chosen={part ? chosen : null} onPick={setChosen} /></Suspense>}
    dock={{ tabs: [["parts", "Parts", map.modules.length], ["becomes", "Can become", map.splices.length], ["never", "Never do", map.hazards.length], ["open", "Not known", map.open.length]], at: dock, onPick: setDock, body: bodies[dock] }}
    side={part ? <><h2 className="ide-head">{part.name}<button type="button" className="ide-icon" aria-label="Close" onClick={() => setChosen(null)}>×</button></h2><div className="bd-side-body"><p>{part.function}</p><p><em className="ide-alone" data-alone={part.alone}>{ALONE[part.alone]}</em></p><ModuleBody map={map} m={part} /></div></>
      : splice ? <><h2 className="ide-head">{cap(splice.function)}<button type="button" className="ide-icon" aria-label="Close" onClick={() => setChosen(null)}>×</button></h2><div className="bd-side-body"><SpliceBody map={map} s={splice} name={(m) => short(name(m))} onStart={onStart} /></div></>
      : <><h2 className="ide-head">About it</h2><div className="bd-side-body"><Figures rows={[["Parts", String(map.modules.length), "", () => setDock("parts")], ["Work by themselves", String(map.modules.filter((m) => m.alone === "yes").length), "", () => setDock("parts")], ["Never do", String(map.hazards.length), "", () => setDock("never")], map.open.length > 0 && ["Not known", String(map.open.length), "open", () => setDock("open")]]} />
        {map.splices.length > 0 && <section><h3>Make of it</h3><Do label="Make of it" items={map.splices.map((x) => ["cube", cap(x.function), () => { setDock("becomes"); setChosen(x.function); }])} /></section>}{map.made_by && <p className="bd-wrong"><strong>{cap(map.made_by)}.</strong> A Claude read about it and HS opened the pages again. Check what your design rests on.</p>}<details className="ide-about"><summary>Which models</summary><p>{map.covers}</p><p className="bd-quiet">Seen on {list(map.examined.map((e) => e.model))}. Yours may differ, and HS has tried none of this itself.</p></details></div></>} />;
}

/** One device from the inside: its modules, what each needs, what happens without it, and what nobody has shown. */
export function DeviceMap({ id, onStart }) {
  const { wide } = useIde();
  const [state, setState] = useState({ map: null, error: "" });
  useEffect(() => {
    const ctrl = new AbortController();
    setState({ map: null, error: "" });
    getDeviceMap(id, ctrl.signal).then((map) => setState({ map, error: "" })).catch((err) => { if (!ctrl.signal.aborted) setState({ map: null, error: err.message }); });
    return () => ctrl.abort();
  }, [id]);
  const { map, error } = state;
  if (!map) return <div className="bd-page bd-one">{error ? <p className="bd-error" role="alert">{error}</p> : <p className="bd-quiet" role="status">Opening…</p>}</div>;
  const name = (m) => map.modules.find((x) => x.id === m)?.name ?? m;
  if (wide) return <><InTitle><h1>{map.name.replace(/\s*\[made by HS.*\]$/, "")}</h1>{onStart && <button type="button" className="ide-begin" onClick={() => onStart(seedOf(map))}>Start from this</button>}</InTitle><MapBay map={map} name={name} onStart={onStart} /></>;
  return (
    <div className="bd-page bd-map" data-testid="device-map">
      <header className="bd-plain-head"><h1>{map.name.replace(/\s*\[made by HS.*\]$/, "")}</h1>{map.made_by && <p className="bd-wrong"><strong>{map.made_by[0].toUpperCase()}{map.made_by.slice(1)}.</strong> A Claude read about it and HS opened the pages again. Check what your design rests on.</p>}<p>{map.covers}</p>
        <p className="bd-quiet">Seen on {list(map.examined.map((e) => e.model))}. Yours may differ, and HS has tried none of this itself.</p>
        {onStart && <button type="button" className="wb-btn is-primary" onClick={() => onStart(seedOf(map))}>Start from this</button>}</header>
      <section><h2>What is inside</h2>{map.modules.map((m) => <Module key={m.id} map={map} m={m} />)}</section>
      <section><h2>What it can become</h2>{map.splices.map((s) => <details className="bd-module" key={s.function}>
        <summary><strong>{s.function[0].toUpperCase() + s.function.slice(1)}</strong><span>{s.effort}</span><em>{s.done_before ? "Done before" : "Nobody found who did it"}</em></summary>
        <SpliceBody map={map} s={s} name={name} onStart={onStart} /></details>)}</section>
      <section><h2>What is never done</h2><ul className="bd-never">{map.hazards.map((h, i) => <li key={i}><strong>{h.rule}</strong> {h.say}</li>)}</ul></section>
      <section><h2>What nobody knows yet</h2>{map.open.length ? <Tests rows={[...map.open].sort((a, b) => a.ntd - b.ntd || a.minutes - b.minutes)} /> : <p className="bd-quiet">Nothing is noted.</p>}</section>
    </div>
  );
}
