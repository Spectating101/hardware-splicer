import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { AskAi } from "./AskAi.jsx";
import { fetchDesignBoardFile, fetchJobKitText } from "./benchApi.js";
import { getBoard, modelUrl, readText } from "./buildsApi.js";
import { outcome, whatIsWrong } from "./buildWords.js";
import { EXAMPLES } from "./catalog.js";
import { Icon } from "./icons.jsx";
import { PlaceHead } from "./ide.jsx";
import { JobsView } from "./JobsView.jsx";
import { Catalogue, PluginSheet, RunList, ToolSheet } from "./panels.jsx";
import { PreflightView } from "./PreflightView.jsx";
import { argsFromValues, filesFor, insideProject, valuesFromArgs } from "./SchemaForm.jsx";
import { MeasuresView, ResultView } from "./views.jsx";
import { canUseWebGL } from "./webgl.js";

const CadEditor = lazy(() => import("./CadEditor.jsx"));
const BoardViewer3D = lazy(() => import("./BoardViewer3D.jsx"));
const CIRCUIT = /\.(kicad_sch|net|cir|sp|st)$|(^|\/)boards?\/[^/]+\/design\.json$|electrical\/[^/]+\/design\.json$/i;
const last = (path) => path.split("/").pop();

/**
 * What an expert tool is opened on: a project, an example, or nothing.
 * ``paths`` are its files as a tool is given them, ``circuits`` those the circuit check can read.
 */
export function subjectOf({ place, project, record, boards }) {
  if (place.at === "project") {
    const { build, made } = project;
    if (!build || !made) return null;
    const paths = made.files.map((f) => f.path);
    return { key: build.id, build: build.id, title: build.title, paths, folder: "design",
      steps: made.files.filter((f) => f.edits), boards: paths.filter((p) => p.endsWith(".kicad_pcb")), best: made.best_model,
      circuits: paths.filter((p) => CIRCUIT.test(p)).map((p) => ({ name: last(p), path: p, read: (signal) => readText(build.id, p, signal) })),
      about: { project: build.title, asked_for: build.request.goal, stands: outcome(build, made).label, wrong: [...(build.reading?.open ?? []).map((f) => f.says), ...whatIsWrong(build, made)], not_tested: made.not_tested.map((n) => `${n.quote} (${n.why})`), files: paths } };
  }
  if (place.at === "example" && place.kind === "job") {
    const { job } = record;
    if (!job) return null;
    const paths = job.kit.map((f) => `${job.source}/design/${f.path}`);
    return { key: job.name, title: `${job.title[0].toUpperCase()}${job.title.slice(1)}`, paths, folder: `${job.source}/design`, steps: [], boards: [], job,
      circuits: job.kit.filter((f) => CIRCUIT.test(f.path)).map((f) => ({ name: last(f.path), path: f.path, read: (signal) => fetchJobKitText(job.name, f.path, signal) })) };
  }
  if (place.at === "example" && place.kind === "board") {
    const board = boards?.find((b) => b.name === place.id);
    if (!board) return null;
    return { key: board.name, title: board.title, paths: [], folder: null, steps: [], boards: [], board: board.name,
      circuits: [{ name: `${board.name}/design.json`, path: "design.json", read: (signal) => fetchDesignBoardFile(board.name, "design.json", signal) }] };
  }
  if (place.at === "example") {
    const bus = place.id === "servo-board";
    const base = bus ? "projects/hs-bus-a/kicad/hs_bus_a" : "projects/hs-arm-a";
    return { key: place.id, title: bus ? "Servo controller board" : "Desktop robot arm", folder: null, steps: [], boards: [], circuits: [],
      paths: bus ? [`${base}.kicad_pcb`, `${base}.kicad_sch`, `${base}.kicad_pro`] : [`${base}/print/gripper_jaw.step`, `${base}/print/gripper_jaw.stl`] };
  }
  return null;
}

/** The tools a person can open here, each with the file it opens on. A tool with nothing to open is not offered. */
export function toolsFor(subject, count) {
  const board = subject?.boards.find((p) => p === subject.best) ?? subject?.boards[0];
  return [
    subject?.steps.length && ["cad", "cube", "Edit the shape", "Change the 3D model in SolidCraft. It saves a new file and leaves the design as it is."],
    board && ["board", "layers", "Lift the board's layers apart", `Copper, mask, printing and parts of ${last(board)}, one by one.`],
    ["check", "check", "Check a circuit", subject?.circuits.length ? `Looks for wiring mistakes in ${subject.circuits.length === 1 ? subject.circuits[0].name : `its ${subject.circuits.length} circuit files`}, or in a file of yours.` : "Drop in a circuit file and see which wiring mistakes it has. The file stays on this computer."],
    subject?.job && ["record", "result", "The full record", "Every design round, test run and price check of this example."],
    ["ask", "spark", subject ? "Ask an AI about it" : "Ask an AI", subject?.build ? "It is given what this project's papers, parts list and program say, so the answer is about this design." : subject ? "It is given this example's figures, not its files." : "A question about hardware, without a project."],
    ["all", "tool", "Run one tool yourself", `The ${count ? `${count} ` : ""}tools HS designs with: strength, routing, power, prices and more.${subject?.paths.length ? " They open on this project's files." : ""}`],
    ["measures", "chart", "How good HS's checks are", "HS and other tools on the same faults, with what each one missed."],
  ].filter(Boolean);
}

function ToolList({ offered, onPick }) {
  return <ul className="bd-tools">{offered.map(([key, icon, name, says]) => <li key={key}><button type="button" onClick={() => onPick(key)}>
    <Icon name={icon} size={20} /><strong>{name}</strong><span>{says}</span><Icon name="chevron" size={14} /></button></li>)}</ul>;
}

function CadTool({ subject, onSaved, onClose }) {
  const whole = subject.steps.find((f) => f.path === subject.best) ?? subject.steps.find((f) => /_open\.|assembl/i.test(f.path)) ?? subject.steps[0];
  const [path, setPath] = useState(whole.path);
  return (
    <div className="bd-tool-fill">
      {subject.steps.length > 1 && <label className="bd-pick">Part<select value={path} onChange={(e) => setPath(e.target.value)}>{subject.steps.map((f) => <option key={f.path} value={f.path}>{f.path.replace(/^design\//, "")}</option>)}</select></label>}
      <Suspense fallback={<p className="bd-quiet bd-pad">Opening SolidCraft…</p>}><CadEditor key={path} buildId={subject.build} path={path} onSaved={onSaved} onClose={onClose} /></Suspense>
    </div>
  );
}

function BoardTool({ subject }) {
  const [path, setPath] = useState(subject.boards.find((p) => p === subject.best) ?? subject.boards[0]);
  const [state, setState] = useState({ board: null, error: "" });
  useEffect(() => {
    const ctrl = new AbortController();
    setState({ board: null, error: "" });
    getBoard(subject.build, path, ctrl.signal).then((board) => setState({ board, error: "" })).catch((err) => { if (!ctrl.signal.aborted) setState({ board: null, error: err.message }); });
    return () => ctrl.abort();
  }, [subject.build, path]);
  return (
    <div className="bd-tool-fill">
      {subject.boards.length > 1 && <label className="bd-pick">Board<select value={path} onChange={(e) => setPath(e.target.value)}>{subject.boards.map((p) => <option key={p} value={p}>{p.replace(/^design\//, "")}</option>)}</select></label>}
      {state.error ? <p className="bd-error bd-pad" role="alert">{state.error}</p> : !canUseWebGL() ? <p className="bd-quiet bd-pad">This browser cannot draw 3D.</p>
        : !state.board ? <p className="bd-quiet bd-pad" role="status">Reading the board…</p>
        : <Suspense fallback={<p className="bd-quiet bd-pad">Opening the board…</p>}><BoardViewer3D key={path} board={state.board} modelUrl={modelUrl(subject.build, path)} title={last(path)} /></Suspense>}
    </div>
  );
}

/** Every tool, its inputs filled with the open project's files, and what it answered. */
function AllTools({ subject, box, engine, runs, run, runId, onRun, onPick, onOpenRun }) {
  const [values, setValues] = useState({});
  const [errors, setErrors] = useState({});
  const { tools, plugins, spine } = box;
  const plugin = plugins?.find((p) => p.name === run);
  const found = tools?.find((t) => t.name === run);
  const tool = useMemo(() => (found && subject?.build ? insideProject(found) : found), [found, subject?.build]);
  const suggest = useMemo(() => (tool && subject ? filesFor(tool, [subject.best, ...subject.paths.filter((p) => p !== subject.best)].filter(Boolean), subject.folder) : {}), [tool, subject]);
  const own = tool && { ...Object.fromEntries(Object.entries(suggest).filter(([k]) => tool.input_schema.required?.includes(k)).map(([k, list]) => [k, list[0]])), ...values[tool.name] };
  const change = (field, value) => { setValues((v) => ({ ...v, [tool.name]: { ...v[tool.name], [field]: value } })); setErrors((e) => ({ ...e, [tool.name]: { ...e[tool.name], [field]: undefined } })); };
  const go = () => {
    const { args, errors: bad } = argsFromValues(tool.input_schema, own);
    setErrors((e) => ({ ...e, [tool.name]: bad }));
    if (!Object.keys(bad).length) onRun(tool.name, args);
  };
  const example = !subject && tool && EXAMPLES[tool.name];
  const shown = runs.find((r) => r.id === runId && r.tool === tool?.name) ?? runs.find((r) => r.tool === tool?.name);
  return (
    <div className="bd-all-tools" data-picked={tool || plugin ? "" : undefined}>
      <Catalogue tools={tools} plugins={plugins} selection={plugin ? { kind: "plugin", id: plugin.name } : tool ? { kind: "tool", id: tool.name } : null} onSelect={(s) => onPick(s.id)} />
      <div className="bd-one-tool">
        {(tool || plugin) && <button type="button" className="bd-link bd-back-list" onClick={() => onPick(null)}>All tools</button>}
        {!tool && !plugin && <div className="bd-pad bd-choose"><p>{run && tools ? `HS has no tool called ${run}.` : "Pick a tool from the list, or type what you want to know."}</p></div>}
        {plugin && <PluginSheet plugin={plugin} spine={spine} />}
        {tool && <ToolSheet tool={tool} suggest={suggest} values={own} errors={errors[tool.name]} onChange={change} onRun={go} runs={runs} engine={engine}
          onLoadExample={example ? () => setValues((v) => ({ ...v, [tool.name]: valuesFromArgs(tool.input_schema, example) })) : undefined} />}
        {tool && shown && <ResultView run={shown} />}
        <RunList runs={runs} activeRunId={shown?.id} onOpenRun={onOpenRun} />
      </div>
    </div>
  );
}

/** The expert tools, inside the project they were opened from. */
export function ExpertTools({ place, subject, waiting, box, engine, runs, runId, record, seed, onRun, onOpenRun, onPick, onBack, onSaved, onOlder }) {
  const [report, setReport] = useState(null);
  const offered = toolsFor(subject, box.tools?.length);
  const at = offered.find(([k]) => k === place.tool);
  const key = waiting ? "wait" : at?.[0] ?? "list";
  const { plugins, measures, aiStatus } = box;
  const names = useMemo(() => new Set((plugins ?? []).map((p) => p.name)), [plugins]);
  return (
    <div className="bd-page bd-one bd-expert" data-testid="expert-tools">
      <PlaceHead className="bd-head bd-trail">
        {subject && <><button type="button" className={`bd-link${at && !waiting ? " is-far" : ""}`} onClick={onBack}>{subject.title}</button><Icon name="chevron" size={12} /></>}
        {at && !waiting ? <><button type="button" className="bd-link" onClick={() => onPick("list")}>Expert tools</button><Icon name="chevron" size={12} /><h1>{at[2]}</h1></> : <h1>Expert tools</h1>}
      </PlaceHead>
      <div className={`bd-tool is-${key}`}>
        {key === "wait" && <p className="bd-quiet bd-pad" role="status">Opening the project…</p>}
        {key === "list" && <div className="bd-tool-page"><ToolList offered={offered} onPick={onPick} />
          {onOlder && !subject && <p className="bd-quiet">The <button type="button" className="bd-link" onClick={onOlder}>developer screens</button> of the older project workspace are still here.</p>}</div>}
        {key === "cad" && <CadTool subject={subject} onSaved={onSaved} onClose={onBack} />}
        {key === "board" && <BoardTool subject={subject} />}
        {key === "check" && <PreflightView key={subject?.key ?? "none"} files={subject?.circuits ?? []} onReportChange={setReport} />}
        {key === "record" && <JobsView record={record} onAskAi={() => onPick("ask")} />}
        {key === "ask" && <div className="bd-tool-page"><AskAi engine={engine} aiStatus={aiStatus} tab={subject?.job ? "jobs" : subject ? "project" : "question"} activeJob={subject?.job}
          activePreflight={report?.report ? report : null} project={subject?.about} build={subject?.build} selectedBoardName={subject?.board} seed={seed} /></div>}
        {key === "all" && <AllTools subject={subject} box={box} engine={engine} runs={runs} run={place.run} runId={runId} onRun={onRun} onOpenRun={onOpenRun} onPick={(run) => onPick("all", run)} />}
        {key === "measures" && <MeasuresView measures={measures} pluginNames={names} onSelectPlugin={(name) => onPick("all", name)} />}
      </div>
    </div>
  );
}
