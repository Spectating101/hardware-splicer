import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./bench.css";
import { fetchAiStatus, fetchDesignBoards, fetchJobs, fetchMeasures, fetchOutsideTools, fetchSpine, fetchTools, isStaticSnapshot, runToolJob, staticRequested } from "./benchApi.js";
import { AiCoEngineer } from "./AiCoEngineer.jsx";
import { JobsView } from "./JobsView.jsx";
import { HeldoutDeliveryView } from "./HeldoutDeliveryView.jsx";
import { SpliceView } from "./SpliceView.jsx";
import { OverviewView } from "./OverviewView.jsx";
import { PreflightView } from "./PreflightView.jsx";
import { EXAMPLES } from "./catalog.js";
import { argsFromValues, valuesFromArgs } from "./SchemaForm.jsx";
import { Icon } from "./icons.jsx";
import { ConsolePanel, Explorer, Inspector, Palette } from "./panels.jsx";
import { BoardView, MeasuresView, ResultView, MachineView, TourView } from "./views.jsx";

const BuildView = lazy(() => import("./BuildView.jsx"));

const TABS = [
  ["build", "Build", "gate"],
  ["overview", "Overview", "home"],
  ["splice", "Splice", "tool"],
  ["jobs", "Jobs", "job"],
  ["preflight", "Preflight", "check"],
  ["tour", "Board", "board"],
  ["machine", "Machine", "layers"],
  ["board", "Layers", "layers"],
  ["measures", "Measured", "chart"],
  ["result", "Result", "result"],
];

const MODES = [
  ["learn", "Learn", "Guided faults, physical intuition, and clickable waveform walkthroughs"],
  ["build", "Build", "In-browser preflight drop-zone, CLI commands, and budget sensitivity"],
  ["audit", "Audit", "Full workbench IDE, claim boundaries, rule IDs, and dossier export"],
];

const SIZES_KEY = "hs.bench.sizes.v4";
const MODE_KEY = "hs.bench.mode.v1";
const DEFAULT_SIZES = { left: 248, right: 340, bottom: 180 };

const clock = () => new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });

function loadSizes() {
  try { return { ...DEFAULT_SIZES, ...JSON.parse(window.localStorage.getItem(SIZES_KEY) || "{}") }; } catch { return DEFAULT_SIZES; }
}

function loadMode() {
  try {
    const param = new URLSearchParams(window.location.search).get("mode");
    if (param === "learn" || param === "build" || param === "audit") return param;
    const saved = window.localStorage.getItem(MODE_KEY);
    if (saved === "learn" || saved === "build" || saved === "audit") return saved;
  } catch { /* viewer preference only */ }
  return "audit";
}

function loadInitialTab() {
  try {
    const param = new URLSearchParams(window.location.search).get("tab");
    if (TABS.some(([k]) => k === param)) return param;
  } catch { /* ignore */ }
  return staticRequested() ? "overview" : "build";
}

/**
 * The workbench: HS's own first screen. Explorer (jobs, HS tools, outside tools) on the left, the view in the
 * middle, the Inspector on the right, every run in the Console below. Adapts across Learn, Build, and Audit modes,
 * and falls back cleanly to a bundled static snapshot when no live hs-serve engine is running.
 */
export default function Bench({ onNavigate, onCreateProject, initialAiSeed, onConsumeAiSeed }) {
  const [tools, setTools] = useState(null);
  const [plugins, setPlugins] = useState(null);
  const [spine, setSpine] = useState(null);
  const [measures, setMeasures] = useState(null);
  const [jobs, setJobs] = useState(null);
  const [heldoutJobs, setHeldoutJobs] = useState([]);
  const [heldoutName, setHeldoutName] = useState(null);
  const [activeJob, setActiveJob] = useState(null);
  const [designBoards, setDesignBoards] = useState(null);
  const [selectedBoardName, setSelectedBoardName] = useState(null);
  const [activePreflight, setActivePreflight] = useState(null);
  const [aiStatus, setAiStatus] = useState(null);
  const [jobName, setJobName] = useState(null);
  const [engine, setEngine] = useState("connecting");
  const [system, setSystem] = useState([]);
  const [selection, setSelection] = useState(null);
  const [tab, setTab] = useState(loadInitialTab);
  const [mode, setMode] = useState(loadMode);
  const [buildSeed, setBuildSeed] = useState(null);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [aiOpen, setAiOpen] = useState(Boolean(initialAiSeed));
  const [aiSeed, setAiSeed] = useState(initialAiSeed ?? null);
  useEffect(()=>{if(initialAiSeed) onConsumeAiSeed?.();},[initialAiSeed,onConsumeAiSeed]);
  const [runs, setRuns] = useState([]);
  const [activeRunId, setActiveRunId] = useState(null);
  const [formValues, setFormValues] = useState({});
  const [formErrors, setFormErrors] = useState({});
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [sizes, setSizes] = useState(loadSizes);
  const [pane, setPane] = useState(initialAiSeed ? "inspector" : "view");
  const [consoleOpen, setConsoleOpen] = useState(false);
  const seq = useRef(0);

  const log = useCallback((level, text) => setSystem((s) => [{ level, text, time: clock() }, ...s].slice(0, 50)), []);

  useEffect(() => {
    const ctl = new AbortController();
    const { signal } = ctl;
    Promise.allSettled([
      fetchTools(signal),
      fetchOutsideTools(signal),
      fetchSpine(signal),
      fetchMeasures(signal),
      fetchJobs(signal),
      fetchDesignBoards(signal),
      fetchAiStatus(signal),
    ]).then((res) => {
      if (signal.aborted) return;
      const [t, p, s, m, j, b, ai] = res;
      if (j.status === "fulfilled") {
        setJobs(j.value.jobs);
        const archives = j.value.heldout_jobs ?? [];
        setHeldoutJobs(archives);
        const params = new URLSearchParams(window.location.search);
        const archived = archives.find((row) => row.name === params.get("heldout"));
        if (archived) {
          setHeldoutName(archived.name);
          setTab("jobs");
          setSelection({kind:"heldout", id:archived.name});
          setActiveJob(null);
        }
        const requested = new URLSearchParams(window.location.search).get("job");
        const first = j.value.jobs.find((row) => row.name === requested)?.name ?? j.value.jobs[0]?.name ?? null;
        setJobName((n) => n ?? first);
        if (first) setSelection((sel) => sel ?? { kind: "job", id: first });
      } else setJobs([]);
      if (b.status === "fulfilled") setDesignBoards(b.value?.boards ?? []); else setDesignBoards([]);
      if (ai.status === "fulfilled") setAiStatus(ai.value);
      if (t.status === "fulfilled") setTools(t.value); else setTools([]);
      if (p.status === "fulfilled") setPlugins(p.value); else setPlugins([]);
      if (s.status === "fulfilled") setSpine(s.value);
      if (m.status === "fulfilled") setMeasures(m.value);
      const core = [t, p, s, m, j];
      const failed = core.filter((r) => r.status === "rejected");
      if (failed.length === core.length) {
        setEngine("offline");
        log("error", `Engine not reachable: ${failed[0].reason?.message ?? "no answer"}`);
        return;
      }
      if (isStaticSnapshot()) {
        setEngine("static");
        setTab((now) => (now === "build" ? "overview" : now));
        log("ok", `Static showcase loaded · ${j.value?.jobs?.length ?? 0} client jobs · ${t.value?.length ?? 0} HS tools (browser Preflight active)`);
      } else {
        setEngine("connected");
        log("ok", `Engine connected · ${t.value?.length ?? 0} HS tools · ${p.value?.length ?? 0} outside tools`);
      }
      failed.forEach((f) => log("error", f.reason?.message ?? "a request failed"));
    });
    return () => ctl.abort();
  }, [log]);

  useEffect(() => {
    try { window.localStorage.setItem(SIZES_KEY, JSON.stringify(sizes)); } catch { /* viewer preference only */ }
  }, [sizes]);

  useEffect(() => {
    try { window.localStorage.setItem(MODE_KEY, mode); } catch { /* viewer preference only */ }
  }, [mode]);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPaletteOpen((v) => !v); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const select = useCallback((next) => {
    setSelection(next);
    if (next?.kind === "job") {
      setHeldoutName(null);
      setJobName(next.id);
      setTab("jobs");
      setPane("view");
    } else if (next?.kind === "heldout") {
      setHeldoutName(next.id);
      setActiveJob(null);
      setAiOpen(false);
      setInspectorOpen(false);
      setTab("jobs");
      setPane("view");
    } else if (next?.kind === "board") {
      setSelectedBoardName(next.id);
      setTab("preflight");
      setPane("view");
    } else {
      setAiOpen(false);
      setInspectorOpen(true);
      setPane("inspector");
    }
  }, []);
  const selectJob = useCallback((name) => { setHeldoutName(null); setJobName(name); setSelection({ kind: "job", id: name }); setTab("jobs"); setPane("view"); }, []);
  const selectBoard = useCallback((name) => {
    setSelectedBoardName(name);
    if (name) {
      setSelection({ kind: "board", id: name });
      setTab("preflight");
      setPane("view");
    }
  }, []);
  const openAi = useCallback((seed = null) => {
    if (seed) setAiSeed({ ...seed, nonce: Date.now() });
    setInspectorOpen(false);
    setAiOpen(true);
    setPane("inspector");
  }, []);

  const onFieldChange = useCallback((toolName, field, value) => {
    setFormValues((v) => ({ ...v, [toolName]: { ...(v[toolName] ?? {}), [field]: value } }));
    setFormErrors((e) => (e[toolName]?.[field] ? { ...e, [toolName]: { ...e[toolName], [field]: undefined } } : e));
  }, []);

  const onLoadExample = useCallback((tool) => {
    setFormValues((v) => ({ ...v, [tool.name]: valuesFromArgs(tool.input_schema, EXAMPLES[tool.name]) }));
    setFormErrors((e) => ({ ...e, [tool.name]: {} }));
  }, []);

  const runWithArgs = useCallback(async (toolName, args, showResult = true) => {
    const id = `r${++seq.current}`;
    const started = performance.now();
    setRuns((r) => [{ id, tool: toolName, args, status: "running", env: null, error: null, ms: null, time: clock(), events: [] }, ...r].slice(0, 200));
    setActiveRunId(id);
    if (showResult) { setTab("result"); setPane("view"); }
    try {
      const onProgress = (events) => setRuns((r) => r.map((x) => (x.id === id && x.status === "running" ? { ...x, events } : x)));
      const env = await runToolJob(toolName, args, { onProgress });
      const status = env?.ok === false || (env?.problems?.length ?? 0) > 0 ? "problems" : "ok";
      setRuns((r) => r.map((x) => (x.id === id ? { ...x, env, status, ms: performance.now() - started } : x)));
      return { id, env };
    } catch (err) {
      setRuns((r) => r.map((x) => (x.id === id ? { ...x, status: "error", error: err.message, ms: performance.now() - started } : x)));
      return { id, error: err.message };
    }
  }, []);

  const onRun = useCallback((tool) => {
    const { args, errors } = argsFromValues(tool.input_schema, formValues[tool.name]);
    if (Object.keys(errors).length) { setFormErrors((e) => ({ ...e, [tool.name]: errors })); return; }
    return runWithArgs(tool.name, args);
  }, [formValues, runWithArgs]);

  const openTool = (name, args = {}) => {
    const tool = tools?.find((t) => t.name === name);
    if (!tool) return;
    setFormValues((v) => ({ ...v, [name]: valuesFromArgs(tool.input_schema, args) }));
    setFormErrors((e) => ({ ...e, [name]: {} }));
    select({ kind: "tool", id: name });
  };

  const activeRun = useMemo(() => runs.find((r) => r.id === activeRunId) ?? null, [runs, activeRunId]);
  const pluginNames = useMemo(() => new Set((plugins ?? []).map((p) => p.name)), [plugins]);
  const selectPlugin = useCallback((name) => select({ kind: "plugin", id: name }), [select]);

  const startDrag = (which) => (e) => {
    e.preventDefault();
    const start = { x: e.clientX, y: e.clientY, ...sizes };
    const move = (ev) => {
      setSizes((s) => {
        if (which === "left") return { ...s, left: clamp(start.left + ev.clientX - start.x, 200, 460) };
        if (which === "right") return { ...s, right: clamp(start.right - (ev.clientX - start.x), 280, 560) };
        return { ...s, bottom: clamp(start.bottom - (ev.clientY - start.y), 96, 480) };
      });
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); document.body.classList.remove("wb-dragging"); };
    document.body.classList.add("wb-dragging");
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const keyResize = (which) => (e) => {
    const d = e.key === "ArrowLeft" || e.key === "ArrowUp" ? -16 : e.key === "ArrowRight" || e.key === "ArrowDown" ? 16 : 0;
    if (!d) return;
    e.preventDefault();
    setSizes((s) => which === "left" ? { ...s, left: clamp(s.left + d, 200, 460) }
      : which === "right" ? { ...s, right: clamp(s.right - d, 280, 560) } : { ...s, bottom: clamp(s.bottom - d, 96, 480) });
  };

  const visibleTabs = useMemo(
    () => TABS.filter(([key]) => (key !== "result" || engine !== "static" || runs.length > 0) && (key !== "build" || engine !== "static")),
    [engine, runs.length],
  );

  const style = { "--wb-left": `${sizes.left}px`, "--wb-right": `${sizes.right}px`,
    "--wb-bottom": consoleOpen || pane === "console" ? `${sizes.bottom}px` : "34px" };

  const rightOpen = inspectorOpen || aiOpen;
  // Build is for somebody with a question and a drawer of broken things, so the engineer's panels stand aside on it.
  const calm = tab === "build" && !rightOpen;
  const goTab = (key) => {
    if (key === "build") { setInspectorOpen(false); setAiOpen(false); }
    setTab(key);
    setPane("view");
  };

  return (
    <div className="hs-bench" style={style} data-testid="bench" data-pane={calm ? "view" : pane} data-mode={mode} data-calm={calm || undefined}
      data-inspector={rightOpen ? "open" : "closed"}>
      <header className="wb-top">
        <div className="wb-brand">
          <span className="wb-mark" aria-hidden="true">HS</span>
          <span className="wb-brand-name">Hardware Splicer</span>
          <span className="wb-crumb">Workbench</span>
        </div>
        {tab !== "build" && <div className="wb-mode-seg" role="group" aria-label="View mode">
          {MODES.map(([key, label, hint]) => (
            <button key={key} type="button" aria-pressed={mode === key} title={hint} onClick={() => setMode(key)}>
              {label}
            </button>
          ))}
        </div>}
        {calm && <button type="button" className="wb-insp-toggle wb-to-workbench" onClick={() => goTab("overview")}>Engineering workbench</button>}
        <button type="button" className="wb-jump" onClick={() => setPaletteOpen(true)} aria-keyshortcuts="Control+K">
          <Icon name="search" size={14} />
          <span>Jump to a step, tool or outside tool</span>
          <kbd>Ctrl K</kbd>
        </button>
        {engine === "connected" && onNavigate && (
          <nav className="wb-links" aria-label="Other screens">
            <button type="button" onClick={() => onNavigate?.("home")}>Projects</button>
            <button type="button" onClick={() => onNavigate?.("library")}>Library</button>
            <button type="button" onClick={() => onNavigate?.("advanced")}>Advanced</button>
          </nav>
        )}
        {engine === "connected" && onNavigate && <select className="wb-workspace-switch" aria-label="Switch workspace" value="bench" onChange={e=>onNavigate(e.target.value)}>
          <option value="bench">Workbench</option><option value="home">Projects</option><option value="library">Library</option><option value="advanced">Advanced</option>
        </select>}
        <button type="button" className="wb-insp-toggle wb-ai-toggle" aria-pressed={aiOpen}
          onClick={() => {
            if (aiOpen) { setAiOpen(false); setPane("view"); }
            else { setInspectorOpen(false); setAiOpen(true); setPane("inspector"); }
          }} title="Open AI Co-Engineer & brief scoper">
          <Icon name="spark" size={13} /> AI Co-Engineer
        </button>
        <button type="button" className="wb-insp-toggle" aria-pressed={inspectorOpen}
          onClick={() => {
            if (inspectorOpen) { setInspectorOpen(false); setPane("view"); }
            else { setAiOpen(false); setInspectorOpen(true); setPane("inspector"); }
          }} title="Show or hide the Inspector panel">
          Inspector
        </button>
        <span className={`wb-engine is-${engine}`} role="status">
          <span className="wb-engine-dot" aria-hidden="true" />
          {engine === "connected" ? "Engine connected"
            : engine === "static" ? "Static showcase"
              : engine === "offline" ? "Engine offline"
                : "Connecting…"}
        </span>
      </header>

      <div className="wb-panes" role="tablist" aria-label="Panel">
        {[["explorer", "Browse"], ["view", "View"], ["inspector", "Inspector"], ["ai", "AI"], ["console", "Console"]].map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={k === "ai" ? pane === "inspector" && aiOpen : pane === k && !(k === "inspector" && aiOpen)} onClick={() => {
            if(k === "ai") { setAiOpen(true); setInspectorOpen(false); setPane("inspector"); }
            else if(k === "inspector") { setAiOpen(false); setInspectorOpen(true); setPane(k); }
            else setPane(k);
          }}>{l}</button>
        ))}
      </div>

      <div className="wb-body">
        <div className="wb-col wb-col-left">
          <Explorer tools={tools} plugins={plugins} jobs={jobs} heldoutJobs={heldoutJobs} boards={designBoards} selection={selection}
            onSelect={select} engine={engine} mode={mode} />
        </div>
        <div className="wb-split is-v" role="separator" aria-orientation="vertical" aria-label="Resize explorer" tabIndex={0}
          onPointerDown={startDrag("left")} onKeyDown={keyResize("left")} />
        <div className="wb-col wb-col-mid">
          <main className="wb-viewport">
            <div className="wb-tabs" role="tablist" aria-label="View">
              {visibleTabs.map(([key, label, icon]) => (
                <button key={key} type="button" role="tab" aria-selected={tab === key} className={tab === key ? "is-active" : ""}
                  onClick={() => goTab(key)}>
                  <Icon name={icon} size={14} />{label}
                  {key === "result" && runs.some((r) => r.status === "running") && <span className="wb-tab-busy" aria-label="running" />}
                </button>
              ))}
            </div>
            <div className="wb-view" role="tabpanel">
              {tab === "build" && <Suspense fallback={<p className="wb-note" style={{ padding: 20 }}>Loading…</p>}><BuildView engine={engine} seed={buildSeed} /></Suspense>}
              {tab === "overview" && (
                <OverviewView
                  measures={measures}
                  jobs={jobs}
                  boards={designBoards}
                  engine={engine}
                  aiStatus={aiStatus}
                  onOpenTab={(next) => { setTab(next); setPane("view"); }}
                  onSelectJob={selectJob}
                  onSelectBoard={selectBoard}
                  onAskAi={openAi}
                />
              )}
              {tab === "splice" && <SpliceView engine={engine} tools={tools} onExecute={(name, args) => runWithArgs(name, args, false)} onOpenRun={(id) => { setActiveRunId(id); setTab("result"); setPane("view"); }} onOpenTool={openTool} onAskAi={openAi} onCreateProject={onCreateProject}
                onDesign={(seed) => { setBuildSeed({ ...seed, nonce: Date.now() }); setTab("build"); setPane("view"); }} />}
              {tab === "jobs" && (heldoutName
                ? <HeldoutDeliveryView key={heldoutName} name={heldoutName} jobs={heldoutJobs} onSelectJob={(id)=>select({kind:"heldout",id})} onBack={jobName ? ()=>selectJob(jobName) : undefined} />
                : <JobsView name={jobName} jobs={jobs} onSelectJob={selectJob} mode={mode} onAskAi={openAi} onJobChange={setActiveJob} />)}
              {tab === "preflight" && (
                <PreflightView
                  mode={mode}
                  selectedBoardName={selectedBoardName}
                  onSelectBoard={setSelectedBoardName}
                  onAskAi={openAi}
                  onReportChange={setActivePreflight}
                />
              )}
              {tab === "tour" && <TourView spine={spine} />}
              {tab === "machine" && <MachineView spine={spine} />}
              {tab === "board" && <BoardView spine={spine} />}
              {tab === "measures" && <MeasuresView measures={measures} onSelectPlugin={selectPlugin} pluginNames={pluginNames} />}
              {tab === "result" && <ResultView run={activeRun} tools={tools} />}
            </div>
          </main>
          {consoleOpen ? <div className="wb-split is-h" role="separator" aria-orientation="horizontal" aria-label="Resize console" tabIndex={0}
            onPointerDown={startDrag("bottom")} onKeyDown={keyResize("bottom")} /> : <div className="wb-split is-h is-idle" aria-hidden="true" />}
          <div className="wb-col-console">
            <ConsolePanel runs={runs} system={system} activeRunId={activeRunId} open={consoleOpen || pane === "console"}
              onToggle={() => setConsoleOpen((v) => !v)}
              onOpenRun={(id) => { setActiveRunId(id); setTab("result"); setPane("view"); }} onClear={() => setRuns([])} />
          </div>
        </div>
        <div className="wb-split is-v wb-split-right" role="separator" aria-orientation="vertical" aria-label="Resize inspector" tabIndex={0}
          onPointerDown={startDrag("right")} onKeyDown={keyResize("right")} />
        <div className="wb-col wb-col-right">
          <AiCoEngineer
              open={aiOpen}
              onClose={() => { setAiOpen(false); setPane("view"); }}
              engine={engine}
              aiStatus={aiStatus}
              tab={tab}
              activeJob={activeJob}
              activePreflight={activePreflight}
              selectedBoardName={selectedBoardName}
              seed={aiSeed}
            />
          {!aiOpen && (
            <Inspector selection={selection} spine={spine} tools={tools} plugins={plugins} boards={designBoards} onSelect={select}
              formValues={formValues} formErrors={formErrors} onFieldChange={onFieldChange} onLoadExample={onLoadExample}
              onRun={onRun} runs={runs} engine={engine} mode={mode} onClose={() => { setInspectorOpen(false); setPane("view"); }} />
          )}
        </div>
      </div>

      <Palette open={paletteOpen} onClose={() => setPaletteOpen(false)} spine={spine} tools={tools} plugins={plugins} onSelect={select} />
    </div>
  );
}

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}
