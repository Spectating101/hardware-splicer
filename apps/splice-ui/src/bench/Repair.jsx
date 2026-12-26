import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./repair.css";
import { BoardSide } from "./BoardSide.jsx";
import { useBoards } from "./BoardStage.jsx";
import { RepairShape } from "./RepairShape.jsx";
import { HaveItLookedUp, mapAddress } from "./DeviceMap.jsx";
import { getDeviceMap } from "./buildsApi.js";
import { Icon } from "./icons.jsx";
import { Bay } from "./Bay.jsx";
import { InTitle, Tabs, useIde } from "./ide.jsx";
import { addFile, addPicture, answerStep, begin, boardsOf, changeWords, checkBoard, contactsOf, costOf, dropPicture, dropRepair, getRepair, isPicture, listRepairs, lookAt, pictureUrl, sayOf, sayStrange, sayWhen, stopLooking, takeBack } from "./repairApi.js";

const DeviceView = lazy(() => import("../stage/DeviceView.jsx"));
const TAKES = "image/jpeg,image/png,image/webp,.kicad_sch,.kicad_pcb,.net,.ino,.c,.cpp,.h,.py,.st,.txt,.md,.csv";
const LOOK_MS = 2000;
const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;
const low = (t = "") => (/^[A-Z][a-z]/.test(t) ? `${t[0].toLowerCase()}${t.slice(1)}` : t);
const list = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);
const span = (pair, unit) => (pair[0] === pair[1] ? `${pair[0]} ${unit}` : `${pair[0]} to ${pair[1]} ${unit}`);

// ------------------------------------------------------------------------------------------------------------------ the start

const goes = (one, pictures, words) => `${pictures ? `Your photograph${pictures === 1 ? "" : "s"}${words ? " and your words go" : pictures === 1 ? " goes" : " go"}` : words ? "Your words go" : "What HS knows of it goes"} to ${one.label} on ${one.goes_to}'s computers, and to nobody else.${pictures ? ` Place and time are taken out of the photograph${pictures === 1 ? "" : "s"} first.` : ""}`;

/** Who can see it, each with what is left of its allowance or why it cannot. */
function Who({ lookers, who, setWho }) {
  return <fieldset className="rp-who"><legend>Who may see it</legend>
    <div>{lookers.map((l) => <label key={l.id} data-off={!l.ready || undefined}><input type="radio" name="looker" checked={who === l.id} disabled={!l.ready} onChange={() => setWho(l.id)} /><span>{l.label}<small>{l.ready ? l.left ?? l.pays : l.why}</small></span></label>)}</div></fieldset>;
}

function Shots({ files, onDrop }) {
  const urls = useMemo(() => files.map((f) => (isPicture(f) ? URL.createObjectURL(f) : null)), [files]);
  useEffect(() => () => urls.forEach((u) => u && URL.revokeObjectURL(u)), [urls]);
  if (!files.length) return null;
  return <ul className="rp-shots" aria-label="What you added">{files.map((f, i) => <li key={`${f.name} ${i}`}>{urls[i] ? <img src={urls[i]} alt={f.name} /> : <span><Icon name="file" size={18} />{f.name}</span>}
    <button type="button" aria-label={`Take ${f.name} out`} onClick={() => onDrop(i)}><Icon name="close" size={12} /></button></li>)}</ul>;
}

const Want = ({ want, busy, onWant }) => <div className="rp-want" role="group" aria-label="What you want">{[["repair", "It does not work"], ["understand", "I want to understand it"]].map(([k, say]) => <button key={k} type="button" aria-pressed={want === k} disabled={busy} onClick={() => want !== k && onWant(k)}>{say}</button>)}</div>;
const ASKS = { repair: ["What does it not do any more?", "It switches on and the head moves, but it takes no paper. It began after a paper jam."], understand: ["What do you want to know?", "Where does the picture come from?"] };
const OF_A_BOARD = "It has power, but no light comes on."; // a board out of a file is nobody's printer

/** The way in for a thing one has: it does not work, or one wants to know how it works. One thing about it is enough to begin; HS asks for the rest on its page, where one sees what it knows already. Nothing is sent to anybody from here. */
export function RepairStart({ seed, onStarted }) {
  const [want, setWant] = useState(seed?.want ?? "repair");
  const [words, setWords] = useState(seed?.words ?? "");
  const [name, setName] = useState(seed?.name ?? "");
  const [files, setFiles] = useState([]);
  const said = seed?.said && words === seed.words ? seed.said : null; // chosen with the trouble one began from; other words are read anew
  const kind = seed?.kind && (name === seed.name || said) ? seed.kind : "";
  const [doing, setDoing] = useState("");
  const [error, setError] = useState("");
  const [over, setOver] = useState(false);
  const take = (more) => setFiles((f) => [...f, ...more].slice(0, 18));
  async function go(e) {
    e.preventDefault();
    if (doing) return;
    setError(""); setDoing("Begins");
    try {
      const got = await begin({ want, words, name, kind, said: want === "repair" ? said : null, files }, setDoing);
      onStarted(got.id, got.failed);
    } catch (err) { setError(err.message); setDoing(""); }
  }
  const ready = files.length > 0 || Boolean(name.trim() || words.trim());
  return (
    <form className="bd-page rp rp-start" data-testid="repair-start" onSubmit={go} data-over={over || undefined} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); take([...e.dataTransfer.files]); }}>
      <header><InTitle><h1>{want === "repair" ? "What does not work?" : "What do you want to understand?"}</h1></InTitle><Want want={want} busy={Boolean(doing)} onWant={setWant} /></header>
      <div className="rp-ask">
        <label htmlFor="rp-name">What is it? The name and number on it, if there is one</label>
        <input id="rp-name" autoFocus={!seed?.words} value={name} maxLength={120} disabled={Boolean(doing)} onChange={(e) => setName(e.target.value)} placeholder="Epson L3110 printer" />
        <label htmlFor="rp-words">{ASKS[want][0]}</label>
        <textarea id="rp-words" rows={3} value={words} maxLength={6000} disabled={Boolean(doing)} onChange={(e) => setWords(e.target.value)} placeholder={ASKS[want][1]} />
      </div>
      <div className="rp-add">
        <Shots files={files} onDrop={(i) => setFiles((f) => f.filter((_, n) => n !== i))} />
        <div><label className="wb-btn rp-file"><Icon name="plus" size={14} />Add photographs or files<input type="file" multiple accept={TAKES} disabled={Boolean(doing)} onChange={(e) => { take([...e.target.files]); e.target.value = ""; }} /></label>
          <label className="wb-btn rp-file rp-camera">Take a photograph<input type="file" accept="image/jpeg,image/png" capture="environment" disabled={Boolean(doing)} onChange={(e) => { take([...e.target.files]); e.target.value = ""; }} /></label></div>
        <p>Its label, its plugs, any side. Do not open anything that plugs into the wall.</p>
      </div>
      {error && <p className="bd-error" role="alert">{error}</p>}
      <div className="rp-go"><button type="submit" className="wb-btn is-primary" disabled={Boolean(doing) || !ready}>{doing || "Begin"}</button>
        <span className="bd-quiet">{ready ? "Everything stays on this computer." : "One of these is enough to begin."}</span></div>
    </form>
  );
}

// ---------------------------------------------------------------------------------------------------------------- one repair

/** What should be there, and who says so. A figure seen on another model is never given as the person's own. */
function Should({ step, id }) {
  const s = step.should;
  const pair = s?.v ?? s?.ohm;
  if (!["volts", "ohms"].includes(step.do)) return null;
  if (!pair) return <p className="rp-should">HS has no published figure for this place. Anything or nothing is what counts.</p>;
  const from = (s.from ?? []).filter((f) => f.who);
  const own = from[0];
  return <div className="rp-should"><p><strong>{s.own ? "It should show" : "On other models it shows"} {span(pair, s.v ? "V" : "ohm")}.</strong> {s.own ? "" : "Nobody published the figure for yours."}</p>
    {own && <details><summary>Who says so</summary><ul>{from.slice(0, 5).map((f, i) => <li key={i}>{cap(f.who)}{f.model && f.model !== "yours" ? `, ${f.model}` : ""}{f.picture ? <> (<img src={pictureUrl(id, f.picture, { side: 200 })} alt="The label" />)</> : ""} {f.url && <a href={f.url} target="_blank" rel="noreferrer noopener">Open the page</a>}</li>)}</ul></details>}</div>;
}

const PLUGS = { on: "Switched on", off: "Switched off" };

function Step({ step, id, inside, busy, onAnswer }) {
  const [value, setValue] = useState("");
  const field = useRef(null);
  useEffect(() => { setValue(""); }, [step.id]);
  const measured = ["volts", "ohms"].includes(step.do);
  const unit = step.do === "ohms" ? "ohm" : "V";
  const number = Number(value.replace(",", "."));
  const opens = (step.opens ?? []).map((m) => low(inside.find((x) => x.id === m)?.name ?? m));
  const send = (e) => { e.preventDefault(); if (value.trim() && Number.isFinite(number)) onAnswer({ step: step.id, value: number }); };
  return (
    <section className="rp-step" aria-labelledby="rp-step-title" data-testid="next-step">
      <h2 id="rp-step-title">{step.gate ? "First" : "Do this next"}</h2>
      {opens.length > 0 && step.power === "off" && <p className="rp-first"><strong>Before you open it:</strong> pull every plug, take the battery out if it comes out, and wait a minute.</p>}
      <p className="rp-say">{step.say}</p>{step.care && <p className="rp-first">{step.care}</p>}
      <ul className="rp-meta"><li>{step.minutes} minute{step.minutes === 1 ? "" : "s"}</li><li>{opens.length ? `Opens the ${list(opens)}` : "Nothing is opened"}</li>{!step.gate && <li>{PLUGS[step.power]}</li>}{step.needs?.length > 0 && <li>{cap(list(step.needs))}</li>}</ul>
      <Should step={step} id={id} />
      {measured && <form className="rp-reading" onSubmit={send}><label htmlFor="rp-value">What the meter shows</label><div><input id="rp-value" ref={field} inputMode="decimal" autoComplete="off" value={value} disabled={busy} onChange={(e) => setValue(e.target.value)} /><span>{unit}</span>
        <button type="submit" className="wb-btn is-primary" disabled={busy || !value.trim() || !Number.isFinite(number)}>Enter</button>{step.do === "ohms" && <button type="button" className="wb-btn" disabled={busy} onClick={() => onAnswer({ step: step.id, value: 1e8 })}>It shows OL</button>}</div></form>}
      {step.outcomes?.length > 0 && <div className="rp-outcomes" role="group" aria-label={measured ? "Or what you see" : "What you see"}>{measured && <p>Or in words</p>}{step.outcomes.map((o) => <button key={o.id} type="button" disabled={busy} onClick={() => onAnswer({ step: step.id, outcome: o.id })}>{o.say}</button>)}</div>}
      <button type="button" className="bd-link rp-skip" disabled={busy} onClick={() => onAnswer({ step: step.id })}>I cannot do this one</button>
    </section>
  );
}

const SKILL = { anyone: "Anyone can do it", screwdriver: "With a screwdriver", "soldering iron": "With a soldering iron", workshop: "For a workshop" };

/** How a fault is mended, and what it costs. Where HS leads nobody it says who takes over. */
function Mend({ fault, id, cost, busy, doing, onHelped, onCost }) {
  const m = fault.mend;
  const shop = !m || m.skill === "workshop";
  const todo = m?.steps?.filter((s) => !s.done) ?? [];
  const done = m?.steps?.filter((s) => s.done) ?? [];
  return (
    <div className="rp-mend">
      {fault.shut && <p className="rp-shut">{fault.shut}</p>}{fault.care && <p className="rp-first">{fault.care}</p>}
      {m && <p className="rp-meta-line"><strong>{SKILL[m.skill]}</strong>{m.minutes ? `, about ${m.minutes} minutes` : ""}{m.buy ? `. To buy: ${m.buy.what}` : ". Nothing to buy"}.</p>}
      {!m && !fault.shut && <p>HS has no steps for this. Show it to somebody who repairs such things, with what you measured.</p>}
      {shop && m && <p>HS does not lead you there yourself.</p>}
      {!shop && done.length > 0 && <p className="rp-did">You did this already while looking: {done.map((s) => low(s.say.replace(/\.$/, ""))).join("; ")}.</p>}
      {!shop && todo.length > 0 && <ol>{todo.map((s, i) => <li key={i}>{s.say}</li>)}</ol>}
      {fault.page && <p className="bd-quiet">Seen before: <a href={fault.page.url} target="_blank" rel="noreferrer noopener">a page that HS opened</a> says “{fault.page.quote}”.</p>}
      {cost ? <div className="rp-cost" data-worth={cost.worth}><p><strong>{cost.says}</strong></p>{[["The part", cost.part], ["The whole thing, used", cost.whole]].filter(([, rows]) => rows.length).map(([say, rows]) => <details key={say}><summary>{say}: {rows.length} offers seen on {cost.seen_on}</summary><ul>{rows.map((r) => <li key={r.url}><a href={r.url} target="_blank" rel="noreferrer noopener">{r.name}</a> <span>NT${Math.round(r.ntd[0]).toLocaleString()}</span></li>)}</ul></details>)}<p className="bd-quiet">{cost.note}</p></div>
        : doing === `cost ${fault.id}` ? <p className="rp-wait" role="status"><i aria-hidden="true" />HS asks a shop what the part costs and what a used one sells for. About a quarter of a minute.</p>
        : m && fault.by === "agent" && <button type="button" className="wb-btn" disabled={busy} onClick={() => onCost(fault.id)}>What does it cost, and is it worth it?</button>}
      <div className="rp-helped" role="group" aria-label="Did it help?"><span>Mended?</span><button type="button" className="wb-btn" disabled={busy} onClick={() => onHelped(fault.id, true)}>It works again</button><button type="button" className="wb-btn" disabled={busy} onClick={() => onHelped(fault.id, false)}>That did not help</button></div>
    </div>
  );
}

function Because({ rows }) {
  if (!rows?.length) return null;
  return <ul className="rp-because">{rows.map((b, i) => <li key={i} data-for={b.for || undefined}>{b.says}</li>)}</ul>;
}

/** What can still be at fault, what the answers point at first; and what is ruled out, with the reason. */
function Faults({ find, chosen }) {
  if (!find.left.length && !find.out.length) return null;
  const most = Math.max(...find.left.map((f) => f.points), 0);
  const sure = find.left.some((f) => f.sure);
  const first = (f) => (sure ? f.sure : f.points === most);
  const top = find.left.filter(first);
  const rest = find.left.filter((f) => !first(f));
  const row = (f) => <li key={f.id} data-on={(chosen && (f.on === chosen || f.between?.includes(chosen))) || undefined}><details><summary><strong>{cap(f.what)}</strong>{f.points > 0 && first(f) && <em>{f.sure ? "seen" : f.because.some((b) => b.for && b.step) ? "your answers point at it, among others" : "a photograph points at it"}</em>}</summary>
    {f.why && <p>{f.why}</p>}<Because rows={f.because} />{f.by === "map" && <p className="bd-quiet">HS thinks of this from the way such a device is built.</p>}{f.mend && <p className="bd-quiet">{SKILL[f.mend.skill]}{f.mend.minutes ? `, about ${f.mend.minutes} minutes` : ""}.</p>}</details></li>;
  return (
    <section className="rp-faults" aria-labelledby="rp-faults-title"><h2 id="rp-faults-title">What can still be at fault <span>{find.left.length}</span></h2>
      <ul>{top.map(row)}</ul>
      {rest.length > 0 && <details className="rp-out"><summary>Not ruled out either ({rest.length})</summary><ul className="rp-rest">{rest.map(row)}</ul></details>}
      {find.out.length > 0 && <details className="rp-out"><summary>Ruled out ({find.out.length})</summary><ul>{find.out.map((f) => <li key={f.id}><strong>{cap(f.what)}</strong><Because rows={f.because.slice(-1)} /></li>)}</ul></details>}
    </section>
  );
}

const STATES = [["works", "Works"], ["dead", "Does not work"]];

/** What works and what does not, part by part: read out of the person's words, with those words, and theirs to change. */
function Said({ repair, busy, onSay, onWhen, onStrange }) {
  const [every, setEvery] = useState(false);
  const { said, inside } = repair;
  const parts = inside.filter((m) => !m.gone);
  const told = parts.filter((m) => said[m.id]);
  const shown = every || !told.length ? parts : told;
  if (!parts.length) return null;
  const when = repair.when ?? repair.look?.symptom?.when;
  return (
    <section className="rp-said" aria-labelledby="rp-said-title"><h2 id="rp-said-title">What works, what does not</h2>
      {!told.length && <p>Say it of the parts you have tried, and leave the others. HS begins with what does not work.</p>}
      <ul>{shown.map((m) => { const is = said[m.id]?.is ?? ""; return <li key={m.id} data-is={is || undefined}><div role="group" aria-label={m.name}><strong>{m.name}</strong><span>{STATES.map(([k, say]) => <button key={k} type="button" data-k={k} aria-pressed={is === k} disabled={busy} title={is === k ? "Press again to take it back" : undefined} onClick={() => onSay(m.id, is === k ? "" : k)}>{say}</button>)}</span></div>
        {said[m.id]?.words && <q>{said[m.id].words}</q>}{is === "dead" && said[m.id]?.runs && <small>It moves or lights, so power and signals reach it.</small>}</li>; })}</ul>
      {told.length > 0 && told.length < parts.length && <button type="button" className="bd-link" onClick={() => setEvery((v) => !v)}>{every ? "Only what was said" : `Say more: ${parts.length - told.length} other parts`}</button>}
      {repair.strange?.length > 0 && <div className="rp-strange" role="group" aria-label="What it does that it should not"><span>It also</span>{repair.strange.map((s) => <button key={s.what} type="button" aria-pressed={s.on} disabled={busy} title={s.words ?? undefined} onClick={() => onStrange(s.what, !s.on)}>{s.say}</button>)}</div>}
      <label className="rp-when"><input type="checkbox" checked={when === "sometimes"} disabled={busy} onChange={(e) => onWhen(e.target.checked ? "sometimes" : "always")} />It comes and goes</label>
    </section>
  );
}

function Done({ answered, busy, onBack }) {
  if (!answered.length) return null;
  const row = (a, n) => <li key={n}><p>{a.say ?? (a.fault ? "Mended it" : "The battery is out")}</p><strong>{a.means}</strong><button type="button" className="bd-link" disabled={busy} onClick={() => onBack(n)}>Take back</button></li>;
  const last = answered.length - 1;
  return <section className="rp-done" aria-label="What you found"><ul>{row(answered[last], last)}</ul>
    {last > 0 && <details><summary>{last} step{last === 1 ? "" : "s"} before that</summary><ul>{answered.slice(0, last).map(row)}</ul></details>}</section>;
}

/** The person's own pictures, with what was seen where. A place nobody could read is asked for again. */
function Pictures({ repair, busy, onAdd, onDrop }) {
  const { id, pictures, look } = repair;
  const [n, setN] = useState(pictures[0]?.n);
  const [spot, setSpot] = useState(null);
  const now = pictures.find((p) => p.n === n) ?? pictures[0];
  const parts = look?.parts ?? [];
  const here = parts.filter((p) => p.picture === now?.n);
  const pick = (p) => { setN(p.picture); setSpot((s) => (s === p.id ? null : p.id)); };
  return (
    <section className="rp-pictures" aria-labelledby="rp-pictures-title"><h2 id="rp-pictures-title">Your photographs</h2>{!now && <p className="bd-quiet">None yet. With some, HS sees what is in yours and not only what is in such a thing.</p>}
      {now && <div className="rp-big"><div className="rp-frame" style={{ "--ratio": now.w / now.h }}><img src={pictureUrl(id, now.n, { side: 1600 })} alt={`Photograph ${now.n}`} />
        {here.map((p, i) => <button key={p.id} type="button" className="rp-spot" data-on={spot === p.id || undefined} data-sure={p.sure} aria-label={p.name} style={{ left: `${p.at[0] * 100}%`, top: `${p.at[1] * 100}%`, width: `${p.at[2] * 100}%`, height: `${p.at[3] * 100}%` }} onClick={() => pick(p)}><span>{i + 1}</span></button>)}</div></div>}
      <div className="rp-strip">{pictures.map((p) => <button key={p.n} type="button" aria-label={`Photograph ${p.n}`} aria-pressed={p.n === now?.n} onClick={() => { setN(p.n); setSpot(null); }}><img src={pictureUrl(id, p.n, { side: 160 })} alt="" /></button>)}
        <label className="rp-file rp-more"><Icon name="plus" size={16} /><span>Add</span><input type="file" multiple accept={TAKES} disabled={busy} onChange={(e) => { onAdd([...e.target.files]); e.target.value = ""; }} /></label></div>
      {now && <button type="button" className="bd-link rp-drop" disabled={busy} onClick={() => onDrop(now.n)}>Take photograph {now.n} away</button>}
      {parts.length > 0 && <SeenParts repair={repair} spot={spot} onPick={pick} numbers={Object.fromEntries(here.map((p, i) => [p.id, i + 1]))} />}
    </section>
  );
}

const READ = { same: "read twice, the same", "one in the other": "read twice, nearly the same", differ: "two readings differ" };

function SeenParts({ repair, spot, onPick, numbers }) {
  const { id, look } = repair;
  return <ol className="rp-seen" aria-label="What was seen">{look.parts.map((p) => <li key={p.id} data-on={spot === p.id || undefined}><button type="button" onClick={() => onPick(p)} aria-pressed={spot === p.id}><img loading="lazy" src={pictureUrl(id, p.picture, { at: p.at, side: 160 })} alt="" />
    <span><strong>{numbers[p.id] ? `${numbers[p.id]}. ` : ""}{cap(p.name)}</strong>{p.does && <span>{cap(p.does)}</span>}
      {p.marking && <span className="rp-mark"><code>{p.marking}</code> {READ[p.read_twice] ?? "read once"}{p.second_reading ? <>: <code>{p.second_reading}</code></> : ""}</span>}
      {p.sure !== "sure" && <em>{p.sure === "guess" ? "A guess" : "Probably"}</em>}</span></button>
    {spot === p.id && p.held && <p className="rp-held">{p.held.says ? `${p.held.name}: ${p.held.says}. ` : ""}{p.held.limits.map((l) => l.says).join(". ")}{p.held.limits.length ? ". " : ""}{p.held.note} {p.held.sheet && <a href={p.held.sheet} target="_blank" rel="noreferrer noopener">Its sheet</a>}</p>}</li>)}</ol>;
}

/** What HS's own review finds in a circuit file. Nothing found there says nothing about the board on the table. */
function Circuits({ rows }) {
  return rows.map((c) => <section key={c.name} className="rp-circuit"><h2>What {c.name} shows</h2>
    {c.failed ? <p>HS could not read it: {c.failed}</p> : <><p>{c.parts} parts, {c.nets} connections. {c.findings.length ? "A fault in the drawing is in every board made from it:" : "HS finds nothing wrong in the drawing. The board on your table can still have a bad joint or a dead part."}</p>
      {c.findings.length > 0 && <ul>{c.findings.map((f, i) => <li key={i} data-severity={f.severity}>{f.says}</li>)}</ul>}{c.more > 0 && <p>And {c.more} more.</p>}</>}</section>);
}

function Closer({ repair, busy, onAdd }) {
  const rows = repair.look?.closer ?? [];
  if (!rows.length) return null;
  return <details className="rp-closer"><summary>{rows.length === 1 ? "One place" : `${rows.length} places`} a closer photograph would settle</summary>
    <ul>{rows.map((c, i) => <li key={i}><img loading="lazy" src={pictureUrl(repair.id, c.picture, { at: c.at, side: 200 })} alt="" /><p>{c.ask}</p></li>)}</ul>
    <label className="wb-btn rp-file"><Icon name="plus" size={14} />Add closer photographs<input type="file" multiple accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={(e) => { onAdd([...e.target.files]); e.target.value = ""; }} /></label>
    <p className="bd-quiet">Then have them looked at again.</p></details>;
}

const MARK = { suspect: "In doubt", cleared: "Cleared", fault: "At fault" };

/** The map without the parts this one does not have. */
function without(map, gone) {
  const out = gone.split(" ").filter(Boolean);
  if (!out.length || map.drawn?.glb) return map;
  return { ...map, modules: map.modules.filter((m) => !out.includes(m.id)).map((m) => ({ ...m, joined: { ...m.joined, to: m.joined.to.filter((t) => !out.includes(t)) } })) };
}

/** The contacts of a part and what a meter shows there, with who says so and on which model. */
function Contacts({ map, module }) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    const ctrl = new AbortController();
    setRows([]);
    if (map && module) contactsOf(map, module, ctrl.signal).then((got) => { if (!ctrl.signal.aborted) setRows(got); }).catch(() => { /* the part's own words stand above */ });
    return () => ctrl.abort();
  }, [map, module]);
  if (!rows.length) return null;
  return <><h4>Its contacts</h4><ul className="rp-contacts">{rows.map((r, i) => <li key={i}><strong>{cap(r.by)}</strong><span>{r.is === "takes" ? "Takes" : "Gives"} {r.what}{r.mains ? ". The wall's voltage: nobody puts a probe there" : r.known ? `: ${r.shows.join(", ")}` : ". No figure is published"}</span>{r.known && !r.mains && r.from[0] && <small>{cap(r.from[0].who)}{r.from[0].model ? `, on ${r.from[0].model}` : ""}. {r.from[0].url && <a href={r.from[0].url} target="_blank" rel="noreferrer noopener">Open the page</a>}</small>}</li>)}</ul></>;
}

const RESTS = { map: "From HS's map of this kind of device", usual: "How such things are mostly built. Nobody saw it in yours" };

/** What the person wanted to know, sentence by sentence, each with what it rests on. */
function Answer({ rows, onPart }) {
  if (!rows?.length) return null;
  return <section className="rp-answer"><h2>How it works</h2><ol>{rows.map((a, i) => <li key={i} data-rests={a.rests_on}><p>{a.says}</p><small>{a.rests_on === "picture" ? `Seen in photograph ${a.picture}` : RESTS[a.rests_on]}{a.rests_on === "map" && <>. <button type="button" className="bd-link" onClick={() => onPart(a.module)}>Show the part</button></>}</small></li>)}</ol></section>;
}

/** One part of the thing: what it does, and what a meter shows at its contacts. */
function PartSheet({ repair, part, onPick }) {
  return <div className="rp-part"><h3>{part.name}</h3><p>{part.function}</p>{part.stays ? <p className="rp-shut">{part.stays}</p> : <Contacts map={repair.map} module={part.id} />}<button type="button" className="bd-link" onClick={() => onPick(null)}>Show everything again</button></div>;
}

/** What goes from where to where: seen in the photographs, or known from the map. */
function Flows({ repair, chosen, open = false }) {
  const name = (m) => repair.inside.find((x) => x.id === m)?.name ?? m;
  const flows = repair.feeds.filter((f) => !chosen || f.from === chosen || f.to === chosen);
  return <>
      {repair.seen_joins?.length > 0 && !chosen && <details className="rp-flows" open={open || repair.want === "understand" || undefined}><summary>What is joined to what, seen in your photographs</summary><ul>{repair.seen_joins.map((f, i) => <li key={i} data-what={f.what}><span>{cap(f.from)}</span><i aria-hidden="true" /><span>{cap(f.to)}</span><em>{f.what === "holds it" ? "holds it" : f.what}{f.sure === "sure" ? "" : f.sure === "guess" ? ", a guess" : ", probably"}</em></li>)}</ul></details>}
      {flows.length > 0 && <details className="rp-flows" open={open || Boolean(chosen) || !repair.map || repair.want === "understand" || undefined}><summary>What feeds what{repair.map ? ", by the map" : ""}</summary><ul>{flows.map((f, i) => <li key={i} data-what={f.what.split(" ")[0]}><span>{name(f.from)}</span><i aria-hidden="true" /><span>{name(f.to)}</span><em>{f.what}</em></li>)}</ul></details>}
  </>;
}

/** The thing from the inside, by HS's map of its kind, with what is suspected and what is cleared. */
function Inside({ repair, marks, chosen, onPick, bare = false }) {
  const [map, setMap] = useState(null);
  const gone = repair.inside.filter((m) => m.gone).map((m) => m.id).join(" ");
  useEffect(() => {
    setMap(null);
    if (!repair.map) return undefined;
    const ctrl = new AbortController();
    getDeviceMap(repair.map, ctrl.signal).then((m) => { if (!ctrl.signal.aborted) setMap(without(m, gone)); }).catch(() => { /* the list below says the same */ });
    return () => ctrl.abort();
  }, [repair.map, gone]);
  const part = repair.inside.find((m) => m.id === chosen);
  return (
    <section className="rp-inside" data-bare={bare || undefined} aria-labelledby="rp-inside-title"><h2 id="rp-inside-title">From the inside</h2>
      {repair.map ? <><p>{repair.known.near ? "HS has no map of such a thing. This is the nearest kind it knows, so its figures are not yours:" : "What HS knows of this kind of device, not of yours:"} {low(repair.known.map_name?.replace(/\s*\[made by HS.*\]$/, "").replace(/\s*\([^)]*\)\s*$/, "") ?? "")}. <a href={mapAddress(repair.map)}>Everything on this map</a></p>
        <div className="rp-stage" data-drawn={Boolean(map?.drawn?.glb) || undefined}>{map ? <Suspense fallback={<p className="bd-quiet">Loading…</p>}><DeviceView map={map} marks={marks} chosen={chosen} onPick={onPick} /></Suspense> : <p className="bd-quiet">Loading…</p>}</div></>
        : <p>HS has no map of such a thing. This is what the photographs show.</p>}
      {(!repair.map || repair.known.near) && /\d/.test(repair.known.name) && <HaveItLookedUp name={repair.known.name} kind={repair.known.kind} />}
      {repair.map && !map?.drawn?.glb && <ul className="rp-list" aria-label="Its parts">{repair.inside.filter((m) => !m.gone).map((m) => <li key={m.id}><button type="button" aria-pressed={m.id === chosen} data-mark={marks[m.id]} onClick={() => onPick(m.id === chosen ? null : m.id)}><strong>{m.name}</strong><span>{MARK[marks[m.id]] ?? ""}</span></button></li>)}</ul>}
      {part && !bare && <PartSheet repair={repair} part={part} onPick={onPick} />}
      {!bare && <Flows repair={repair} chosen={chosen} />}
    </section>
  );
}

function marksOf(find) {
  if (!find) return {};
  const marks = {};
  for (const f of find.out) if (f.on) marks[f.on] = "cleared";
  const found = find.fault && ["found", "workshop"].includes(find.end);
  for (const f of find.left) for (const m of f.on ? [f.on] : f.between ?? []) marks[m] = found ? undefined : "suspect"; // once one stands out, the others are told as "not ruled out" in the list, and not marked like it
  if (found) for (const m of find.fault.on ? [find.fault.on] : find.fault.between ?? []) marks[m] = "fault";
  return marks;
}

/** Hand it to an agent. The one large button of a page names who gets it, and under it stands what goes where, before anybody presses; elsewhere, and where the person once chose that nobody looks, they are asked first and say yes.
 * Where they let that one see it before, one press is enough. ``first``: what has to be kept before it goes. */
function LetLook({ repair, lookers, busy, say, how = {}, big = false, first = null, act }) {
  const ready = (lookers ?? []).filter((l) => l.ready);
  const may = ready.find((l) => l.id === repair.let);
  const [asking, setAsking] = useState(false);
  const [who, setWho] = useState("");
  const one = ready.find((l) => l.id === who) ?? ready[0];
  const look = (agent, more) => act(async () => { await first?.(); return lookAt(repair.id, agent, { ...how, ...more }); });
  const button = (label, go) => <button type="button" className={`wb-btn${big ? " is-primary" : ""}`} data-big={big || undefined} disabled={busy} onClick={go}>{label}</button>;
  if (!lookers) return <p className="bd-quiet" role="status">HS asks who is ready to look at it.</p>;
  if (!ready.length) return lookers.length ? <p className="bd-quiet">Nobody can work it out just now. {lookers.map((l) => `${l.label}: ${l.why}`).join(" ")}</p> : null;
  if (may) return <div className="rp-let">{button(say, () => look(may.id))}<small>{may.label} does it, in two to five minutes.</small></div>;
  const told = <p>{goes(one, repair.pictures.length, repair.words || first)}</p>; const choose = <Who lookers={lookers} who={one.id} setWho={setWho} />;
  if (big && repair.let !== "") return <div className="rp-let" data-testid="let-look">{button(`Let ${one.label} ${low(say)}`, () => look(one.id, { may: true }))}
    <small>{goes(one, repair.pictures.length, repair.words || first)} It takes two to five minutes.{lookers.length > 1 && !asking && <> <button type="button" className="bd-link" onClick={() => setAsking(true)}>Somebody else</button></>}</small>{asking && choose}</div>;
  if (!asking) return <div className="rp-let">{button(say, () => setAsking(true))}<small>{repair.let === "" ? "You chose that nobody looks at it, so you are asked first." : "You are asked first who may see it."}</small></div>;
  return <div className="rp-consent" role="group" aria-label="Who may see it">{choose}{told}
    <div><button type="button" className="wb-btn is-primary" disabled={busy} onClick={() => { setAsking(false); look(one.id, { may: true }); }}>{`Yes, ${one.label} may see it`}</button><button type="button" className="wb-btn" onClick={() => setAsking(false)}>No, leave it</button></div></div>;
}

/** What HS was not told yet, asked beside what it shows already, and nothing twice. What is typed is kept when one leaves the field, or goes on. */
function Tell({ repair, lookers, busy, act }) {
  const { id, want, pictures, inside, find } = repair;
  const [name, setName] = useState(""); const [words, setWords] = useState("");
  const sent = useRef({ name: "", words: "" });
  const keep = async () => {
    const more = { ...(name.trim() !== sent.current.name ? { name: name.trim() } : {}), ...(words.trim() !== sent.current.words ? { words: words.trim() } : {}) };
    if (!Object.keys(more).length) return null;
    sent.current = { name: name.trim(), words: words.trim() };
    return changeWords(id, more);
  };
  const kept = () => { if (name.trim() !== sent.current.name || words.trim() !== sent.current.words) act(keep); };
  const [asks] = useState({ want: !repair.words && !repair.name, name: !repair.name, words: !repair.words }); // what was open when one came: a field does not go away under one's hands
  const which = repair.which ?? [];
  const something = pictures.length > 0 || Boolean(repair.words || words.trim());
  return <section className="rp-end rp-tell" data-testid={find ? "what-is-wrong" : "have-it-looked-at"}><h2>{find ? "What is wrong with it?" : asks.want ? "What do you want of it?" : ASKS[want][0]}</h2>
    {asks.want && <Want want={want} busy={busy} onWant={(w) => act(async () => { await keep(); return changeWords(id, { want: w }); })} />}
    {which.length > 0 && <div className="rp-which" role="group" aria-label="What is it?"><span>Is it</span>{which.map((k) => <button key={k.kind} type="button" className="wb-btn" disabled={busy} onClick={() => act(() => changeWords(id, { kind: k.kind }))}>{k.say}</button>)}</div>}
    <form className="rp-ask" onSubmit={(e) => { e.preventDefault(); kept(); }}>
      {asks.name && <><label htmlFor="rp-name">Name and number on it</label><input id="rp-name" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} onBlur={kept} placeholder="Epson L3110 printer" /></>}
      {asks.words && <>{(find || asks.want) && <label htmlFor="rp-words">{ASKS[want][0]}</label>}<textarea id="rp-words" aria-label={ASKS[want][0]} rows={3} value={words} maxLength={6000} onChange={(e) => setWords(e.target.value)} onBlur={kept} placeholder={want === "repair" && !pictures.length && repair.files?.some((f) => /\.kicad_(pcb|sch)$/.test(f.name)) ? OF_A_BOARD : ASKS[want][1]} /></>}</form>
    {something && <LetLook repair={repair} lookers={lookers} busy={busy} say={pictures.length ? "Look at it" : want === "repair" ? "Work it out" : "Answer it"} big first={words.trim() || name.trim() ? keep : null} act={act} />}
    {find && inside.length > 0 && <p>Or press below what works and what does not.</p>}</section>;
}

/** What the search has come to: the next step, or its end. A bare list of places never stands as the answer: what to do first does. */
function Search({ repair, busy, doing, lookers, act }) {
  const { find, id, asked } = repair;
  const answer = (a) => act(() => answerStep(id, a));
  const let_ = (say, how, big) => <LetLook repair={repair} lookers={lookers} busy={busy} say={say} how={how} big={big} act={act} />;
  const fresh = repair.look ? { again: true } : {}; // nobody has read the words yet: then they are read first
  const mend = (f) => <Mend fault={f} id={id} cost={repair.cost?.[f.id]} busy={busy} doing={doing} onHelped={(fault, helped) => answer({ fault, helped })} onCost={(fault) => act(() => costOf(id, fault), `cost ${fault}`)} />;
  if (find.end === "stop") return <section className="rp-stop" role="alert" data-testid="danger"><h2>Stop here first</h2><p>{find.says}</p>{find.stop.say && <p className="bd-quiet">{find.stop.picture ? "Seen in a photograph: " : ""}{find.stop.say}{find.stop.sure === "guess" ? " That is a guess from a picture, and HS takes it seriously." : ""}</p>}
    <div><button type="button" className="wb-btn" disabled={busy} onClick={() => answer({ settled: find.stop.danger })}>{find.stop.danger === "smoke or sparks" ? "It is unplugged and cold" : find.stop.picture ? "I looked: it is flat and dry, or it is out" : "It is out and safe"}</button></div></section>;
  if (find.end === "nothing" && !repair.look && !repair.strange?.some((x) => x.on)) return <Tell key={id} repair={repair} lookers={lookers} busy={busy} act={act} />;
  if (find.end === "nothing") return <section className="rp-end" data-testid="what-is-wrong"><h2>What is wrong with it?</h2>
    {repair.strange?.some((x) => x.on) ? <><p>{find.says}</p>{let_("Work out what can be behind it", fresh, true)}</>
      : <p>HS did not find in your words what does not work. Say it below, part by part, or what it does that it should not.</p>}</section>;
  if (find.next) return <>{repair.remembered && <p className="bd-quiet" data-testid="remembered">Worked out before for {repair.remembered.same ? "this model" : "another one"}{repair.remembered.model ? ` (${repair.remembered.model}` : " ("}, {repair.remembered.by}, {repair.remembered.on}). {repair.remembered.same ? "Nobody has tried it on one." : "Yours may be built differently."}</p>}<p className="rp-state">{find.says}{find.two ? " One fault alone does not explain it, so HS thinks of two." : ""}</p><Step step={find.next} id={id} inside={repair.inside} busy={busy} onAnswer={answer} />{!asked && !find.next.gate && let_("Work out what usually goes wrong here", fresh)}</>;
  if (find.end === "mended") return <section className="rp-end is-good"><h2>It works again</h2>{find.fault && <p>At fault was this: {find.fault.what}.</p>}</section>;
  if (!asked && ["one of", "left", "cannot tell"].includes(find.end)) return <section className="rp-end" data-testid="work-it-out"><h2>Next: what to look at first</h2>
    <p>{find.left.length ? `From what you said it can lie in ${find.left.length} place${find.left.length === 1 ? "" : "s"}, and more HS does not know yet. ` : ""}What usually goes wrong with such a thing, and how to tell it apart at your table, has to be worked out for this one.</p>
    {let_("Work out what to do first", fresh, true)}
    {find.left.length > 0 && <details open={repair.let == null || undefined}><summary>Where it can lie, from the way it is built</summary><ul className="rp-places">{find.left.map((f) => <li key={f.id}>{cap(f.what)}</li>)}</ul></details>}</section>;
  if (find.end === "one of") return <section className="rp-end"><h2>{find.says}</h2><p>{find.more}</p>{let_("Look for a step that settles it", { more: true }, true)}
    <ul className="rp-each">{find.left.filter((f) => f.points === Math.max(...find.left.map((x) => x.points))).map((f) => <li key={f.id}><details><summary>{cap(f.what)}</summary>{f.why && <p>{f.why}</p>}{mend(f)}</details></li>)}</ul></section>;
  if (find.end === "cannot tell") return <section className="rp-end"><h2>{find.says}</h2><p>{find.more}</p>{let_("Think again, with everything I found", { more: true }, true)}</section>;
  return <section className="rp-end" data-end={find.end}><h2>{find.says}</h2>{find.fault.why && <p>{find.fault.why}</p>}{find.more && <p className="rp-state">{find.more}</p>}{find.undone?.length > 0 && <ul className="rp-undone">{find.undone.map((u) => <li key={u}>{u}</li>)}</ul>}
    {find.end === "left" && find.left.length > 1 && let_("Look for a step that makes it sure", { more: true }, true)}<Because rows={find.fault.because.filter((b) => b.for)} />{find.end !== "workshop" && mend(find.fault)}
    {!asked ? let_("Work out how it is mended", fresh, true) : find.end !== "left" && find.left.length > 1 && let_("Look for a step that makes it sure", { more: true })}</section>;
}

/** The way on from every end: what is dead is left out, the rest is still full of good parts. Only fields go along, no photograph and none of the person's words. */
function Onward({ thing, onBuild }) {
  if (!thing || !onBuild) return null;
  const { out: _out, ...have } = thing;
  return <section className="rp-onward"><h2>Build something out of it</h2>{thing.mending && <p className="rp-first">{thing.mending.says}</p>}<p>{thing.condition ? `${thing.condition} The rest can become a part of something else.` : "Its parts can become a part of something else."}</p>
    <button type="button" className="wb-btn" onClick={() => onBuild({ goal: "", have: [have] })}>Build something out of it</button></section>;
}

/** What HS takes the thing for can be wrong: another kind is one press away. */
function OtherKind({ kinds, kind, busy, onKind }) {
  const [open, setOpen] = useState(false);
  if (!open) return <button type="button" className="bd-link" disabled={busy} onClick={() => setOpen(true)}>It is something else</button>;
  return <select aria-label="What it is" autoFocus disabled={busy} value={kind ?? ""} onChange={(e) => { setOpen(false); onKind(e.target.value); }}>{!kind && <option value="">Choose what it is</option>}{kinds.map((k) => <option key={k.kind} value={k.kind}>{k.say}</option>)}</select>;
}

export function RepairPage({ id, told, onGone, onNew, onBuild, onSeen, onMissing }) {
  const [repair, setRepair] = useState(null);
  const [lookers, setLookers] = useState(null); const [shaper, setShaper] = useState(null); const [kinds, setKinds] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState(null);
  const { wide } = useIde();
  const [at, setAt] = useState(""); const [dock, setDock] = useState(""); // what the work and the dock show in the workbench
  const [sure, setSure] = useState(false);
  const [doing, setDoing] = useState(""); // what takes longer than a moment, said where the person waits for it
  const missing = useRef(onMissing); missing.current = onMissing;
  const load = useCallback((signal) => getRepair(id, signal).then((r) => { if (!signal?.aborted) { setRepair(r); setError(""); } }).catch((err) => { if (signal?.aborted) return; if (err.status === 404 && missing.current) missing.current(); else setError(err.message); }), [id]);
  useEffect(() => {
    const ctrl = new AbortController();
    setRepair(null); setChosen(null); setSure(false); load(ctrl.signal);
    listRepairs(ctrl.signal).then((got) => { setLookers(got.lookers); setShaper(got.shaper ?? null); setKinds(got.kinds ?? []); }).catch(() => setLookers((l) => l ?? [])); // the page works without an agent
    return () => ctrl.abort();
  }, [load]);
  const going = Boolean(repair?.going);
  useEffect(() => {
    if (!going) return undefined;
    const ctrl = new AbortController();
    const timer = setInterval(() => load(ctrl.signal), LOOK_MS);
    return () => { clearInterval(timer); ctrl.abort(); };
  }, [going, load]);
  const act = async (call, what = "") => {
    setBusy(true); setDoing(what); setError("");
    try { const got = await call(); if (got?.id) setRepair(got); } catch (err) { setError(err.message); } finally { setBusy(false); setDoing(""); }
  };
  const seen = useRef(onSeen); seen.current = onSeen;
  useEffect(() => { if (repair) seen.current?.(repair); }, [repair]);
  const boardFiles = (repair?.files ?? []).filter((f) => /\.kicad_(pcb|sch)$/.test(f.name)).map((f) => `${f.name} ${f.bytes}`).sort().join("\n");
  const boards = useBoards(useMemo(() => (boardFiles ? boardsOf(id, boardFiles.split("\n").map((f) => f.replace(/ \d+$/, "")).filter((f) => f.endsWith("pcb"))) : null), [id, boardFiles]), repair?.known?.name || "the board");
  const add = (files) => act(async () => { let last = null; for (const f of files) last = await (isPicture(f) ? addPicture : addFile)(id, f); return last; }, "add");
  const marks = useMemo(() => marksOf(repair?.find), [repair?.find]);
  if (!repair) return <div className="bd-page bd-one">{error ? <p className="bd-error" role="alert">{error} <button type="button" className="bd-link" onClick={onNew}>Begin a new one</button></p> : <p className="bd-quiet" role="status">Opening…</p>}</div>;
  const { known, find, look, work } = repair;
  const agent = lookers?.find((l) => l.id === repair.let);
  const first = going && !repair.asked; // it is being worked out for the first time: nothing to press or to say until then
  const name = known.name || (known.say ? cap(known.say.replace(/^an? /i, "")) : "Your thing");
  const beside = repair.board && <BoardSide boards={boards} busy={busy} check={(file, signal) => checkBoard(id, file, signal)} page={(file) => boardsOf(id).page(file)} onBroken={() => act(() => changeWords(id, { want: "repair" }))} />;
  const remove = sure ? <><span>{repair.pictures.length ? "With its photographs, for good?" : "For good?"}</span><button type="button" className="wb-btn rp-danger" onClick={() => act(async () => { await dropRepair(id); onGone(); })}>Delete it</button><button type="button" className="wb-btn" onClick={() => setSure(false)}>Keep it</button></> : <button type="button" className="bd-link" onClick={() => setSure(true)}>{repair.pictures.length ? "Delete this and its photographs" : "Delete this"}</button>;
  const unread = !repair.board && !repair.map && !look && repair.never.length > 0 && <p className="rp-unread" role="note">HS does not know this kind of thing from the inside. <strong>{repair.never[0].rule}</strong> {repair.never[0].say.split(". ")[0]}.</p>;
  const other = !repair.board && kinds.length > 0 && known.say && <OtherKind kinds={kinds} kind={known.kind} busy={busy || going} onKind={(kind) => act(() => changeWords(id, { kind }))} />;
  const doubt = known.doubt && <p className="rp-doubt">{known.doubt} <button type="button" className="bd-link" disabled={busy} onClick={() => act(() => changeWords(id, { kind: look.thing.kind }))}>Take what the photographs show</button></p>;
  const news = <>
    {told?.length > 0 && <p className="bd-error" role="alert">{told.join(" ")}</p>}
    {error && <p className="bd-error" role="alert">{error}</p>}
    {going && <p className="rp-going" role="status"><i aria-hidden="true" />{work?.who ?? agent?.label ?? "The agent"} {work?.does ?? "begins"}. It takes {work?.who ? "about ten" : "a few"} minutes; you can leave this page. <button type="button" className="bd-link" onClick={() => act(() => stopLooking(id))}>Stop</button></p>}
    {!going && work?.failed && <p className="bd-error" role="alert">{work.failed}</p>}
    {doing === "add" && <p className="rp-wait" role="status"><i aria-hidden="true" />HS takes your photographs in.</p>}
    {!going && !look && !find && !repair.board && <Tell key={id} repair={repair} lookers={lookers} busy={busy} act={act} />}</>;
  const said = <Said repair={repair} busy={busy || going} onSay={(m, is) => act(() => sayOf(id, m, is))} onWhen={(w) => act(() => sayWhen(id, w))} onStrange={(x, on) => act(() => sayStrange(id, x, on))} />;
  const pictures = !repair.board && <Pictures repair={repair} busy={busy || going} onAdd={add} onDrop={(n) => act(() => dropPicture(id, n))} />;
  const again = look && !going && <div className="rp-again"><LetLook repair={repair} lookers={lookers} busy={busy} say={repair.pictures.length ? "Have it all looked at anew" : "Have it read anew"} act={act} /><p>The steps are then worked out anew.</p></div>;
  const shape = repair.pictures.length > 0 && (repair.shape || shaper?.ready) && <RepairShape key={repair.shape?.at ?? "none"} repair={repair} shaper={shaper} busy={busy} act={act} />;
  const never = <ul>{repair.never.map((h, i) => <li key={i}><strong>{h.rule}</strong> {h.say}</li>)}</ul>;
  if (wide) {
    const views = [(boards.stage || boards.waits) && ["board", "Board"], (repair.inside.length > 0 || look) && ["inside", "From the inside"], pictures && ["pictures", "Photographs", repair.pictures.length || null], shape && ["shape", "3D shape"], repair.circuits?.length > 0 && ["circuits", "Circuits", repair.circuits.length]].filter(Boolean);
    const view = views.some(([k]) => k === at) ? at : views[0]?.[0];
    const tables = [
      boards.table && ["circuit", "Circuit", null, boards.table],
      find && repair.asked && find.end !== "stop" && ["faults", "At fault", find.left.length, <Faults key="f" find={find} chosen={chosen} />],
      find && !first && repair.inside.length > 0 && ["said", "What works", Object.keys(repair.said).length || null, said],
      !find && look?.answer?.length > 0 && ["answer", "How it works", null, <Answer key="a" rows={look.answer} onPart={setChosen} />],
      repair.answered.length > 0 && ["done", "What you found", repair.answered.length, <Done key="d" answered={repair.answered} busy={busy || going} onBack={(n) => act(() => takeBack(id, n))} />],
      (repair.feeds.length > 0 || repair.seen_joins?.length > 0) && ["flows", "What feeds what", null, <Flows key="w" repair={repair} chosen={chosen} open />],
      repair.never.length > 0 && ["never", "Never do", repair.never.length, never],
    ].filter(Boolean);
    const open = tables.find(([k]) => k === dock) ?? tables[0];
    const part = repair.inside.find((m) => m.id === chosen);
    return <><InTitle><h1>{name}</h1></InTitle>
      <Bay className="rp" data-testid="repair" data-want={repair.want} sideName="What to do"
        work={<div className="rp-work"><Tabs label="Ways to see it" tabs={views} at={view} onPick={setAt} />
          <div className="rp-view" data-view={view}>{view === "board" ? boards.stage || <p className="bd-stage-note" role="status">Opening the board…</p> : view === "shape" ? shape : view === "inside" ? <Inside bare repair={repair} marks={marks} chosen={chosen} onPick={setChosen} /> : view === "circuits" ? <Circuits rows={repair.circuits} /> : pictures}</div></div>}
        dock={tables.length > 0 && { tabs: tables.map(([k, name, n]) => [k, name, n]), at: open[0], onPick: setDock, body: <div className="rp-dock">{open[3]}</div> }}
        side={<><h2 className="ide-head">{repair.want === "repair" || !look ? "What to do" : "What it is"}</h2><div className="bd-side-body rp-next">
          {boards.sheet}{beside}{part && <PartSheet repair={repair} part={part} onPick={setChosen} />}
          {unread}{news}
          {find && !first && <Search repair={repair} busy={busy || going} doing={doing} lookers={lookers} act={act} />}
          <Onward thing={going ? null : repair.onward} onBuild={onBuild} />
          <div className="rp-told">{(look?.thing?.say || known.say) && <p>{look?.thing?.say || `${cap(known.say)}.`} {other}</p>}{doubt}{known.note && <p className="rp-doubt">{known.note}</p>}{repair.words && <blockquote>{repair.words}</blockquote>}</div>
          <Closer repair={repair} busy={busy || going} onAdd={add} />{again}<div className="rp-tools">{remove}</div></div></>} /></>;
  }
  const board = boards.stage && <div className="rp-board">{boards.stage}</div>;
  if (repair.board) return <div className="bd-page rp rp-page" data-testid="repair" data-want={repair.want}><header className="rp-head"><h1>{name}</h1></header>{news}{board || (boards.waits && <p className="bd-quiet" role="status">Opening the board…</p>)}{beside}{boards.sheet}{boards.table}
    {repair.circuits?.length > 0 && <Circuits rows={repair.circuits} />}<div className="rp-tools">{remove}</div></div>;
  return (
    <div className="bd-page rp rp-page" data-testid="repair" data-want={repair.want}>
      <header className="rp-head"><div><h1>{name}</h1><p>{look?.thing?.say || (known.say && `${cap(known.say)}.`)} {other}</p>{unread}{doubt}{known.note && <p className="rp-doubt">{known.note}</p>}{repair.words && <blockquote>{repair.words}</blockquote>}</div></header>
      {news}
      <div className="rp-cols">
        <div className="rp-main">
          {find && <><Done answered={repair.answered} busy={busy || going} onBack={(n) => act(() => takeBack(id, n))} />{!first && <Search repair={repair} busy={busy || going} doing={doing} lookers={lookers} act={act} />}
            <Onward thing={going ? null : repair.onward} onBuild={onBuild} />
            {find.end !== "stop" && repair.asked && <Faults find={find} chosen={chosen} />}
            {!first && said}</>}
          {!find && <Answer rows={look?.answer} onPart={setChosen} />}
          {!find && <Onward thing={going ? null : repair.onward} onBuild={onBuild} />}
          {!find && pictures}
          {repair.never.length > 0 && <details className="rp-never"><summary>What is never done with such a thing</summary>{never}</details>}
        </div>
        <div className="rp-side">
          {(repair.inside.length > 0 || look) && <Inside repair={repair} marks={marks} chosen={chosen} onPick={setChosen} />}
          {board}{boards.sheet}{boards.table}
          {repair.circuits?.length > 0 && <Circuits rows={repair.circuits} />}
          <Closer repair={repair} busy={busy || going} onAdd={add} />
          {find && pictures}
          {shape && <div className="rp-shaped">{shape}</div>}
          {again}
        </div>
      </div>
      <div className="rp-tools">{remove}</div>
    </div>
  );
}
