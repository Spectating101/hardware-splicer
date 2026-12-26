import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./desk.css";
import { useSilence } from "./answering.js";
import { getBoard, getBuyCheck, getCircuits, getJoins, getSizes, getSplice, getWiring, saveSplice, sayTo, whoWorks } from "./buildsApi.js";
import { Bay } from "./Bay.jsx";
import { Checks, FaultList, FaultSheet, FaultTable } from "./Checks.jsx";
import { FileTree } from "./FileTree.jsx";
import { InSide, InStatus, InTitle, Tabs, useIde } from "./ide.jsx";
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
import { Do, Figures, save } from "./AtAGlance.jsx";
import { Compare } from "./Compare.jsx";
import { CircuitDock, CircuitSheet } from "./Circuit.jsx";
import { bodiesOf, chosenIn, copperOf, keyOf, lineOf, refsOf } from "./circuit.js";
import { rowsOf, shoppingList } from "./lists.js";
import { DeviceSheet, PartSheet, useMaps } from "./Sheets.jsx";
import { brief, faultsOf, joinsOpen, joinsSay, pathOf, sourceView, spliceOf, stepsOf, toMend } from "./splice.js";

/** Which step of the way each page belongs to; the addresses of the old tabs still open what they showed. */
export const STEP_OF = { have: "have", joins: "joins", overview: "design", parts: "design", worth: "design", compare: "design", circuit: "design", checks: "checks", tests: "checks", buy: "checks", steps: "build", sizes: "build", files: "build" };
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

// where the pages of a project stand in the workbench: tables and papers over the work, what one keeps an eye on in the dock, the rest beside it
const OVER = ["parts", "worth", "buy", "compare", "files"];
const BESIDE = { have: "have", joins: "joins", design: "overview", checks: "checks", build: "steps" };

/**
 * The one screen of a project. The 3D work stands in the middle; the five steps along the top change what the list holds and what the
 * middle lights up; what is chosen is told on the right; what is open stands at the foot. ``panels`` is [[key, name, content]].
 */
export function Desk({ build, made, title, standing, action, panels: given, panel, onPanel, onTools, onSaved, pictures = [], show, steps = [], guide, step: open = null, onStep, onAgain, foot, drawn, howFar, live = null, look = null, together = false, testing = false, onOpen, paper = null, onRead, versions = [], notice = null, bundle = null }) {
  const ide = useIde();
  const [{ units, skins, facts }, setDrawn] = useState({ units: [], skins: {}, facts: {} });
  const setUnits = useCallback((keys, sizes, said) => setDrawn({ units: keys, skins: sizes ?? {}, facts: said ?? {} }), []);
  const [splice, setSplice] = useState(null);
  const [turn, setTurn] = useState(0); // goes up when whoever works on it has changed something
  const [session, look_] = useSession(build.id, () => { setTurn((n) => n + 1); onSaved?.(); });
  const [check, setCheck] = useState(null);
  const [wiring, setWiring] = useState(null);
  const [circuits, setCircuits] = useState([]); // what each component does and where its pins go, by HS
  const [inMiddle, setInMiddle] = useState(null); // the model that stands in the middle
  const [board, setBoard] = useState(null); // {path, tracks, vias}: the copper of that board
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
    getCircuits(build.id, stop.signal).then((c) => setCircuits(c?.circuits ?? [])).catch(() => {}); // an engine from before this has none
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
  const probe = useMemo(() => chosenIn(circuits, chosen), [circuits, chosen]); // a component, a wire or a group of the circuit
  const probeCircuit = useCallback((key) => { const at_ = chosenIn(circuits, key); setChosen((c) => (c === key ? null : key)); if (at_?.circuit.board) setWant({ way: "3d", path: at_.circuit.board }); }, [circuits]);
  const onIts = Boolean(probe) && probe.circuit.board === inMiddle;
  useEffect(() => { // the copper is fetched the first time somebody asks where a wire runs
    if (probe?.kind !== "net" || !onIts || board?.path === inMiddle) return undefined;
    const stop = new AbortController();
    getBoard(build.id, inMiddle, stop.signal).then((b) => setBoard({ ...b, path: inMiddle })).catch(() => {});
    return () => stop.abort();
  }, [probe, onIts, inMiddle, board, build.id]);
  const labels = useMemo(() => { if (!probe) return null; const by = new Map(probe.circuit.parts.map((p) => [p.ref, p])); const refs = refsOf(probe); return refs.length > 24 ? null : refs.map((r) => ({ units: bodiesOf({ ...probe, kind: "part", id: r }, { units, onBoard: onIts, parts: model.parts }), text: r, main: probe.kind === "part", what: by.get(r)?.value })).filter((x) => x.units.length); }, [probe, onIts, units, model]);
  const copper = useMemo(() => (probe?.kind === "net" && onIts && board?.path === inMiddle ? { ...copperOf(board, probe.id), kind: probe.thing.kind } : null), [probe, onIts, board, inMiddle]);
  const [wide, setWide] = useState(false); // the 3D has the whole window; a click on a part brings the lists back
  useEffect(() => {
    const key = (e) => { if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable) return; if (e.key === "f" || e.key === "F") setWide((w) => !w); else if (e.key === "Escape") setWide(false); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const pickUnit = useCallback((unit) => { const own = circuits.findIndex((c) => c.board && c.board === inMiddle); if (own >= 0) { setChosen(unit && circuits[own].parts.some((p) => p.ref === unit) ? keyOf(own, "part", unit) : null); return; } const part = unit ? model.of(unit)?.part ?? null : null; setChosen(part); if (part) setWide(false); }, [model, circuits, inMiddle]);
  const goTo = (key) => { setChosen(null); onPanel(key); };

  const paint = useMemo(() => {
    const of = (keys) => new Set(units.filter((u) => { const m = model.of(u); return m && (keys.has(m.part) || keys.has(m.device)); }));
    const ends = join?.lines ? new Set([...model.parts.filter((p) => p.number && join.lines.includes(p.number)), ...model.devices.filter((d) => join.lines.includes(d.name) || d.id && join.lines.includes(d.id))].map((x) => x.key)) : join && new Set(join.on.filter(Boolean).flatMap((name) => { const d = model.devices.find((x) => x.name === join.on[0]); return model.parts.filter((p) => p.name === name || p.device === d?.key && p.module && name.toLowerCase().startsWith(p.name.toLowerCase()) || join.join && !join.need && p.name.toLowerCase().startsWith(name.toLowerCase())).map((p) => p.key).concat(join.join && !join.need ? model.devices.filter((x) => x.name === name).map((x) => x.key) : []); }));
    const one = probe ? new Set(bodiesOf(probe, { units, onBoard: onIts, parts: model.parts })) : fault ? new Set() : join?.units ? new Set(join.units) : ends ? of(ends) : chosen ? of(new Set([chosen])) : new Set();
    const wrong = fault ? of(new Set(fault.on)) : !chosen && step === "checks" ? of(new Set(faults.filter((f) => f.stops).flatMap((f) => f.on))) : new Set();
    const now = step === "build" && at === "steps" && open >= 0 && mounts.size ? open : null;
    const mounted = (n) => of(new Set([...mounts].filter(([, k]) => n(k)).map(([key]) => key)));
    return { colourOf: model.colourOf, chosen: one.size || now == null ? one : mounted((k) => k === now), bad: wrong, later: now == null ? null : mounted((k) => k > now) };
  }, [model, units, chosen, join, fault, step, at, open, mounts, faults, probe, onIts]);

  const [dock, setDock] = useState("problems");
  useEffect(() => { if (at === "tests") setDock("tests"); else if (at === "circuit") setDock("circuit"); else if (at === "checks") setDock("problems"); }, [at]);
  useEffect(() => { // what the jump box can go to in here
    const jump = ide.jump?.current; if (!jump) return undefined;
    jump.set("project", [...given.filter(([k]) => k !== "overview").map(([k, name]) => ({ key: `page ${k}`, name, kind: "this project", icon: "result", go: () => goTo(k) })), { key: "page worth", name: "Worth", kind: "this project", icon: "result", go: () => goTo("worth") },
      ...model.devices.map((d) => ({ key: d.key, name: d.name, kind: "old device", icon: "device", go: () => setChosen(d.key) })), ...model.parts.map((x) => ({ key: x.key, name: x.name, kind: "part", icon: "cube", go: () => setChosen(x.key) })),
      ...circuits.flatMap((c, n) => [...c.parts.map((x) => ({ key: keyOf(n, "part", x.ref), name: x.value && x.value !== x.ref ? `${x.ref} ${x.value}` : x.ref, kind: "component", icon: "board", go: () => { setDock("circuit"); probeCircuit(keyOf(n, "part", x.ref)); } })), ...c.nets.filter((x) => x.kind !== "signal").map((x) => ({ key: keyOf(n, "net", x.net), name: x.name, kind: "wire", icon: "plug", go: () => { setDock("circuit"); probeCircuit(keyOf(n, "net", x.net)); } }))]),
      ...faults.map((f) => ({ key: f.key, name: brief(f.says, 110), kind: f.stops ? "to settle" : "open", icon: "check", go: () => setChosen(f.key) }))]);
    return () => { jump.delete("project"); };
  }); // eslint-disable-line react-hooks/exhaustive-deps -- the list is read only when the box opens
  const panels = [["have", "Old devices", <Have model={model} onPick={setChosen} chip={Chip} />], ["joins", "Joins", <Joins found={found} rows={rows} />], ["checks", "Checks", <Checks judged={session?.judged} faults={faults} check={check} wiring={wiring} bill={made.parts?.bill} made={made} rows={rows} onPanel={goTo} onStep={(k) => goTo(FIRST[k])} onPick={setChosen} onMend={session?.who && session.state !== "working" && toMend(faults) ? () => sayTo(build.id, toMend(faults)).then(() => look_()).catch((err) => setError(err.message)) : null} />], ...given, ...(circuits.length && !ide.wide ? [["circuit", "Circuit", <CircuitDock key="c" circuits={circuits} chosen={chosen} onPick={probeCircuit} />]] : []), ["worth", "Worth", <Worth key="w" id={build.id} turn={turn} onParts={() => goTo("parts")} onAsk={live == null && session?.state !== "working" ? (text) => sayTo(build.id, text).then(() => look_()) : null} />], ...(sizes ? [["sizes", "Sizes", <Sizes key="s" id={build.id} found={sizes} onVersion={onOpen} />]] : [])];
  const side = useRef(null);
  useEffect(() => { if (chosen && window.matchMedia?.("(max-width: 900px)").matches) side.current?.scrollIntoView?.({ block: "start", behavior: "smooth" }); }, [chosen]); // on a phone it inMiddle under the model
  const mine = panels.filter(([k]) => STEP_OF[k] === step);
  const now = mine.find(([k]) => k === at) ?? mine[0] ?? [at, "", <p key="none">{live != null ? "There is nothing here yet. It comes with the design." : "There is nothing here."}</p>];
  const nextUp = session?.who?.id ?? session?.choices?.find((c) => c.ready !== false)?.id; // who would work on it
  const ask = session && nextUp && session.state !== "working" && !testing && build.state !== "running" ? async (text, about) => { setError(""); try { if (!session.who) await whoWorks(build.id, nextUp); await sayTo(build.id, text, about); await look_(); } catch (err) { setError(err.message); } } : null;
  const askRef = useRef(null); askRef.current = ask;
  const asks = Boolean(ask);
  const desk = useMemo(() => ({ model, faults, pick: setChosen, ask: asks ? (...a) => askRef.current?.(...a) : null }), [model, faults, asks]);
  const confirm = () => saveSplice(build.id, { ...splice, confirmed: new Date().toISOString().slice(0, 10) }).then(setSplice);
  const toStep = (n) => { setChosen(null); onStep?.(n); };
  const working = session?.state === "working"; const silence = useSilence();
  const stands = working && silence ? <span className="bd-standing is-problems">Not known: HS is not answering</span> : working ? <span className="bd-standing is-running">{session.who?.say ?? "Somebody"} is at work{began ? `, since ${began}` : ""}</span> : standing;
  const wired = part && circuits.map((c, n) => ({ c, n, part: c.parts.find((x) => lineOf(x, model.parts) === part) })).find((x) => x.part); // the same part in the circuit
  const probed = probe && <CircuitSheet key={chosen} at={probe} onPick={probeCircuit} onClose={() => setChosen(null)} />;
  const sheetOf = probed ? probed : fault ? <FaultSheet fault={fault} model={model} onPick={setChosen} onClose={() => setChosen(null)} onPanel={goTo} /> : join ? <JoinSheet key={join.key} row={join} busy={busy} error={error} onClose={() => setChosen(null)} onPart={() => write({ joins: (splice.joins ?? []).filter((j) => j.need !== join.need.key) })}
    onJoin={(s) => write({ joins: [...(splice.joins ?? []), { a: s.name, b: join.need.part, need: join.need.key, state: s.state, says: s.why }] })}
    onAdd={(piece) => write({ made: [...(splice.made ?? []), { ...piece, buy: true }] })} />
    : part ? <PartSheet wired={wired} onWire={probeCircuit} onTake={take} busy={busy} part={part} model={model} faults={faults} step={mounts.get(part.key)} steps={steps} joins={rows} onJoin={(key) => { onPanel("joins"); setChosen(key); }} onStep={toStep} onPick={setChosen} onClose={() => setChosen(null)} onPanel={goTo} />
    : device ? <DeviceSheet key={device.key} device={device} model={model} record={splice} onConfirm={confirm} onTake={take} busy={busy} error={error} onPanel={goTo} faults={faults} onPick={setChosen} onClose={() => setChosen(null)} /> : null;
  const known = together ? <KnownSoFar goal={build.request.goal} rows={rows} bought={made?.buy_instead} onPick={(k) => { onPanel("joins"); setChosen(k); }} /> : howFar;
  const talk = <Talk id={build.id} designing={build.state === "running" && !testing} testing={testing} session={session} look={look_} answer={made?.buy_instead?.answer} about={part ? { kind: "part", key: part.key, name: part.name } : device ? { kind: "device", key: device.key, name: device.name } : join ? { kind: "join", key: join.key, name: join.title } : fault ? { kind: "fault", key: fault.key, name: fault.says } : null}
    onKept={onOpen} onAbout={(name) => { const x = model.parts.find((p) => p.name === name) ?? model.devices.find((d) => d.name === name); if (x) setChosen(x.key); }} onStopped={onSaved} />;
  if (ide.wide) {
    const named = new Map(panels.map((x) => [x[0], x]));
    if (versions.length > 1) named.set("compare", ["compare", "Compare", <Compare key={build.id} versions={versions} id={build.id} made={made} onPick={(name) => { const x = model.parts.find((p) => p.name === name); if (x) setChosen(x.key); }} />]);
    const beside = named.get(OVER.includes(at) || at === "tests" || at === "circuit" ? BESIDE[step] : at) ?? named.get("overview");
    const alike = [beside[0], ...(step === "build" && named.has("sizes") ? ["steps", "sizes"] : [])].filter((k, i, all) => named.has(k) && all.indexOf(k) === i);
    const list = rowsOf(made); const buys = list.filter((r) => r.buy).length; const over = build.request?.budget_ntd ?? made.project?.budget_ntd; const by = (k) => tests_.filter((t) => t.result === k).length;
    const tests_ = made.project?.tests ?? (made.tested ?? []).map((t) => ({ result: t.passed === t.runs ? "passed" : "failed" })).concat((made.not_tested ?? []).map(() => ({ result: "not_tested" })));
    const paid = made.project?.cost?.total_ntd ?? made.parts?.bill?.total_ntd;
    const glance = <><Figures rows={[
      paid != null && ["Cost", `NT$${Math.round(paid).toLocaleString("en-US")}${over ? ` of ${Math.round(over).toLocaleString("en-US")}` : ""}`, over && paid > over ? "bad" : "", () => goTo("parts")],
      list.length > 0 && ["Parts", `${list.length}, ${buys} to buy`, "", () => goTo("parts")],
      tests_.length > 0 && ["Tests", [by("passed") && `${by("passed")} hold`, by("failed") && `${by("failed")} fail`, by("not_tested") && `${by("not_tested")} not tested`].filter(Boolean).join(", "), by("failed") ? "bad" : "", () => goTo("tests")],
      steps.length > 0 && ["Steps", done ? `${done} of ${steps.length} done` : `${steps.length}`, "", () => goTo("steps")],
      made.project && ["Read by another", made.project.reviews.length ? `${made.project.reviews.length} times` : "never", made.project.reviews.length ? "" : "open", () => goTo("tests")]]} />
      <Do items={[
        buys > 0 && ["cart", "Shopping list", () => save(`${build.title}, shopping list.csv`, shoppingList(made))],
        list.length > 0 && ["check", "Check before I buy", () => goTo("buy")],
        versions.length > 1 && ["compare", "Compare versions", () => goTo("compare")],
        made.files.some((f) => f.edits) && ["cube", "Edit the shape", () => { goTo(BESIDE[step]); setWant({ way: "edit" }); }],
        sizes && ["sizes", "Change a size", () => goTo("sizes")],
        steps.length > 0 && ["play", "Build it step by step", () => goTo("steps")],
        ["result", "Is it worth it?", () => goTo("worth")],
        bundle && ["download", "Take all files", bundle]]} /></>;
    const sheets = [...OVER.map((k) => named.get(k)).filter(Boolean), ...(paper ? [["paper", paper.name, paper.node]] : [])];
    const stops = faults.filter((f) => f.stops).length;
    const tested = made.project?.tests ?? made.tested ?? [];
    const cost = made.project?.cost?.total_ntd ?? made.parts?.bill?.total_ntd;
    return <DeskContext.Provider value={desk}>
      <InTitle><h1>{title}</h1>{action}<Path path={path} at={step} onStep={(k) => goTo(FIRST[k])} /></InTitle>
      <InSide>{step === "build" ? <StepList steps={steps} done={did} at={open} panel={at} files={made.files.length} edits={made.files.filter((f) => f.edits).length} sizes={Boolean(sizes)} onAgain={onAgain} onStep={(n) => { setChosen(null); onStep(n); }} onPanel={(k) => (k === "shape" ? setWant({ way: "edit" }) : goTo(k))} />
        : step === "joins" ? <JoinList rows={rows} chosen={chosen} onPick={pick} /> : <PartList model={model} faults={faults} chosen={chosen} onPick={pick} />}
        <FileTree files={made.files} docs={made.project?.docs} at={paper?.path} onRead={onRead} onAll={() => goTo("files")} /></InSide>
      <Bay className="bd-page dk" data-testid="project" data-panel={at} data-chosen={chosen ? "" : undefined} data-wide={wide ? "" : undefined} sideName="About this project"
        work={<div className="dk-middle"><Middle build={build} made={made} pictures={pictures} show={show} paint={paint} onPick={pickUnit} onUnits={setUnits} source={source} onSaved={onSaved} drawn={drawn} howFar={known} want={want} onShown={setInMiddle} copper={copper} labels={labels} look={look} leads={lit} joins={step === "joins" || Boolean(probe) && !probe.circuit.board} wide={wide} onWide={setWide}
          bay={{ sheets, at: paper ? "paper" : OVER.includes(at) ? at : null, onPick: (k) => (k === "paper" ? null : goTo(k ?? BESIDE[step])), onClose: paper ? { paper: paper.onClose } : undefined }} /></div>}
        dock={{ tabs: [["problems", "Problems", faults.length, stops ? "bad" : undefined], ["tests", "Tests", tested.length], ...(circuits.length ? [["circuit", "Circuit", circuits.reduce((n, c) => n + c.parts.length, 0)]] : [])], at: dock === "circuit" && !circuits.length ? "problems" : dock, onPick: setDock, tall: dock === "circuit" && circuits.length > 0, body: dock === "circuit" && circuits.length ? <CircuitDock circuits={circuits} chosen={chosen} onPick={probeCircuit} /> : dock === "tests" ? named.get("tests")?.[2] : <FaultTable faults={faults} model={model} chosen={chosen} onPick={pick} onSettle={ask ? (f) => { setChosen(f.key); ask(toMend([f]), { kind: "fault", key: f.key, name: f.says }); } : null} /> }}
        strip={talk}
        side={sheetOf ?? <>{alike.length > 1 ? <Tabs label="This step" tabs={alike.map((k) => [k, named.get(k)[1]])} at={beside[0]} onPick={goTo} /> : <h2 className="ide-head">{beside[1]}</h2>}
          <div className="bd-side-body" key={beside[0]} tabIndex={0}>{beside[0] === "overview" ? <>{notice}{glance}<LastSaid session={session} />
            <details className="ide-about" open={!made.project || undefined}><summary>About it</summary>{beside[2]}<LastSaid old session={session} now={made.parts?.bill?.total_ntd} />{foot && <p className="bd-boundary">{foot}</p>}</details></> : beside[2]}{error && <p className="bd-error" role="alert">{error}</p>}</div></>} />
      <InStatus><button type="button" onClick={() => goTo("overview")}>{stands}</button>
        <button type="button" data-tone={stops ? "bad" : undefined} onClick={() => { goTo("checks"); if (faults[0]) setChosen((faults.find((f) => f.stops) ?? faults[0]).key); }}>{faults.length ? <>{stops > 0 && <b>{stops} to settle</b>}{faults.length - stops > 0 && <span>{faults.length - stops} can wait</span>}</> : "Nothing noted as open"}</button>
        {cost != null && <button type="button" onClick={() => goTo("parts")}>NT${Math.round(cost).toLocaleString("en-US")}</button>}
        <button type="button" onClick={() => goTo("joins")}>{rows.length ? joinsSay(rows) : "No joins written down"}</button></InStatus>
    </DeskContext.Provider>;
  }
  return (
    <DeskContext.Provider value={desk}><div className="bd-page bd-one dk" data-testid="project" data-panel={at} data-chosen={chosen ? "" : undefined} data-wide={wide ? "" : undefined}>
      <header className="bd-head"><h1>{title}</h1>{action}{stands}</header>
      <Path path={path} at={step} onStep={(k) => goTo(FIRST[k])} onTools={onTools} />
      <div className="dk-dock">
        {step === "build" ? <StepList steps={steps} done={did} at={open} panel={at} files={made.files.length} edits={made.files.filter((f) => f.edits).length} sizes={Boolean(sizes)} onAgain={onAgain} onStep={(n) => { setChosen(null); onStep(n); }} onPanel={(k) => (k === "shape" ? setWant({ way: "edit" }) : goTo(k))} />
          : step === "checks" ? <FaultList faults={faults} chosen={chosen} onPick={pick} /> : step === "joins" ? <JoinList rows={rows} chosen={chosen} onPick={pick} /> : <PartList model={model} faults={faults} chosen={chosen} onPick={pick} />}
        <section className="dk-middle" aria-label="What it looks like"><Middle build={build} made={made} pictures={pictures} show={show} paint={paint} onPick={pickUnit} onUnits={setUnits} source={source} onSaved={onSaved} drawn={drawn} howFar={together ? <KnownSoFar goal={build.request.goal} rows={rows} bought={made?.buy_instead} onPick={(k) => { onPanel("joins"); setChosen(k); }} /> : howFar} want={want} onShown={setInMiddle} copper={copper} labels={labels} look={look} leads={lit} joins={step === "joins" || Boolean(probe) && !probe.circuit.board} wide={wide} onWide={setWide} /></section>
        <section ref={side} className="dk-side bd-side" aria-label="About this project">
          {probed ? probed : fault ? <FaultSheet fault={fault} model={model} onPick={setChosen} onClose={() => setChosen(null)} onPanel={goTo} /> : join ? <JoinSheet key={join.key} row={join} busy={busy} error={error} onClose={() => setChosen(null)} onPart={() => write({ joins: (splice.joins ?? []).filter((j) => j.need !== join.need.key) })}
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
      <Talk id={build.id} designing={build.state === "running" && !testing} testing={testing} session={session} look={look_} answer={made?.buy_instead?.answer} about={part ? { kind: "part", key: part.key, name: part.name } : device ? { kind: "device", key: device.key, name: device.name } : join ? { kind: "join", key: join.key, name: join.title } : fault ? { kind: "fault", key: fault.key, name: fault.says } : null}
        onKept={onOpen} onAbout={(name) => { const x = model.parts.find((p) => p.name === name) ?? model.devices.find((d) => d.name === name); if (x) setChosen(x.key); }} onStopped={onSaved} />
      <OpenStrip joins={rows} onNeeds={() => goTo("joins")} faults={faults} onFault={(f) => { onPanel("checks"); setChosen(f.key); }} />
    </div></DeskContext.Provider>
  );
}
