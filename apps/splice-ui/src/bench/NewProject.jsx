import { Fragment, lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { askWithout, drawnUrl, getMeter, pieceUrl, readWords, tryJoins } from "./buildsApi.js";
import { MapList } from "./DeviceMap.jsx";
import { Path } from "./DeskParts.jsx";
import { AskSettings, clock, OWN, Salvaged, TOGETHER, useAsk, WhoWorks } from "./Home.jsx";
import { Icon } from "./icons.jsx";
import { PlaceHead, useIde } from "./ide.jsx";
import { InsideMap } from "./InsideMap.jsx";
import { JoinList, joinRows, JoinSheet } from "./Joins.jsx";
import { DeviceSheet, PartSheet, useMaps } from "./Sheets.jsx";
import { FATES, joinsSay, pathOf, spliceOf, chipStyle } from "./splice.js";
import { WorthLine } from "./Worth.jsx";

const GlassStage = lazy(() => import("../stage/GlassStage.jsx"));

const NOTHING = { files: [], parts: { rows: [] } };
const EMPTY = { own: {}, made: [], joins: [] }; // own: what the person said of a part, "device/module": "used" or ""
const KEY = "hs.build.chosen.v1";
const kept = () => { try { const v = JSON.parse(window.localStorage.getItem(KEY) || "null"); return v && v.own ? { ...EMPTY, ...v } : EMPTY; } catch { return EMPTY; } };

/** The old devices from the inside, in the middle of the screen: drawn, or as a list where the screen is too narrow for a drawing. */
function Inside({ devices, maps, parts, rows, onTake, onPick, onJoin, onFeed, onTry, onNext, runs, supplies, fed, before, chosen }) {
  const [wide, setWide] = useState(false);
  const [narrow] = useState(() => window.matchMedia?.("(max-width: 700px)").matches ?? false);
  const [listed, setListed] = useState(narrow);
  const all = useMemo(() => devices.map((d) => ({ ...d, modules: maps[d.map].modules })), [devices, maps]);
  const drawn = useMemo(() => all.filter((d) => maps[d.map].drawn?.glb).map((d) => ({ ...d, model: drawnUrl(d.map, "glb", maps[d.map].drawn.glb), still: maps[d.map].drawn.webp && drawnUrl(d.map, "webp", maps[d.map].drawn.webp) })), [all, maps]);
  const plain = all.filter((d) => !drawn.some((x) => x.key === d.key)); // nobody has drawn these: the honest plain form
  const of = (d, m) => parts.find((x) => x.device === d.key && x.module === m.id);
  const row = (d, m) => { const p = of(d, m); const used = p.fate === "used"; return <li key={m.id} data-on={used || undefined}><button type="button" className="dk-inside-name" aria-pressed={chosen === p.key} onClick={() => onPick(p.key)}><strong>{p.name}</strong><span>{m.function}</span></button>
    {p.fate !== "unsaid" && <em>{FATES[p.fate]}</em>}{m.stays ? <em>Not to be taken off or apart. {m.stays.say ?? m.stays}</em> : used ? <button type="button" className="wb-btn" aria-label={`Put the ${p.name} back`} onClick={() => onTake(p, false)}>Put it back</button> : <button type="button" className="wb-btn" aria-label={`Take the ${p.name}`} onClick={() => onTake(p, true)}>Take this</button>}</li>; };
  const stage = drawn.length > 0 && !listed && <Suspense fallback={<div className="dk-glass" />}><div className="dk-glass"><GlassStage devices={drawn} parts={parts} rows={rows} onPick={onPick} onTake={onTake} onJoin={onFeed} onTry={onTry} onNext={onNext} pieceUrl={pieceUrl} onMeter={getMeter} onWithout={askWithout} runs={runs} supplies={supplies} fed={fed} before={before} wide={wide} onWide={setWide} /></div></Suspense>;
  return <>{stage}<section className="dk-inside" data-under={stage ? "" : undefined} aria-label="Inside your things">{(!stage || plain.length > 0) && <header className="im-head"><div><h2>Inside {devices.length > 1 ? "your things" : `your ${devices[0].name}`}</h2><p>Take what you need. What a part asks for shows up on it.</p></div>
    {!narrow && <button type="button" className="bd-link" onClick={() => setListed(!listed)}>{listed ? "Draw it" : "As a list"}</button>}</header>}
    {listed ? all.map((d) => <Fragment key={d.key}>{all.length > 1 && <h3>{d.name}</h3>}<ul>{d.modules.filter((m) => of(d, m)).map((m) => row(d, m))}</ul></Fragment>) : plain.length > 0 && <InsideMap devices={plain} parts={parts} rows={rows} chosen={chosen} onPick={onPick} onTake={onTake} onJoin={onJoin} />}
    {devices.map((d) => maps[d.map].splices.length > 0 && <details className="dk-rest" key={d.key}><summary>What {devices.length > 1 ? d.name : "it"} can become <span className="bd-n">{maps[d.map].splices.length}</span></summary><ul>{maps[d.map].splices.map((s) => <li key={s.function}><div className="dk-inside-name"><strong>{s.function[0].toUpperCase() + s.function.slice(1)}</strong><span>{s.effort}{s.done_before ? ". Done before" : ". Nobody found who did it"}</span></div>
      <button type="button" className="wb-btn" onClick={() => onTake(d, true, s)}>Use this</button></li>)}</ul></details>)}</section></>;
}

let sown = null; // the last thing the page was begun with: coming back to it does not sow it again over what was written since
const BLANK = { goal: "", have: [{ name: "", condition: "" }], budget: "" };

/** A new project on the same screen as every other: what one has on the left, what is inside it in the middle, what is chosen and the start on the right. */
export function NewProject({ designers, takes, startAt, seed, focus, live, maps: known, onStarted, onMend }) {
  const field = useRef(null); const ide = useIde();
  const [begun, setBegun] = useState(() => (seed && seed !== sown ? seed : null)); useEffect(() => { if (seed && seed !== sown) { sown = seed; setBegun(seed); } }, [seed]);
  const ask = useAsk({ seed: begun, live, onStarted });
  const { draft, setDraft, setItem, dropItem, foundOf, kinds, who, setWho, agents, worker, setWorker, askAgain, busy, error, go, putBack } = ask;
  const [record, setRecord] = useState(kept);
  const [before, setBefore] = useState(null); // what stood here when somebody began anew, to be brought back
  const [step, setStep] = useState("have");
  const [chosen, setChosen] = useState(null);
  const [found, setFound] = useState(null);
  const [wrong, setWrong] = useState("");
  useEffect(() => { try { window.localStorage.setItem(KEY, JSON.stringify(record)); } catch { /* a convenience */ } }, [record]);
  const anything = Boolean(draft.goal.trim() || draft.have.some((h) => h.name.trim()) || Object.keys(record.own).length || record.made.length);
  const startOver = () => { if (anything) setBefore({ draft, record }); setDraft(BLANK); setRecord(EMPTY); setChosen(null); setStep("have"); };
  const askedAt = useRef(focus); useEffect(() => { if (askedAt.current !== focus) { askedAt.current = focus; if (!seed || seed === sown) startOver(); } field.current?.focus({ preventScroll: true }); }, [focus]); // eslint-disable-line react-hooks/exhaustive-deps
  const list = useRef(null); const adding = useRef(false); useEffect(() => { if (!adding.current) return; adding.current = false; [...(list.current?.querySelectorAll("input[aria-label^='Thing']") ?? [])].at(-1)?.focus(); }, [draft.have]);
  const have = useMemo(() => draft.have.filter((h) => h.name.trim()).map((h) => ({ ...h, name: h.name.trim() })), [draft.have]);
  const ids = have.map((h) => { const m = foundOf(h)?.match; return m?.mapped ? m.map ?? m.id : null; });
  const [read, setRead] = useState(null);
  const words = draft.goal.trim();
  const things = JSON.stringify(have.map(({ name, condition, kind }) => ({ name, condition, ...(kind ? { kind } : {}) })));
  useEffect(() => { // what the words say of the parts: used, left out; where they say nothing it stays "not said"
    if (!live || !have.length || words.length < 2) { setRead(null); return undefined; }
    const stop = new AbortController();
    const wait = setTimeout(() => readWords(words, JSON.parse(things), stop.signal).then((got) => { if (!stop.signal.aborted) setRead(got.splice); }).catch(() => { /* then the person says it */ }), 350);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [words, things, live]); // eslint-disable-line react-hooks/exhaustive-deps
  const mine = useMemo(() => {
    const devices = have.map((h, i) => {
      const said = read?.devices.find((d) => d.name === h.name);
      const own = Object.entries(record.own).filter(([k]) => k.startsWith(`${h.name}/`)).map(([k, state]) => ({ module: k.slice(h.name.length + 1), by: "person", ...(state ? { state, says: "You took it.", from: "you" } : {}) }));
      return { ...(said ?? {}), name: h.name, map: said?.map ?? ids[i], modules: [...(said?.modules ?? []).filter((m) => !own.some((o) => o.module === m.module)), ...own] };
    });
    // what was joined to a thing that is no longer here goes with it, and so does a piece that only stood between such joins
    const joins = record.joins.filter((j) => !j.need || have.some((h) => j.need.startsWith(`${h.name}/`))); const names = (rowsHere, m) => rowsHere.some((j) => j.a === m.name || j.b === m.name);
    return { devices: devices.some((d) => d.modules.length) ? devices : [], made: record.made.filter((m) => !names(record.joins, m) || names(joins, m)), joins };
  }, [record, read, things, ids.join()]); // eslint-disable-line react-hooks/exhaustive-deps
  const maps = useMaps(ids);
  const build = useMemo(() => ({ request: { have }, maps: ids }), [have, ids.join()]); // eslint-disable-line react-hooks/exhaustive-deps
  const model = useMemo(() => spliceOf({ build, made: NOTHING, splice: mine, maps }), [build, mine, maps]);
  const asked = JSON.stringify([mine, have.map(({ name, kind }) => ({ name, kind }))]);
  useEffect(() => {
    if (!live || !have.length) { setFound(null); return undefined; }
    const stop = new AbortController();
    const wait = setTimeout(() => tryJoins(mine, have.map(({ name, kind }) => ({ name, ...(kind ? { kind } : {}) })), stop.signal).then((got) => { setFound(got); setWrong(""); }).catch((err) => { if (!stop.signal.aborted) setWrong(err.message); }), 300);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [asked, live]); // eslint-disable-line react-hooks/exhaustive-deps
  const rows = useMemo(() => joinRows(found), [found]);
  const join = rows.find((r) => r.key === chosen);
  const part = model.parts.find((p) => p.key === chosen);
  const device = model.devices.find((d) => d.key === chosen) ?? (part ? model.devices.find((d) => d.key === part.device) : null) ?? model.devices.find((d) => d.map && maps[d.map]);
  const open = model.devices.filter((d) => d.map && maps[d.map]);
  const take = (p, on, splice) => {
    const list = splice ? model.parts.filter((x) => x.device === p.key && splice.keep.includes(x.module)) : [p]; // for a splice p is the device
    const of = splice ? p : model.devices.find((d) => d.key === p.device);
    setRecord((r) => ({ ...r, own: { ...r.own, ...Object.fromEntries(list.map((x) => [`${of.name}/${x.module}`, on ? "used" : ""])) }, joins: on ? r.joins : r.joins.filter((j) => !list.some((x) => j.need?.startsWith(`${of.name}/${x.module}/`))) })); // what goes back takes its joins with it
    if (splice && !draft.goal.trim()) setDraft((d) => ({ ...d, goal: `Make this out of my ${of.name}: ${splice.function}.` }));
  };
  const joined = (row, s) => ({ a: s.name, b: row.need.part, need: row.need.key, state: s.state, says: s.why });
  const feed = (row, s) => setRecord((r) => ({ ...r, joins: [...r.joins.filter((j) => j.need !== row.need.key), joined(row, s)] }));
  const add = (piece) => setRecord((r) => ({ ...r, made: [...r.made.filter((m) => m.name !== piece.name), { ...piece, buy: true }] }));
  /** The one step HS names next: a piece goes in between, or a part is taken along; both are joined, and so is the supply it was worked out for. */
  const goOn = (next, tried) => setRecord((r) => {
    const put = (list, j) => [...list.filter((x) => x.need !== j.need), j]; const at = next.need.split("/"); const board = next.piece?.name ?? r.made.at(-1)?.name ?? "";
    const joins = put(tried ? put(r.joins, joined(tried.row, tried.source)) : r.joins, { a: board, b: at[1], need: next.need, state: "not_known", says: next.says ?? "" });
    return { ...r, joins, made: next.piece ? [...r.made.filter((m) => m.name !== next.piece.name), { ...next.piece, buy: true }] : r.made, own: next.module ? { ...r.own, [`${at[0]}/${next.module}`]: "used" } : r.own };
  });
  /** What HS says would happen if these two were joined; nothing is written down. */
  const attempt = (row, s) => tryJoins({ ...mine, joins: [...mine.joins.filter((j) => j.need !== row.need.key), joined(row, s)] }, have.map(({ name, kind }) => ({ name, ...(kind ? { kind } : {}) })));
  const path = pathOf({ made: NOTHING, model, faults: [], joins: rows });
  const start = (e) => go(e, mine.devices.length || mine.made.length || mine.joins.length ? { ...mine, by: Object.keys(record.own).length || mine.made.length || mine.joins.length ? "you and HS, from your words" : "HS, from your words" } : null).then((ok) => { if (ok) setRecord(EMPTY); });
  const taken = model.parts.filter((p) => p.fate === "used");
  const out = model.parts.filter((p) => p.fate === "out");
  const quotes = [...model.parts.filter((p) => p.quote).reduce((by, p) => by.set(p.quote, [...(by.get(p.quote) ?? []), `${p.name.toLowerCase()} ${FATES[p.fate]}`]), new Map())].map(([q, list]) => [q, list.join(", ")]);
  const path_ = <Path path={path} at={step} onStep={(k) => { setChosen(null); setStep(k === "joins" ? "joins" : "have"); }} off={["design", "checks", "build"]} />;
  return (
    <form className="bd-page bd-one dk dk-new" data-testid="new-project" onSubmit={start}>
      <PlaceHead><h1>{draft.after ? "A new version" : "New project"}</h1>{anything ? <button type="button" className="bd-link" disabled={busy} onClick={startOver}>Start over</button> : before && <button type="button" className="bd-link" onClick={() => { setDraft(before.draft); setRecord(before.record); setBefore(null); }}>Bring back what was here</button>}{ide.wide && path_}</PlaceHead>
      {!ide.wide && path_}
      <div className="dk-dock">
        {step === "joins" ? <JoinList rows={rows} chosen={chosen} onPick={(k) => setChosen((c) => (c === k ? null : k))} />
          : <section className="dk-list" aria-label="What you have"><h2 className="dk-list-head">What do you have, broken or not?</h2><div className="dk-list-body dk-have" ref={list}>
            {draft.have.map((h, i) => { const d = model.devices.find((x) => x.name === h.name.trim()); return <div key={i} className="dk-thing" data-on={device && d?.key === device.key || undefined}>
              <div>{d && <i className="dk-chip" style={chipStyle(d.colour)} aria-hidden="true">{d.letter}</i>}<input aria-label={`Thing ${i + 1}`} value={h.name} maxLength={160} disabled={busy} placeholder={i ? "Another thing" : "Broken inkjet printer"} onChange={(e) => setItem(i, "name", e.target.value)} onFocus={() => d && setChosen(d.key)} />
                {(draft.have.length > 1 || h.name) && <button type="button" aria-label={`Remove ${h.name || `thing ${i + 1}`}`} onClick={() => dropItem(i)}><Icon name="close" size={12} /></button>}</div>
              {h.name.trim() && <input aria-label={`Condition of thing ${i + 1}`} value={h.condition} maxLength={240} disabled={busy} placeholder="What works, what does not" onChange={(e) => setItem(i, "condition", e.target.value)} />}
              {h.measured && Object.keys(h.measured).length > 0 && <p className="dk-thing-says">You measured: {Object.entries(h.measured).map(([k, v]) => `${k} ${v}`).join(", ")}.</p>}
              {h.name.trim() && h.mending?.says && <p className="dk-thing-says dk-mending" data-worth={h.mending.worth}>{h.mending.says}</p>}
              {h.name.trim() && onMend && <button type="button" className="bd-link" onClick={() => onMend({ name: h.name.trim(), kind: h.kind, condition: h.condition })}>Try to mend it first</button>}
              <Salvaged found={h.name.trim() ? foundOf(h) : null} kinds={kinds} picked={h.kind} onKind={(kind) => setItem(i, "kind", kind)} />
              {d && <p className="dk-thing-says">{taken.filter((p) => p.device === d.key).map((p) => p.name).join(", ") || (d.map ? "Nothing taken out of it yet" : "")}</p>}</div>; })}
            <button type="button" className="bd-link dk-add" onClick={() => { adding.current = true; setDraft((d) => (d.have.length && !d.have.at(-1).name.trim() ? { ...d } : { ...d, have: [...d.have, { name: "", condition: "" }] })); }}>Add another thing</button></div></section>}
        <section className="dk-middle dk-paper" aria-label="The work">
          <div className="dk-goal"><label htmlFor="bd-goal">What should it do?</label><textarea ref={field} id="bd-goal" aria-label="What it should do" rows={4} value={draft.goal} disabled={busy} onChange={(e) => setDraft((d) => ({ ...d, goal: e.target.value }))}
            placeholder="Run the phone without its battery, from the adapter, with a fuse, a switch and a light." />{putBack && <p className="bd-quiet">{draft.goal.trim() ? "HS filled this in. " : "HS filled in what stands under What do you have. "}<button type="button" className="bd-link" onClick={putBack}>Put back what I wrote</button></p>}{draft.after && <p className="bd-quiet">This becomes a new version of the same project. <button type="button" className="bd-link" onClick={() => setDraft(({ after: _, ...d }) => d)}>Make it a project of its own</button></p>}
            {quotes.length > 0 && <ul className="dk-understood" aria-label="What HS read">{quotes.map(([q, list]) => <li key={q}><q>{q}</q><span>{list}</span></li>)}</ul>}</div>
          {open.length ? <Inside devices={open} maps={maps} parts={model.parts} rows={rows} chosen={chosen} onPick={setChosen} onTake={take} onJoin={(k) => { setStep("joins"); setChosen(k); }} onFeed={feed} onTry={attempt} onNext={goOn} runs={found?.runs} supplies={found?.supplies} fed={found?.fed} before={found?.before} /> : <div className="dk-inside"><MapList maps={known} title={have.length ? "HS has no map of what you named. These it knows from the inside" : "Devices HS knows from the inside"} /></div>}
        </section>
        <section className="dk-side bd-side" aria-label="What is chosen">
          {join ? <JoinSheet key={join.key} row={join} onClose={() => setChosen(null)} error={wrong} onPart={() => setRecord((r) => ({ ...r, joins: r.joins.filter((j) => j.need !== join.need.key) }))}
            onJoin={(s) => feed(join, s)} onAdd={add} />
            : part ? <PartSheet planned={false} part={part} model={model} faults={[]} steps={[]} joins={rows} onTake={take} onJoin={(k) => { setStep("joins"); setChosen(k); }} onPick={setChosen} onClose={() => setChosen(null)} onPanel={() => setStep("joins")} />
            : <div className="bd-side-body">
              {taken.length + mine.made.length + out.length > 0 && <h3>What it starts from</h3>}
              {taken.length + mine.made.length + out.length > 0 ? <ul className="dk-fates">{taken.map((p) => <li key={p.key}><button type="button" className="bd-link" onClick={() => setChosen(p.key)}>{p.name}</button><span>used</span></li>)}{out.map((p) => <li key={p.key}><button type="button" className="bd-link" onClick={() => setChosen(p.key)}>{p.name}</button><span>left out</span></li>)}{mine.made.map((m) => <li key={m.name}><span>{m.name}</span><button type="button" className="bd-link" onClick={() => setRecord((r) => ({ ...r, made: r.made.filter((x) => x.name !== m.name) }))}>Leave it out</button></li>)}</ul>
                : null}
              {rows.length > 0 && <p>{joinsSay(rows)}. <button type="button" className="bd-link" onClick={() => setStep("joins")}>See the joins</button></p>}
              <WorthLine goal={draft.goal} have={have} live={live} />
              <AskSettings {...{ draft, setDraft, designers, who, setWho, busy, live }} />
              <p className="bd-quiet">{!live ? "Start hs-serve to design something." : who === TOGETHER ? "The project opens at once, and you can say something at any time." : who === OWN ? "You get one line to paste. HS tests what comes back." : startAt ? `Every designer is used up. Your request is kept and starts by itself ${clock(startAt)}.` : `${takes ?? "It can take from half an hour to more than two hours."} You can watch it here, or leave.`}</p>
              {(error || wrong) && <p className="bd-error" role="alert">{error || wrong}</p>}
              <div className="dk-begin"><button type="submit" className="wb-btn is-primary" disabled={busy || !live || draft.goal.trim().length < 2}>{busy ? "Starting…" : who === OWN ? "Write the job" : who === TOGETHER ? "Begin" : "Design it"}</button>
                {live && !busy && draft.goal.trim().length < 2 ? <p className="dk-who">Say first what it should do.</p> : who === TOGETHER && live && <WhoWorks agents={agents} worker={worker} onWorker={setWorker} onAgents={askAgain} busy={busy} />}</div>
            </div>}
        </section>
      </div>
    </form>
  );
}
