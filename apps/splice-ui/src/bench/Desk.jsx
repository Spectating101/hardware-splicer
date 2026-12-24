import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./desk.css";
import { getBuyCheck, getJoins, getSplice, getWiring, saveSplice } from "./buildsApi.js";
import { Checks, FaultList, FaultSheet } from "./Checks.jsx";
import { Icon } from "./icons.jsx";
import { Have, JoinList, joinRows, Joins, JoinSheet } from "./Joins.jsx";
import { Middle } from "./Middle.jsx";
import { StepList } from "./StepList.jsx";
import { readDone } from "./Guide.jsx";
import { DeskContext } from "./deskContext.jsx";
import { DeviceSheet, PartSheet, useMaps } from "./Sheets.jsx";
import { brief, FATES, faultsOf, pathOf, spliceOf, stepsOf } from "./splice.js";

const STATE = { done: "done", open: "open", fault: "fault known", none: "not begun" };
/** Which step of the way each page belongs to; the addresses of the old tabs still open what they showed. */
export const STEP_OF = { have: "have", joins: "joins", overview: "design", parts: "design", checks: "checks", tests: "checks", buy: "checks", steps: "build", files: "build" };
const FIRST = { have: "have", joins: "joins", design: "overview", checks: "checks", build: "steps" };

/** A device's colour, and its letter for whoever cannot tell the colours apart. */
export function Chip({ device, from }) {
  return <i className={`dk-chip${device ? "" : ` is-${from}`}`} style={device ? { background: device.colour } : undefined} aria-hidden="true">{device?.letter}</i>;
}

function Path({ path, at, onStep, onTools }) {
  return <nav className="dk-path" aria-label="The five steps"><ol>{path.map((s, i) => <li key={s.key}>
    <button type="button" aria-current={s.key === at ? "step" : undefined} data-state={s.state} onClick={() => onStep(s.key)}>
      <span className="dk-mark" aria-hidden="true">{s.state === "done" ? <Icon name="tick" size={12} /> : s.state === "fault" ? "!" : ""}</span>
      <span className="dk-step"><strong>{i + 1} {s.name}</strong><small>{s.says}</small></span><span className="sr-only">, {STATE[s.state]}</span></button></li>)}</ol>
    {onTools && <button type="button" className="dk-tools" onClick={onTools}><Icon name="tool" size={14} /> Expert tools</button>}</nav>;
}

function PartList({ model, faults, chosen, onPick }) {
  const [find, setFind] = useState("");
  const said = find.trim().toLowerCase();
  const bad = useMemo(() => new Map([...faults].sort((a, b) => a.stops - b.stops).flatMap((f) => f.on.map((k) => [k, f.stops]))), [faults]);
  const rows = (g) => g.parts.filter((p) => !said || p.name.toLowerCase().includes(said));
  return (
    <section className="dk-list" aria-label="Parts">
      <label className="dk-find"><Icon name="search" size={14} /><input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a part" aria-label="Find a part" /></label>
      <div className="dk-list-body">{model.groups.map((g) => { const list = rows(g); if (said && !list.length) return null;
        const line = (p) => <li key={p.key}><button type="button" aria-pressed={chosen === p.key} data-drawn={p.bodies.length || p.fate ? "" : undefined} data-fate={p.fate} onClick={() => onPick(p.key)}>
          <span>{p.name}</span>{p.fate && <small>{FATES[p.fate] ?? FATES.unsaid}</small>}{p.qty > 1 && <small>{p.qty}</small>}{bad.has(p.key) && <b data-stops={bad.get(p.key) || undefined} title="Something is open on this part">!</b>}</button></li>;
        if (g.device) {
          const main = list.filter((p) => !p.inside);
          const outside = list.filter((p) => p.inside);
          return <div key={g.key} className="dk-group">
            <button type="button" className="dk-group-head" aria-pressed={chosen === g.key} onClick={() => onPick(g.key)}><Chip device={g.device} /><strong>{g.title}</strong>{bad.has(g.key) && <b data-stops={bad.get(g.key) || undefined}>!</b>}</button>
            {main.length > 0 ? <ul>{main.map(line)}</ul> : <p className="dk-none">{g.device.map ? "No part taken out of it yet" : "No map of it: what is inside is not known"}</p>}
            {outside.length > 0 && <details open={Boolean(said) || outside.some((p) => p.key === chosen) || undefined}><summary className="dk-more">In the 3D model <small>{outside.length}</small></summary><ul>{outside.map(line)}</ul></details>}</div>;
        }
        const head = <><Chip from={g.key} /><strong>{g.title}</strong><small>{g.parts.length}</small></>;
        const fold = (g.key === "own" || g.key === "none") && !said;
        return <div key={g.key} className="dk-group">{fold ? <details><summary className="dk-group-head">{head}</summary><ul>{list.map(line)}</ul></details> : <><h3 className="dk-group-head">{head}</h3><ul>{list.map(line)}</ul></>}</div>; })}</div>
    </section>
  );
}

/** How much is open, and the most serious of it in a few words. The whole text stands in one place, and this leads there. */
function OpenStrip({ faults, onFault }) {
  const stops = faults.filter((f) => f.stops);
  const waits = faults.length - stops.length;
  if (!faults.length) return <div className="dk-open"><p className="dk-open-none">Nothing is noted as open. That is not a check.</p></div>;
  return (
    <div className="dk-open"><button type="button" className="dk-open-head" onClick={() => onFault(stops[0] ?? faults[0])}>
      <strong>{stops.length ? `${stops.length} to settle` : "No fault that stops it is written down"}</strong>{waits > 0 && <span>{waits} can wait</span>}
      {stops[0] && <em>First: {brief(stops[0].says)}</em>}<Icon name="chevron" size={14} /></button></div>
  );
}

/**
 * The one screen of a project. The 3D work stands in the middle; the five steps along the top change what the list holds and what the
 * middle lights up; what is chosen is told on the right; what is open stands at the foot. ``panels`` is [[key, name, content]].
 */
export function Desk({ build, made, title, standing, action, panels: given, panel, onPanel, onTools, onSaved, pictures = [], show, steps = [], guide, step: open = null, onStep, onAgain, foot, drawn, howFar }) {
  const [units, setUnits] = useState([]);
  const [splice, setSplice] = useState(null);
  const [check, setCheck] = useState(null);
  const [wiring, setWiring] = useState(null);
  const [want, setWant] = useState(null); // a way of the middle asked for from beside it
  const [chosen, setChosen] = useState(null);
  const at = STEP_OF[panel] ? panel : "overview";
  const step = STEP_OF[at];
  useEffect(() => {
    const stop = new AbortController();
    getSplice(build.id, stop.signal).then(setSplice).catch(() => { if (!stop.signal.aborted) setSplice({}); }); // an engine from before this has none
    getBuyCheck(build.id, stop.signal).then((s) => setCheck(s?.check && !s.changed ? s.check : null)).catch(() => {});
    getWiring(build.id, stop.signal).then(setWiring).catch(() => {}); // an engine from before this has none
    return () => stop.abort();
  }, [build.id]);
  const [found, setFound] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { // held against the maps again whenever the record changes
    if (!splice) return undefined;
    const stop = new AbortController();
    getJoins(build.id, stop.signal).then(setFound).catch(() => {});
    return () => stop.abort();
  }, [build.id, splice]);
  const write = async (more) => { setBusy(true); setError(""); try { setSplice(await saveSplice(build.id, { ...splice, ...more })); } catch (err) { setError(err.message); } finally { setBusy(false); } };
  /** A part out of an old device goes into the design, or back. What it needs turns up in the joins. */
  const take = (p, on) => { const d = model.devices.find((x) => x.key === p.device); const rest = (splice.taken ?? []).filter((t) => !(t.module === p.module && t.device === d.name)); write({ taken: on ? [...rest, { name: p.name, map: p.map, module: p.module, device: d.name }] : rest }).then(() => setChosen(on ? null : p.device)).then(() => on && setChosen(p.device)); };
  const maps = useMaps([...(splice?.devices ?? []).map((d) => d.map), ...(build.maps ?? [])]);
  const model = useMemo(() => spliceOf({ build, made, splice: splice ?? {}, units, maps }), [build, made, splice, units, maps]);
  const faults = useMemo(() => faultsOf({ build, made, splice: splice ?? {}, model, check, wiring }), [build, made, splice, model, check, wiring]);
  const mounts = useMemo(() => stepsOf({ steps, splice: splice ?? {}, model }), [steps, splice, model]);
  const did = readDone(guide);
  const done = steps.filter((s) => did.includes(s.title)).length;
  const rows = useMemo(() => joinRows(found), [found]);
  const fault = faults.find((f) => f.key === chosen);
  const join = rows.find((r) => r.key === chosen);
  const path = pathOf({ made, model, faults, joins: rows, stepCount: steps.length, stepsDone: done, check });
  const part = model.parts.find((p) => p.key === chosen);
  const device = model.devices.find((d) => d.key === chosen);
  const pick = useCallback((key) => setChosen((c) => (c === key ? null : key)), []);
  const pickUnit = useCallback((unit) => setChosen(unit ? model.of(unit)?.part ?? null : null), [model]);
  const goTo = (key) => { setChosen(null); onPanel(key); };

  const paint = useMemo(() => {
    const of = (keys) => new Set(units.filter((u) => { const m = model.of(u); return m && (keys.has(m.part) || keys.has(m.device)); }));
    const ends = join && new Set(join.on.filter(Boolean).flatMap((name) => { const d = model.devices.find((x) => x.name === join.on[0]); return model.parts.filter((p) => p.name === name || p.device === d?.key && p.module && name.toLowerCase().startsWith(p.name.toLowerCase())).map((p) => p.key); }));
    const one = fault ? new Set() : ends ? of(ends) : chosen ? of(new Set([chosen])) : new Set();
    const wrong = fault ? of(new Set(fault.on)) : !chosen && step === "checks" ? of(new Set(faults.filter((f) => f.stops).flatMap((f) => f.on))) : new Set();
    const now = step === "build" && at === "steps" && open >= 0 && mounts.size ? open : null;
    const mounted = (n) => of(new Set([...mounts].filter(([, k]) => n(k)).map(([key]) => key)));
    return { colourOf: model.colourOf, chosen: one.size || now == null ? one : mounted((k) => k === now), bad: wrong, later: now == null ? null : mounted((k) => k > now) };
  }, [model, units, chosen, join, fault, step, at, open, mounts, faults]);

  const panels = [["have", "Old devices", <Have model={model} onPick={setChosen} chip={Chip} />], ["joins", "Joins", <Joins found={found} rows={rows} />], ["checks", "Checks", <Checks faults={faults} check={check} wiring={wiring} bill={made.parts?.bill} made={made} rows={rows} onPanel={goTo} onStep={(k) => goTo(FIRST[k])} />], ...given];
  const side = useRef(null);
  useEffect(() => { if (chosen && window.matchMedia?.("(max-width: 900px)").matches) side.current?.scrollIntoView?.({ block: "start", behavior: "smooth" }); }, [chosen]); // on a phone it stands under the model
  const mine = panels.filter(([k]) => STEP_OF[k] === step);
  const now = mine.find(([k]) => k === at) ?? mine[0];
  const desk = useMemo(() => ({ model, faults, pick: setChosen }), [model, faults]);
  const confirm = () => saveSplice(build.id, { ...splice, confirmed: new Date().toISOString().slice(0, 10) }).then(setSplice);
  const toStep = (n) => { setChosen(null); onStep?.(n); };
  return (
    <DeskContext.Provider value={desk}><div className="bd-page bd-one dk" data-testid="project" data-panel={at} data-chosen={chosen ? "" : undefined}>
      <header className="bd-head"><h1>{title}</h1>{action}{standing}</header>
      <Path path={path} at={step} onStep={(k) => goTo(FIRST[k])} onTools={onTools} />
      <div className="dk-dock">
        {step === "build" ? <StepList steps={steps} done={did} at={open} panel={at} files={made.files.length} edits={made.files.filter((f) => f.edits).length} onAgain={onAgain} onStep={(n) => { setChosen(null); onStep(n); }} onPanel={(k) => (k === "shape" ? setWant({ way: "edit" }) : goTo(k))} />
          : step === "checks" ? <FaultList faults={faults} chosen={chosen} onPick={pick} /> : step === "joins" ? <JoinList rows={rows} chosen={chosen} onPick={pick} /> : <PartList model={model} faults={faults} chosen={chosen} onPick={pick} />}
        <section className="dk-middle" aria-label="What it looks like"><Middle build={build} made={made} pictures={pictures} show={show} paint={paint} onPick={pickUnit} onUnits={setUnits} onSaved={onSaved} drawn={drawn} howFar={howFar} devices={model.devices} want={want} /></section>
        <section ref={side} className="dk-side bd-side" aria-label="About this project">
          {fault ? <FaultSheet fault={fault} model={model} onPick={setChosen} onClose={() => setChosen(null)} onPanel={goTo} /> : join ? <JoinSheet key={join.key} row={join} busy={busy} error={error} onClose={() => setChosen(null)} onPart={() => write({ joins: (splice.joins ?? []).filter((j) => j.need !== join.need.key) })}
            onJoin={(s) => write({ joins: [...(splice.joins ?? []), { a: s.name, b: join.need.part, need: join.need.key, state: s.state, says: s.why }] })}
            onAdd={(piece) => write({ made: [...(splice.made ?? []), { ...piece, buy: true }] })} />
            : part ? <PartSheet onTake={take} busy={busy} part={part} model={model} faults={faults} step={mounts.get(part.key)} steps={steps} joins={rows} onJoin={(key) => { onPanel("joins"); setChosen(key); }} onStep={toStep} onPick={setChosen} onClose={() => setChosen(null)} onPanel={goTo} />
            : device ? <DeviceSheet key={device.key} device={device} model={model} record={splice} onConfirm={confirm} onTake={take} busy={busy} error={error} onPanel={goTo} faults={faults} onPick={setChosen} onClose={() => setChosen(null)} />
            : <>
              {mine.length > 1 && <div className="bd-side-tabs" role="tablist" aria-label="This step">{mine.map(([k, name]) => <button key={k} type="button" role="tab" id={`bd-tab-${k}`} aria-selected={k === now[0]} aria-controls="bd-side-panel" onClick={() => onPanel(k)}>{name}</button>)}</div>}
              <div className="bd-side-body" id="bd-side-panel" key={now[0]} role={mine.length > 1 ? "tabpanel" : undefined} aria-labelledby={mine.length > 1 ? `bd-tab-${now[0]}` : undefined} tabIndex={0}>
                <h2 className="sr-only">{now[1]}</h2>{now[2]}{foot && <p className="bd-boundary">{foot}</p>}</div></>}
        </section>
      </div>
      <OpenStrip faults={faults} onFault={(f) => { onPanel("checks"); setChosen(f.key); }} />
    </div></DeskContext.Provider>
  );
}
