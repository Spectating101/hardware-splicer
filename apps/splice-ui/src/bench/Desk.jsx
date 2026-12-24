import { useCallback, useEffect, useMemo, useState } from "react";
import "./desk.css";
import { getBuyCheck, getSplice } from "./buildsApi.js";
import { Icon } from "./icons.jsx";
import { Have, Joins } from "./Joins.jsx";
import { Middle } from "./Middle.jsx";
import { readDone } from "./Guide.jsx";
import { DeviceSheet, PartSheet } from "./Sheets.jsx";
import { faultsOf, pathOf, spliceOf, stepsOf } from "./splice.js";

const STATE = { done: "done", open: "open", fault: "fault known", none: "not begun" };
/** Which step of the way each page belongs to; the addresses of the old tabs still open what they showed. */
export const STEP_OF = { have: "have", joins: "joins", overview: "design", parts: "design", tests: "checks", buy: "checks", steps: "build", files: "build" };
const FIRST = { have: "have", joins: "joins", design: "overview", checks: "tests", build: "steps" };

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
        const folded = g.key === "own" || g.key === "none";
        const inner = <ul>{list.map((p) => <li key={p.key}><button type="button" aria-pressed={chosen === p.key} data-drawn={p.bodies.length ? "" : undefined} onClick={() => onPick(p.key)}>
          <span>{p.name}</span>{p.qty > 1 && <small>{p.qty}</small>}{bad.has(p.key) && <b data-stops={bad.get(p.key) || undefined} title="Something is open on this part">!</b>}</button></li>)}</ul>;
        return <div key={g.key} className="dk-group">
          {g.device ? <button type="button" className="dk-group-head" aria-pressed={chosen === g.key} onClick={() => onPick(g.key)}><Chip device={g.device} /><strong>{g.title}</strong>{bad.has(g.key) && <b data-stops={bad.get(g.key) || undefined}>!</b>}</button>
            : folded && !said ? null : <h3 className="dk-group-head"><Chip from={g.key} /><strong>{g.title}</strong><small>{g.parts.length}</small></h3>}
          {folded && !said ? <details><summary className="dk-group-head"><Chip from={g.key} /><strong>{g.title}</strong><small>{g.parts.length}</small></summary>{inner}</details> : g.device && !list.length ? <p className="dk-none">No part taken out of it yet</p> : inner}</div>; })}</div>
    </section>
  );
}

function OpenStrip({ faults, onFault }) {
  const [open, setOpen] = useState(false);
  const stops = faults.filter((f) => f.stops);
  const waits = faults.filter((f) => !f.stops);
  if (!faults.length) return <div className="dk-open"><p className="dk-open-none">Nothing is noted as open. That is not a check.</p></div>;
  return (
    <section className="dk-open" data-open={open || undefined} aria-label="What is open">
      <button type="button" className="dk-open-head" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <strong>{stops.length ? `${stops.length} to settle` : "Nothing stops it"}</strong>{waits.length > 0 && <span>{waits.length} open that can wait</span>}
        {!open && stops[0] && <em>{stops[0].says}</em>}<Icon name="chevron" size={14} className={open ? "is-down" : "is-up"} /></button>
      {open && <ul>{[...stops, ...waits].map((f) => <li key={f.key} data-stops={f.stops || undefined}><button type="button" onClick={() => { onFault(f); setOpen(false); }}><i aria-hidden="true" /><span>{f.says}</span><small>{f.by}</small></button></li>)}</ul>}
    </section>
  );
}

/**
 * The one screen of a project. The 3D work stands in the middle; the five steps along the top change what the list holds and what the
 * middle lights up; what is chosen is told on the right; what is open stands at the foot. ``panels`` is [[key, name, content]].
 */
export function Desk({ build, made, title, standing, action, panels: given, panel, onPanel, onTools, onSaved, pictures = [], show, steps = [], guide, onStep, foot, drawn, howFar }) {
  const [units, setUnits] = useState([]);
  const [splice, setSplice] = useState(null);
  const [check, setCheck] = useState(null);
  const [chosen, setChosen] = useState(null);
  const at = STEP_OF[panel] ? panel : "overview";
  const step = STEP_OF[at];
  useEffect(() => {
    const stop = new AbortController();
    getSplice(build.id, stop.signal).then(setSplice).catch(() => { if (!stop.signal.aborted) setSplice({}); }); // an engine from before this has none
    getBuyCheck(build.id, stop.signal).then((s) => setCheck(s?.check && !s.changed ? s.check : null)).catch(() => {});
    return () => stop.abort();
  }, [build.id]);
  const model = useMemo(() => spliceOf({ build, made, splice: splice ?? {}, units }), [build, made, splice, units]);
  const faults = useMemo(() => faultsOf({ build, made, splice: splice ?? {}, model, check }), [build, made, splice, model, check]);
  const mounts = useMemo(() => stepsOf({ steps, splice: splice ?? {}, model }), [steps, splice, model]);
  const done = steps.filter((s) => readDone(guide).includes(s.title)).length;
  const path = pathOf({ made, model, faults, joins: splice?.joins ?? [], stepCount: steps.length, stepsDone: done, check });
  const part = model.parts.find((p) => p.key === chosen);
  const device = model.devices.find((d) => d.key === chosen);
  const pick = useCallback((key) => setChosen((c) => (c === key ? null : key)), []);
  const pickUnit = useCallback((unit) => setChosen(unit ? model.of(unit)?.part ?? null : null), [model]);
  const goTo = (key) => { setChosen(null); onPanel(key); };

  const paint = useMemo(() => {
    const of = (keys) => new Set(units.filter((u) => { const m = model.of(u); return m && (keys.has(m.part) || keys.has(m.device)); }));
    const one = chosen ? of(new Set([chosen])) : new Set();
    const wrong = step === "checks" ? of(new Set(faults.filter((f) => f.stops).flatMap((f) => f.on))) : new Set();
    return { colourOf: model.colourOf, chosen: one, bad: wrong, pale: one.size ? null : wrong.size ? wrong : null };
  }, [model, units, chosen, step, faults]);

  const panels = [["have", "Old devices", <Have model={model} onPick={setChosen} chip={Chip} />], ["joins", "Joins", <Joins joins={splice?.joins ?? []} />], ...given];
  const mine = panels.filter(([k]) => STEP_OF[k] === step);
  const now = mine.find(([k]) => k === at) ?? mine[0];
  const toStep = (n) => { setChosen(null); onStep?.(n); };
  return (
    <div className="bd-page bd-one dk" data-testid="project" data-panel={at} data-chosen={chosen ? "" : undefined}>
      <header className="bd-head"><h1>{title}</h1>{action}{standing}</header>
      <Path path={path} at={step} onStep={(k) => goTo(FIRST[k])} onTools={onTools} />
      <div className="dk-dock">
        <PartList model={model} faults={faults} chosen={chosen} onPick={pick} />
        <section className="dk-middle" aria-label="What it looks like"><Middle build={build} made={made} pictures={pictures} show={show} paint={paint} onPick={pickUnit} onUnits={setUnits} onSaved={onSaved} drawn={drawn} howFar={howFar} devices={model.devices} /></section>
        <section className="dk-side bd-side" aria-label="About this project">
          {part ? <PartSheet part={part} model={model} faults={faults} step={mounts.get(part.key)} steps={steps} joins={splice?.joins ?? []} onStep={toStep} onPick={setChosen} onClose={() => setChosen(null)} onPanel={goTo} />
            : device ? <DeviceSheet key={device.key} device={device} model={model} faults={faults} onPick={setChosen} onClose={() => setChosen(null)} />
            : <>
              {mine.length > 1 && <div className="bd-side-tabs" role="tablist" aria-label="This step">{mine.map(([k, name]) => <button key={k} type="button" role="tab" id={`bd-tab-${k}`} aria-selected={k === now[0]} aria-controls="bd-side-panel" onClick={() => onPanel(k)}>{name}</button>)}</div>}
              <div className="bd-side-body" id="bd-side-panel" key={now[0]} role={mine.length > 1 ? "tabpanel" : undefined} aria-labelledby={mine.length > 1 ? `bd-tab-${now[0]}` : undefined} tabIndex={0}>
                <h2 className="sr-only">{now[1]}</h2>{now[2]}{foot && <p className="bd-boundary">{foot}</p>}</div></>}
        </section>
      </div>
      <OpenStrip faults={faults} onFault={(f) => { if (f.on.length) setChosen(f.on[0]); else goTo(f.step === "open" ? "overview" : f.step ?? "tests"); }} />
    </div>
  );
}
