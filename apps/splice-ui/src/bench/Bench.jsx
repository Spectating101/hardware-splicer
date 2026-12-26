import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./bench.css";
import "./builds.css";
import { addressOf, HOME, readAddress } from "./address.js";
import { useHeartbeat, useSilence } from "./answering.js";
import { fetchAiStatus, fetchDesignBoards, fetchJobs, fetchMeasures, fetchOutsideTools, fetchSpine, fetchTools, isStaticSnapshot, runToolJob, staticRequested } from "./benchApi.js";
import { listBuilds, listDeviceMaps, listSaved } from "./buildsApi.js";
import { ExpertTools, subjectOf } from "./ExpertTools.jsx";
import { Home } from "./Home.jsx";
import { NewProject } from "./NewProject.jsx";
import { useJob } from "./JobsView.jsx";
import { ProjectPage, requestOf, useBuild } from "./Project.jsx";
import { families } from "./versions.js";
import { listRepairs } from "./repairApi.js";
import { useDropped } from "./Dropped.jsx";
import { TopBar } from "./TopBar.jsx";
import "./ide.css";
import { nameOf, projectRows, Rail, Side, viewOf, VIEWS } from "./Explorer.jsx";
import { exampleCards } from "./Examples.jsx";
import { Edge, Ide, useKept, useWide } from "./ide.jsx";
import { Palette } from "./Palette.jsx";
import { TitleBar } from "./TitleBar.jsx";

const ExamplePage = lazy(() => import("./Example.jsx").then((m) => ({ default: m.ExamplePage })));
const ExamplesPage = lazy(() => import("./Examples.jsx").then((m) => ({ default: m.ExamplesPage })));
const DeviceMap = lazy(() => import("./DeviceMap.jsx").then((m) => ({ default: m.DeviceMap })));
const RepairStart = lazy(() => import("./Repair.jsx").then((m) => ({ default: m.RepairStart })));
const RepairPage = lazy(() => import("./Repair.jsx").then((m) => ({ default: m.RepairPage })));
const Help = lazy(() => import("./Help.jsx").then((m) => ({ default: m.Help })));

const clock = () => new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
const none = { builds: [], designers: [] };
const NO_LIST = new Set(["home", "new", "tools", "help"]); // these have a list of their own, or need none
const REPAIR = /^r-\d/; // the ids of things on the table; those of projects have no such beginning

/** Where the person is, kept in step with the address and with Back and Forward. */
function usePlace(start) {
  const [place, setPlace] = useState(() => start ?? readAddress(window.location.search));
  const go = useCallback((next, { replace = false } = {}) => {
    const url = addressOf(next, window.location.search);
    const index = window.history.state?.hsIndex ?? 0;
    if (replace || url === `${window.location.pathname}${window.location.search}`) window.history.replaceState({ hsIndex: index }, "", url);
    else window.history.pushState({ hsIndex: index + 1 }, "", url);
    setPlace(next);
  }, []);
  useEffect(() => {
    // an address from when the workbench was a second app is rewritten to what it means now
    window.history.replaceState(window.history.state, "", addressOf(place, window.location.search));
    const back = () => { if (window.location.pathname === "/") setPlace(readAddress(window.location.search)); };
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return [place, go];
}

/** What only the expert tools need, fetched the first time somebody opens them. */
function useToolbox(wanted) {
  const [box, setBox] = useState({ tools: null, plugins: null, spine: null, measures: null, aiStatus: null });
  const asked = useRef(false);
  useEffect(() => {
    if (!wanted || asked.current) return;
    asked.current = true;
    const put = (key, empty) => [(v) => setBox((b) => ({ ...b, [key]: v })), () => setBox((b) => ({ ...b, [key]: empty }))];
    fetchTools().then(...put("tools", []));
    fetchOutsideTools().then(...put("plugins", []));
    fetchSpine().then(...put("spine", null));
    fetchMeasures().then(...put("measures", {}));
    fetchAiStatus().then(...put("aiStatus", null));
  }, [wanted]);
  return box;
}

/**
 * Hardware Splicer, as one product: a start page (the question, my projects, examples) and one page for a project, with the
 * expert tools inside it. An example opens on the same page a project does. Where hs-serve is not running, a recorded copy
 * still shows the examples and the checks that run in the browser.
 */
export default function Bench({ onNavigate, onOpenSaved, initialAiSeed, onConsumeAiSeed }) {
  const [place, go] = usePlace(initialAiSeed ? { at: "tools", tool: "ask" } : null);
  const [engine, setEngine] = useState("connecting");
  const [list, setList] = useState(none);
  const [saved, setSaved] = useState([]);
  const [maps, setMaps] = useState([]);
  const [repairs, setRepairs] = useState({ rows: [], seed: null, told: [] });
  const [records, setRecords] = useState({ jobs: null, archive: null, boards: null });
  const [error, setError] = useState("");
  const [form, setForm] = useState({ seed: null, focus: 0 });
  const [runs, setRuns] = useState([]);
  const [runId, setRunId] = useState(null);
  const [aiSeed] = useState(initialAiSeed ?? null);
  const seq = useRef(0);
  const main = useRef(null);
  const from = useRef(null); // the panel a document was opened from
  useEffect(() => { if (initialAiSeed) onConsumeAiSeed?.(); }, [initialAiSeed, onConsumeAiSeed]);

  useEffect(() => {
    const ctrl = new AbortController();
    const { signal } = ctrl;
    const mine = staticRequested() ? Promise.reject(new Error("recorded copy")) : listBuilds(signal).then((l) => { if (!signal.aborted) { setList(l); setEngine("connected"); } });
    if (!staticRequested()) listRepairs(signal).then((got) => { if (signal.aborted) return; setRepairs((r) => ({ ...r, rows: got.repairs ?? [] })); setEngine((e) => (e === "connecting" ? "connected" : e)); }).catch(() => { /* the projects say what is wrong */ }); // the list of projects can take seconds: nobody has to wait for it to open a file
    const jobs = fetchJobs(signal);
    jobs.then((j) => { if (!signal.aborted) setRecords((r) => ({ ...r, jobs: j.jobs ?? [], archive: j.heldout_jobs ?? [] })); })
      .catch(() => { if (!signal.aborted) setRecords((r) => ({ ...r, jobs: [], archive: [] })); });
    fetchDesignBoards(signal).then((b) => b.boards ?? []).catch(() => []).then((boards) => { if (!signal.aborted) setRecords((r) => ({ ...r, boards })); });
    Promise.allSettled([mine, jobs]).then(([m, j]) => {
      if (signal.aborted || m.status === "fulfilled") return;
      const recorded = isStaticSnapshot();
      setEngine(recorded ? "static" : "offline");
      if (!recorded) setError(j.status === "fulfilled" ? `Your projects could not be read: ${m.reason?.message}` : "HS is not answering. Start hs-serve, then reload this page.");
    });
    return () => ctrl.abort();
  }, []);
  const live = engine === "connected";
  useHeartbeat(live); const silence = useSilence();
  const wide = useWide();
  const [slots, setSlots] = useState({ title: null, side: null, status: null });
  const slot = useMemo(() => Object.fromEntries(["title", "side", "status"].map((k) => [k, (el) => setSlots((s) => (s[k] === el ? s : { ...s, [k]: el }))])), []);
  const jump = useRef(new Map());
  const ide = useMemo(() => ({ wide, ...slots, jump }), [wide, slots]);
  const [picked, setPicked] = useState(null); // a list opened from the rail; until then the list follows the place
  const [shut, setShut] = useKept("hs.ide.side.shut", false);
  const [across, setAcross] = useKept("hs.ide.side", 256);
  const [last, setLast] = useKept("hs.ide.last", null);
  const [jumping, setJumping] = useState(false);
  useEffect(() => { setPicked(null); }, [place.at, place.id]);
  useEffect(() => { if (place.id && (place.at === "project" || place.at === "repair")) setLast(place.id); }, [place.at, place.id, setLast]);
  const guessed = useRef(null); // what was opened because one was in it last, and may be gone since
  useEffect(() => { // the tool opens on the work: what one was in, at once, else the newest project, else the ways to begin
    if (wide && engine === "static" && place.at === "home") { go({ at: "examples" }, { replace: true }); return; }
    if (!wide || !live || place.at !== "home") return;
    if (last && guessed.current !== last) { guessed.current = last; go({ at: REPAIR.test(last) ? "repair" : "project", id: last }, { replace: true }); return; }
    const id = projectRows(list.builds).find((r) => r.stands && r.id !== guessed.current)?.id;
    if (id) go({ at: "project", id }, { replace: true });
  }, [wide, live, engine, place.at, list, last, go]);
  useEffect(() => {
    if (!wide) return undefined;
    const key = (e) => { if (!(e.ctrlKey || e.metaKey) || e.altKey) return; const k = e.key.toLowerCase(); if (k === "k") { e.preventDefault(); setJumping((j) => !j); } else if (k === "b") { e.preventDefault(); setShut((x) => !x); } };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [wide, setShut]);
  useEffect(() => { if (place.at !== "project" && place.at !== "example") from.current = null; else if (!place.doc && !place.tool) from.current = place.panel ?? "overview"; }, [place]);
  useEffect(() => { // the list again whenever somebody comes back to it, and while something is being designed
    if (!live || !wide && place.at !== "home" && place.at !== "project") return undefined;
    const ctrl = new AbortController();
    const look = () => listBuilds(ctrl.signal).then((l) => { if (!ctrl.signal.aborted) { setList(l); setError(""); } }).catch((err) => { if (!ctrl.signal.aborted) setError(err.message); });
    look();
    if (wide || place.at === "home") listSaved(ctrl.signal).then((s) => { if (!ctrl.signal.aborted) setSaved(s); }).catch(() => { /* the older workspace is optional */ });
    const timer = setInterval(look, 20000);
    return () => { ctrl.abort(); clearInterval(timer); };
  }, [live, wide, wide ? "" : place.at]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { // read-only answers of the engine; without one there is no list
    if (!live || !wide && !["home", "help", "new"].includes(place.at)) return undefined;
    const ctrl = new AbortController();
    listDeviceMaps(ctrl.signal).then((m) => { if (!ctrl.signal.aborted) setMaps(m); }).catch(() => { /* an engine from before this has none */ });
    return () => ctrl.abort();
  }, [live, wide || place.at]);

  useEffect(() => { // what lies on the table: a thing that is broken, or to be understood
    if (!live || !wide && place.at !== "home") return undefined;
    const ctrl = new AbortController();
    listRepairs(ctrl.signal).then((got) => { if (!ctrl.signal.aborted) setRepairs((r) => ({ ...r, rows: got.repairs ?? [] })); }).catch(() => { /* an engine from before this has none */ });
    return () => ctrl.abort();
  }, [live, wide, place.at, place.id]);

  const project = useBuild(place.at === "project" ? place.id : null, live);
  const record = useJob(place.at === "example" && place.kind === "job" ? place.id : null);
  const box = useToolbox(Boolean(place.tool));
  const subject = useMemo(() => subjectOf({ place, project, record, boards: records.boards }), [place, project.build, project.made, record, records.boards]); // eslint-disable-line react-hooks/exhaustive-deps
  const { panel: _panel, tool: _tool, run: _run, doc: _doc, ...here } = place;
  const waiting = Boolean(place.tool) && place.at !== "tools" && !subject && !project.error && !record.error;

  const where = `${place.at} ${place.id ?? ""} ${place.tool ?? ""} ${place.doc ?? ""}`;
  useEffect(() => { main.current?.scrollTo?.({ top: 0 }); }, [where]);
  useEffect(() => { document.title = [place.tool && "Expert tools", subject?.title, "Hardware Splicer"].filter(Boolean).join(" · "); }, [place.tool, subject?.title]);

  const versions = useMemo(() => families(list.builds).find((v) => v.some((b) => b.id === place.id)) ?? [], [list.builds, place.id]);
  const describe = (seed = null) => { setForm((f) => ({ seed: seed ? { ...seed, nonce: Date.now() } : f.seed, focus: f.focus + 1 })); go({ at: "new" }); };
  const mend = (seed = null) => { setRepairs((r) => ({ ...r, seed, told: [] })); go({ at: "repair" }); };
  const seen = useCallback((got) => setRepairs((r) => { // the lists know a thing as soon as its page does
    const row = { id: got.id, name: got.name, say: got.known?.say ?? "", want: got.want, board: Boolean(got.board), going: Boolean(got.going), first: got.pictures[0]?.n ?? null, changed_at: got.changed_at };
    const was = r.rows.find((x) => x.id === got.id);
    return was && Object.keys(row).every((k) => was[k] === row[k]) ? r : { ...r, rows: was ? r.rows.map((x) => (x.id === got.id ? { ...x, ...row } : x)) : [row, ...r.rows] };
  }), []);
  const dropped = useDropped(live, (id, told, thing) => { setRepairs((r) => ({ ...r, told })); if (thing?.pictures) seen(thing); go({ at: "repair", id }); }, engine === "static" ? "This is a recorded copy. Files open where HS is running." : engine === "offline" ? "HS is not running. Start hs-serve, then let go of it again." : "");
  const gone = (id) => { setLast(null); guessed.current = id; setRepairs((r) => ({ ...r, rows: r.rows.filter((x) => x.id !== id) })); go(HOME, { replace: true }); };
  const toProjects = () => {
    if (place.at === "home") { const el = document.getElementById("my-projects"); el?.scrollIntoView?.({ block: "start", behavior: "smooth" }); }
    else go(HOME);
  };
  const openExample = (x) => go({ at: "example", kind: x.kind, id: x.id });
  const onPanel = (panel) => go({ ...here, panel }, { replace: true });
  const onRead = (doc) => go(doc ? { ...here, doc } : { ...here, panel: from.current ?? "files" });
  const onTools = (tool = "list") => go({ ...here, tool });

  const runTool = async (tool, args) => {
    const id = `r${++seq.current}`;
    const on = subject?.build ?? null;
    const began = performance.now();
    const put = (more) => setRuns((r) => r.map((x) => (x.id === id ? { ...x, ...more } : x)));
    setRuns((r) => [{ id, tool, args, on: subject?.key ?? null, status: "running", env: null, error: null, ms: null, time: clock(), events: [] }, ...r].slice(0, 100));
    setRunId(id);
    try {
      const env = await runToolJob(tool, args, { build: on, onProgress: (events) => put({ events }) });
      put({ env, status: env?.ok === false || env?.problems?.length ? "problems" : "ok", ms: performance.now() - began });
      if (on) project.reload().catch(() => { /* what the tool wrote shows at the next look */ });
    } catch (err) { put({ status: "error", error: err.message, ms: performance.now() - began }); }
  };
  const openRun = (id) => { setRunId(id); const r = runs.find((x) => x.id === id); if (r) go({ ...here, tool: "all", run: r.tool }, { replace: true }); };

  const note = engine === "static" ? "Recorded copy: examples only" : engine === "offline" ? "HS is not running" : null;
  const boards = repairs.rows.filter((r) => r.board); const broken = repairs.rows.filter((r) => !r.board); // a board out of a file is a design one reads, not a thing on the table
  const view = picked ?? (place.at === "repair" && boards.some((r) => r.id === place.id) ? "projects" : viewOf(place.tool ? "tools" : place.at));
  const listed = VIEWS.find((v) => v.key === view)?.list && !(picked == null && NO_LIST.has(place.tool ? "tools" : place.at));
  const onView = (v) => { if (v.key === "help") go({ at: "help" }); else if (v.key === "tools") { if (place.at === "project" || place.at === "example") onTools(); else go({ at: "tools", tool: "list" }); } else if (v.key === "repairs" && live && !broken.length) mend(); else if (v.key === "projects" && list !== none && !list.builds.length && !boards.length && !saved.length) go(HOME); else if (listed && v.key === view) setShut(!shut); else { setPicked(v.key); setShut(false); } };
  const things = () => [...[...jump.current.values()].flat(), ...projectRows(list.builds).map((r) => ({ key: `p ${r.id}`, name: r.title, kind: r.stands ? "project" : "draft", icon: "projects", go: () => go({ at: "project", id: r.id }) })),
    ...maps.map((m) => ({ key: `m ${m.id}`, name: m.name, kind: "device", icon: "device", go: () => go({ at: "map", id: m.id }) })), ...repairs.rows.map((r) => ({ key: `r ${r.id}`, name: nameOf(r), kind: r.board ? "board" : "repair", icon: r.board ? "board" : "mend", go: () => go({ at: "repair", id: r.id }) })),
    { key: "new", name: "Build something new", kind: "begin", icon: "plus", go: () => describe() }, { key: "mend", name: "Mend or understand something", kind: "begin", icon: "plus", go: () => mend() }, { key: "tools", name: "Expert tools", kind: "page", icon: "tool", go: () => go({ at: "tools", tool: "list" }) }, { key: "help", name: "How to use HS", kind: "page", icon: "help", go: () => go({ at: "help" }) },
    ...exampleCards({ jobs: records.jobs, boards: records.boards }).map((x) => ({ key: `e ${x.kind} ${x.id}`, name: x.title, kind: "example", icon: "layers", go: () => openExample(x) }))];
  const main_ = <main className="hs-main" ref={main}>
      {place.tool ? <ExpertTools key={`${place.at} ${place.id ?? ""}`} place={place} subject={subject} waiting={waiting} box={box} engine={engine} runs={runs.filter((r) => r.on === (subject?.key ?? null))} runId={runId} record={record} seed={aiSeed}
        onRun={runTool} onOpenRun={openRun} onPick={(tool, run) => go({ ...here, tool, ...(run ? { run } : {}) }, { replace: tool === place.tool })} onBack={() => go(here)}
        onSaved={() => project.reload().catch((err) => project.setError(err.message))} onOlder={live && onNavigate ? () => onNavigate("advanced") : undefined} />
        : place.at === "project" ? engine === "static" || engine === "offline" ? <div className="bd-page bd-one"><p className="bd-error" role="alert">{engine === "static" ? "Projects open where HS is running. This is a recorded copy." : error}</p></div>
          : <ProjectPage project={project} versions={versions} onOpen={(id) => go({ at: "project", id })} panel={place.panel} doc={place.doc} onRead={onRead} onPanel={onPanel} onTools={() => onTools()} onAgain={(rows) => describe(requestOf(project.build, rows))} />
        : place.at === "example" ? <Suspense fallback={<p className="bd-stage-note">Loading…</p>}><ExamplePage kind={place.kind} id={place.id} look={place.look} record={record} boards={records.boards} archive={records.archive} panel={place.panel} doc={place.doc} onRead={onRead} onPanel={onPanel} onTools={onTools} onOpen={openExample} onAll={() => go({ at: "examples" })} /></Suspense>
        : place.at === "new" ? <NewProject designers={list.designers} takes={list.takes} startAt={list.can_start_at} seed={form.seed} focus={form.focus} live={live} maps={maps} onStarted={(id) => go({ at: "project", id })} onMend={(h) => mend({ want: "repair", name: h.name, kind: h.kind, words: h.condition })} />
        : place.at === "repair" ? <Suspense fallback={<p className="bd-stage-note">Loading…</p>}>{place.id ? <RepairPage key={place.id} id={place.id} told={repairs.told} onSeen={seen} onMissing={guessed.current === place.id ? () => gone(place.id) : undefined} onGone={() => gone(place.id)} onNew={() => go({ at: "repair" })} onBuild={live ? describe : undefined} />
          : <RepairStart seed={repairs.seed} onStarted={(id, told) => { setRepairs((r) => ({ ...r, told })); go({ at: "repair", id }, { replace: true }); }} />}</Suspense>
        : place.at === "map" ? <Suspense fallback={<p className="bd-stage-note">Loading…</p>}><DeviceMap id={place.id} onStart={live ? describe : undefined} /></Suspense>
        : place.at === "help" ? <Suspense fallback={<p className="bd-stage-note">Loading…</p>}><Help maps={maps} /></Suspense>
        : place.at === "examples" ? <Suspense fallback={<p className="bd-stage-note">Loading…</p>}><ExamplesPage {...records} onOpen={openExample} onReferences={live && onNavigate ? () => onNavigate("library") : undefined} /></Suspense>
        : wide && engine !== "offline" && (list === none || projectRows(list.builds).some((r) => r.stands)) ? <p className="bd-stage-note" role="status">Opening your projects…</p>
        : <Home engine={engine} maps={maps} list={list} saved={saved} repairs={repairs.rows} onRepair={mend} onOpenRepair={(id) => go({ at: "repair", id })} error={error} jobs={records.jobs} boards={records.boards} onNew={(s) => describe(s ?? null)}
          onOpen={(id) => go({ at: "project", id })} onOpenSaved={onOpenSaved} onExample={openExample} onExamples={() => go({ at: "examples" })} onTools={() => go({ at: "tools", tool: "check" })} onTake={live ? dropped.take : undefined} />}
    </main>;
  if (wide) return (
    <Ide.Provider value={ide}><div className="hs-bench ide" data-testid="bench" data-at={place.at}>
      <TitleBar slot={slot.title} note={note} live={live} onHome={() => go(HOME)} onNew={() => describe()} onMend={() => mend()} onTake={live ? dropped.take : null} onJump={() => setJumping(true)} />
      <div className="ide-body" style={{ "--side": `${across}px` }}>
        <Rail at={place.tool ? "tools" : view} open={listed && !shut} onPick={onView} counts={{ projects: projectRows(list.builds).filter((r) => r.live && r.tone === "problems").length }} />
        {listed && !shut && <><Side view={view} place={place} list={list} reads={list === none} saved={saved} boards={boards} repairs={broken} maps={maps} records={records} slot={slot.side} onOpen={(id) => go({ at: "project", id })} onOpenSaved={onOpenSaved} onRepair={() => mend()} onOpenRepair={(id) => go({ at: "repair", id })} onMap={(id) => go({ at: "map", id })} onExample={openExample} />
          <Edge label="Width of the list" size={across} onSize={setAcross} min={190} max={460} /></>}
        {main_}
      </div>
      <footer className="ide-status"><div ref={slot.status} /><span data-is={live && silence ? "offline" : engine}>{live ? silence ? `HS is not answering, since ${silence}` : "Engine running" : engine === "connecting" ? "Connecting" : note}</span></footer>
      {jumping && <Palette things={things()} onClose={() => setJumping(false)} />}{dropped.veil}
    </div></Ide.Provider>
  );
  return (
    <div className="hs-bench" data-testid="bench" data-at={place.at}>
      <TopBar here={["home", "examples", "help"].includes(place.at) ? place.at : null} onProjects={toProjects} onExamples={() => go({ at: "examples" })} onHelp={() => go({ at: "help" })} onNew={() => describe()}
        note={engine === "static" ? "Recorded copy: examples only" : engine === "offline" ? "HS is not running" : null} />
      {main_}{dropped.veil}
    </div>
  );
}
