import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./desk.css";
import { getBuyCheck, getJoins, getSizes, getSplice, getWiring, saveSplice, sayTo } from "./buildsApi.js";
import { Checks, FaultList, FaultSheet } from "./Checks.jsx";
import { Chip, PartList, Path } from "./DeskParts.jsx";
import { Icon } from "./icons.jsx";
import { Have, JoinList, joinRows, Joins, JoinSheet, KnownSoFar } from "./Joins.jsx";
import { Middle } from "./Middle.jsx";
import { Sizes } from "./Sizes.jsx";
import { StepList } from "./StepList.jsx";
import { LastSaid, Talk, useSession } from "./Talk.jsx";
import { Worth } from "./Worth.jsx";
import { readDone } from "./Guide.jsx";
import { drawnRows, leadsOf } from "./leads.js";
import { DeskContext } from "./deskContext.jsx";
import { DeviceSheet, PartSheet, useMaps } from "./Sheets.jsx";
import { brief, faultsOf, joinsOpen, joinsSay, pathOf, sourceView, spliceOf, stepsOf, toMend } from "./splice.js";

/** Which step of the way each page belongs to; the addresses of the old tabs still open what they showed. */
export const STEP_OF = { have: "have", joins: "joins", overview: "design", parts: "design", worth: "design", checks: "checks", tests: "checks", buy: "checks", steps: "build", sizes: "build", files: "build" };
const FIRST = { have: "have", joins: "joins", design: "overview", checks: "checks", build: "steps" };

/** How much is open, and the most serious of it in a few words. The whole text stands in one place, and this leads there. */
function OpenStrip({ faults, onFault, joins, onNeeds }) {
  const stops = faults.filter((f) => f.stops);
  const waits = faults.length - stops.length;
  if (!faults.length) return <div className="dk-open"><p className="dk-open-none">{joinsOpen(joins) ? <><button type="button" className="bd-link" onClick={onNeeds}>{joinsSay(joins)}</button>. No fault is written down yet.</> : "Nothing is noted as open. That is not a check."}</p></div>;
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
export function Desk({ build, made, title, standing, action, panels: given, panel, onPanel, onTools, onSaved, pictures = [], show, steps = [], guide, step: open = null, onStep, onAgain, foot, drawn, howFar, live = null, look = null, together = false, testing = false, onOpen }) {
  const [{ units, skins, facts }, setDrawn] = useState({ units: [], skins: {}, facts: {} });
  const setUnits = useCallback((keys, sizes, said) => setDrawn({ units: keys, skins: sizes ?? {}, facts: said ?? {} }), []);
  const [splice, setSplice] = useState(null);
  const [turn, setTurn] = useState(0); // goes up when whoever works on it has changed something
  const [session, look_] = useSession(build.id, () => { setTurn((n) => n + 1); onSaved?.(); });
  const [check, setCheck] = useState(null);
  const [wiring, setWiring] = useState(null);
  const [sizes, setSizesOf] = useState(null);
  const [want, setWant] = useState(null); // a way of the middle asked for from beside it
  const [chosen, setChosen] = useState(null);
  const at = STEP_OF[panel] ? panel : "overview";
  const step = STEP_OF[at];
  useEffect(() => {
    const stop = new AbortController();
    getSplice(build.id, stop.signal).then(setSplice).catch(() => { if (!stop.signal.aborted) setSplice({}); }); // an engine from before this has none
    getBuyCheck(build.id, stop.signal).then((s) => setCheck(s?.check && !s.changed ? s.check : null)).catch(() => {});
    if (made.project) getSizes(build.id, stop.signal).then((s) => setSizesOf(s?.sizes?.length ? s : null)).catch(() => {}); // most designs have no file of their sizes
    getWiring(build.id, stop.signal).then(setWiring).catch(() => {}); // an engine from before this has none
    return () => stop.abort();
  }, [build.id, live, turn, testing]);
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
  const faults = useMemo(() => faultsOf({ build, made, splice: splice ?? {}, model, check, wiring, judged: session?.judged }), [build, made, splice, model, check, wiring, session?.judged?.at]); // eslint-disable-line react-hooks/exhaustive-deps
  const source = useMemo(() => sourceView({ model, units, skins, splice: splice ?? {} }), [model, units, skins, splice]);
  const mounts = useMemo(() => stepsOf({ steps, splice: splice ?? {}, model }), [steps, splice, model]);
  const start = session?.since ?? (session?.says ?? []).filter((x) => x.kind === "state").at(-1)?.at;
  const began = start ? new Date(start * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }) : null;
  const did = readDone(guide);
  const done = steps.filter((s) => did.includes(s.title)).length;
  const written = useMemo(() => joinRows(found, model.listed), [found, model]);
  const leads = useMemo(() => leadsOf({ model, maps, facts, rows: written, sizes: skins }), [model, maps, facts, written, skins]);
  const rows = useMemo(() => [...written, ...drawnRows(leads)], [written, leads]);
  const fault = faults.find((f) => f.key === chosen);
  const join = rows.find((r) => r.key === chosen);
  const lit = useMemo(() => { const own = join && leads.filter((l) => l.key === join.key || join.leads?.includes(l.key)); return own?.length ? own.map((l) => ({ ...l, quiet: false })) : leads; }, [join, leads]); // of a chosen join only its own lead
  const path = pathOf({ made, model, faults, joins: rows, stepCount: steps.length, stepsDone: done, check });
  const part = model.parts.find((p) => p.key === chosen);
  const device = model.devices.find((d) => d.key === chosen);
  const pick = useCallback((key) => setChosen((c) => (c === key ? null : key)), []);
  const [wide, setWide] = useState(false); // the 3D has the whole window; a click on a part brings the lists back
  useEffect(() => {
    const key = (e) => { if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable) return; if (e.key === "f" || e.key === "F") setWide((w) => !w); else if (e.key === "Escape") setWide(false); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const pickUnit = useCallback((unit) => { const part = unit ? model.of(unit)?.part ?? null : null; setChosen(part); if (part) setWide(false); }, [model]);
  const goTo = (key) => { setChosen(null); onPanel(key); };

  const paint = useMemo(() => {
    const of = (keys) => new Set(units.filter((u) => { const m = model.of(u); return m && (keys.has(m.part) || keys.has(m.device)); }));
    const ends = join?.lines ? new Set([...model.parts.filter((p) => p.number && join.lines.includes(p.number)), ...model.devices.filter((d) => join.lines.includes(d.name) || d.id && join.lines.includes(d.id))].map((x) => x.key)) : join && new Set(join.on.filter(Boolean).flatMap((name) => { const d = model.devices.find((x) => x.name === join.on[0]); return model.parts.filter((p) => p.name === name || p.device === d?.key && p.module && name.toLowerCase().startsWith(p.name.toLowerCase()) || join.join && !join.need && p.name.toLowerCase().startsWith(name.toLowerCase())).map((p) => p.key).concat(join.join && !join.need ? model.devices.filter((x) => x.name === name).map((x) => x.key) : []); }));
    const one = fault ? new Set() : join?.units ? new Set(join.units) : ends ? of(ends) : chosen ? of(new Set([chosen])) : new Set();
    const wrong = fault ? of(new Set(fault.on)) : !chosen && step === "checks" ? of(new Set(faults.filter((f) => f.stops).flatMap((f) => f.on))) : new Set();
    const now = step === "build" && at === "steps" && open >= 0 && mounts.size ? open : null;
    const mounted = (n) => of(new Set([...mounts].filter(([, k]) => n(k)).map(([key]) => key)));
    return { colourOf: model.colourOf, chosen: one.size || now == null ? one : mounted((k) => k === now), bad: wrong, later: now == null ? null : mounted((k) => k > now) };
  }, [model, units, chosen, join, fault, step, at, open, mounts, faults]);

  const panels = [["have", "Old devices", <Have model={model} onPick={setChosen} chip={Chip} />], ["joins", "Joins", <Joins found={found} rows={rows} />], ["checks", "Checks", <Checks judged={session?.judged} faults={faults} check={check} wiring={wiring} bill={made.parts?.bill} made={made} rows={rows} onPanel={goTo} onStep={(k) => goTo(FIRST[k])} onPick={setChosen} onMend={session?.who && session.state !== "working" && toMend(faults) ? () => sayTo(build.id, toMend(faults)).then(() => look_()).catch((err) => setError(err.message)) : null} />], ...given, ["worth", "Worth", <Worth key="w" id={build.id} turn={turn} onParts={() => goTo("parts")} onAsk={live == null && session?.state !== "working" ? (text) => sayTo(build.id, text).then(() => look_()) : null} />], ...(sizes ? [["sizes", "Sizes", <Sizes key="s" id={build.id} found={sizes} onVersion={onOpen} />]] : [])];
  const side = useRef(null);
  useEffect(() => { if (chosen && window.matchMedia?.("(max-width: 900px)").matches) side.current?.scrollIntoView?.({ block: "start", behavior: "smooth" }); }, [chosen]); // on a phone it stands under the model
  const mine = panels.filter(([k]) => STEP_OF[k] === step);
  const now = mine.find(([k]) => k === at) ?? mine[0] ?? [at, "", <p key="none">{live != null ? "There is nothing here yet. It comes with the design." : "There is nothing here."}</p>];
  const desk = useMemo(() => ({ model, faults, pick: setChosen }), [model, faults]);
  const confirm = () => saveSplice(build.id, { ...splice, confirmed: new Date().toISOString().slice(0, 10) }).then(setSplice);
  const toStep = (n) => { setChosen(null); onStep?.(n); };
  return (
    <DeskContext.Provider value={desk}><div className="bd-page bd-one dk" data-testid="project" data-panel={at} data-chosen={chosen ? "" : undefined} data-wide={wide ? "" : undefined}>
      <header className="bd-head"><h1>{title}</h1>{action}{session?.state === "working" ? <span className="bd-standing is-running">{session.who?.say ?? "Somebody"} is at work{began ? `, since ${began}` : ""}</span> : standing}</header>
      <Path path={path} at={step} onStep={(k) => goTo(FIRST[k])} onTools={onTools} />
      <div className="dk-dock">
        {step === "build" ? <StepList steps={steps} done={did} at={open} panel={at} files={made.files.length} edits={made.files.filter((f) => f.edits).length} sizes={Boolean(sizes)} onAgain={onAgain} onStep={(n) => { setChosen(null); onStep(n); }} onPanel={(k) => (k === "shape" ? setWant({ way: "edit" }) : goTo(k))} />
          : step === "checks" ? <FaultList faults={faults} chosen={chosen} onPick={pick} /> : step === "joins" ? <JoinList rows={rows} chosen={chosen} onPick={pick} /> : <PartList model={model} faults={faults} chosen={chosen} onPick={pick} />}
        <section className="dk-middle" aria-label="What it looks like"><Middle build={build} made={made} pictures={pictures} show={show} paint={paint} onPick={pickUnit} onUnits={setUnits} source={source} onSaved={onSaved} drawn={drawn} howFar={together ? <KnownSoFar goal={build.request.goal} rows={rows} bought={made?.buy_instead} onPick={(k) => { onPanel("joins"); setChosen(k); }} /> : howFar} want={want} look={look} leads={lit} joins={step === "joins"} wide={wide} onWide={setWide} /></section>
        <section ref={side} className="dk-side bd-side" aria-label="About this project">
          {fault ? <FaultSheet fault={fault} model={model} onPick={setChosen} onClose={() => setChosen(null)} onPanel={goTo} /> : join ? <JoinSheet key={join.key} row={join} busy={busy} error={error} onClose={() => setChosen(null)} onPart={() => write({ joins: (splice.joins ?? []).filter((j) => j.need !== join.need.key) })}
            onJoin={(s) => write({ joins: [...(splice.joins ?? []), { a: s.name, b: join.need.part, need: join.need.key, state: s.state, says: s.why }] })}
            onAdd={(piece) => write({ made: [...(splice.made ?? []), { ...piece, buy: true }] })} />
            : part ? <PartSheet onTake={take} busy={busy} part={part} model={model} faults={faults} step={mounts.get(part.key)} steps={steps} joins={rows} onJoin={(key) => { onPanel("joins"); setChosen(key); }} onStep={toStep} onPick={setChosen} onClose={() => setChosen(null)} onPanel={goTo} />
            : device ? <DeviceSheet key={device.key} device={device} model={model} record={splice} onConfirm={confirm} onTake={take} busy={busy} error={error} onPanel={goTo} faults={faults} onPick={setChosen} onClose={() => setChosen(null)} />
            : <>
              {mine.length > 1 && <div className="bd-side-tabs" role="tablist" aria-label="This step">{mine.map(([k, name]) => <button key={k} type="button" role="tab" id={`bd-tab-${k}`} aria-selected={k === now[0]} aria-controls="bd-side-panel" onClick={() => onPanel(k)}>{name}</button>)}</div>}
              <div className="bd-side-body" id="bd-side-panel" key={now[0]} role={mine.length > 1 ? "tabpanel" : undefined} aria-labelledby={mine.length > 1 ? `bd-tab-${now[0]}` : undefined} tabIndex={0}>
                <h2 className="sr-only">{now[1]}</h2>{now[0] === "overview" && <LastSaid session={session} />}{now[2]}{now[0] === "overview" && <LastSaid old session={session} now={made.parts?.bill?.total_ntd} />}{foot && <p className="bd-boundary">{foot}</p>}</div></>}
        </section>
      </div>
      <Talk id={build.id} testing={testing} session={session} look={look_} answer={made?.buy_instead?.answer} about={part ? { kind: "part", key: part.key, name: part.name } : device ? { kind: "device", key: device.key, name: device.name } : join ? { kind: "join", key: join.key, name: join.title } : fault ? { kind: "fault", key: fault.key, name: fault.says } : null}
        onKept={onOpen} onAbout={(name) => { const x = model.parts.find((p) => p.name === name) ?? model.devices.find((d) => d.name === name); if (x) setChosen(x.key); }} onStopped={onSaved} />
      <OpenStrip joins={rows} onNeeds={() => goTo("joins")} faults={faults} onFault={(f) => { onPanel("checks"); setChosen(f.key); }} />
    </div></DeskContext.Provider>
  );
}
