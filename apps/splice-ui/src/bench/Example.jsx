import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { designBoardPreviewUrl, exampleModelUrl, fetchCircuits, fetchDesignBoardFile, fetchDesignBoardPricing, fetchExampleBoard, fetchJobKitText, fetchSpine, fetchTour, jobKitUrl, renderUrl } from "./benchApi.js";
import { CircuitDock, CircuitSheet } from "./Circuit.jsx";
import { bodiesOf, chosenIn, copperOf, keyOf, refsOf } from "./circuit.js";
import { Frame, Standing, Ways } from "./Frame.jsx";
import { useIde } from "./ide.jsx";
import { HeldoutDeliveryView } from "./HeldoutDeliveryView.jsx";
import { ProcessPane, splitVerdict } from "./JobsView.jsx";
import { Markdown } from "./markdown.jsx";
import { FittedPicture } from "./FittedPicture.jsx";
import { ofJob } from "./projectLinks.js";
import { Files, Parts } from "./ProjectPanels.jsx";
import { Reader } from "./Reader.jsx";
import { BoardView, MachineView, TourView } from "./views.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));
const ntd = (v) => `NT$${Math.round(Number(v)).toLocaleString("en-US")}`;
const cap = (t = "") => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}`;
const fileCap = (t = "") => (/^\S+\.\w{2,}/.test(t) ? t : cap(t)); // a file keeps its own letters
const STATES = /^(.*)-(broken|used|cracked|scrapped|dead|old)$/;
/** "printer-3d-broken" as a person says it: broken 3D printer. */
const donorName = (id) => { const m = STATES.exec(String(id)); const what = (m ? m[1] : String(id)).replace(/[-_]/g, " ").replace(/\bprinter 3d\b/, "3D printer").replace(/\bphone android\b/, "Android phone").replace(/\b3d\b/g, "3D"); return m ? `${m[2]} ${what}` : what; };
const KIND = [[/\.(md|txt)$/i, "document"], [/\.(step|stp|stl|glb)$/i, "model"], [/\.(kicad_\w+|gbr|drl)$/i, "board"], [/\.(ino|cpp|h|st|py)$/i, "firmware"], [/\.(cir|net|sp)$/i, "circuit"], [/\.(svg|png|jpe?g|pdf|dxf)$/i, "drawing"]];
const kindOf = (path) => (KIND.find(([re]) => re.test(path)) ?? [null, "data"])[1];
const words = (key) => cap(key.replace(/_/g, " "));
const FOOT = "An example. Designed and tested on the computer; it has not been built, wired or measured.";

/** What the job's own tests said. Its record does not list what they left out, so it is never green; and older tests are named as such. */
function standingOf(job) {
  if (job.ok == null) return { tone: "unknown", label: "Not designed yet" };
  if (!job.ok) return { tone: "problems", label: "Not finished" };
  return { tone: "partly", label: job.verdict_suite === "older" ? "Worked in older tests" : "Worked in simulation" };
}

const FROM_KIT = [["assembly.md", "How to put it together"], ["frame.md", "The frame"], ["wiring.md", "Wiring"], ["test_procedure.md", "Test these before you power it"], ["sequence.md", "What it does, step by step"], ["params.md", "Its settings"]];

function KitText({ job, path }) {
  const [text, setText] = useState(null);
  useEffect(() => {
    const ctrl = new AbortController();
    fetchJobKitText(job, path, ctrl.signal).then(setText).catch((err) => { if (!ctrl.signal.aborted) setText(`This could not be opened: ${err.message}`); });
    return () => ctrl.abort();
  }, [job, path]);
  return text == null ? <p className="bd-quiet" role="status">Opening…</p> : <Markdown text={text} />;
}

function JobSteps({ job }) {
  const docs = FROM_KIT.filter(([path]) => job.kit.some((f) => f.path === path));
  const [open, setOpen] = useState(() => new Set(docs.slice(0, 1).map(([p]) => p)));
  if (!docs.length) return <p className="bd-quiet">There are no steps for this one.</p>;
  return docs.map(([path, name]) => (
    <details key={path} open={open.has(path)} onToggle={(e) => { const on = e.currentTarget.open; setOpen((s) => { if (s.has(path) === on) return s; const n = new Set(s); if (on) n.add(path); else n.delete(path); return n; }); }}>
      <summary>{name}</summary>{open.has(path) && <KitText job={job.name} path={path} />}</details>));
}

function jobParts(job) {
  const rows = job.bom.map((l) => ({ name: l.part || l.item || "Part", qty: l.qty ?? 1, unit_ntd: l.unit_price_ntd ?? null,
    old: l.origin === "salvaged",
    says: l.origin === "salvaged" ? `Donor: ${donorName(l.donor || "not named")}` : [l.maker, l.part_number].filter(Boolean).join(" ") }));
  return { rows, total_ntd: Math.round(rows.reduce((sum, r) => sum + (Number(r.qty) || 0) * (Number(r.unit_ntd) || 0), 0)),
    unpriced: rows.filter((r) => r.unit_ntd == null).length, reused: job.bom.filter((l) => l.origin === "salvaged").length, to_find: 0 };
}

function JobTests({ job, onTools }) {
  const groups = Object.entries(job.report || {}).filter(([k]) => job.tally?.[k]);
  if (!groups.length) return <p>{job.ok == null ? "Nothing has been designed or run yet." : "What its tests measured is in the full record."}</p>;
  return (
    <>
      {groups.map(([name, rows]) => <section key={name}><h3>{words(name)}: {job.tally[name].passed} of {job.tally[name].total} worked</h3>
        <ul className="bd-runs">{Object.entries(rows).map(([what, said]) => { const ok = splitVerdict(said)[0] === "pass";
          return <li key={what} data-result={ok ? "passed" : "failed"}><span>{cap(what.replace(/_/g, " "))}</span><span className="bd-ruling">{ok ? "Worked" : "Did not"}</span></li>; })}</ul></section>)}
      {job.verdict_suite !== "current" && <p className="bd-quiet">{job.verdict_suite === "older" ? "HS's tests have grown since. This design has not been run against the new ones." : "HS did not record which version of its tests this was."}</p>}
      <button type="button" className="bd-link" onClick={onTools}>Every round, run and price check</button>
    </>
  );
}

/** The paragraphs of the request a reader can follow: the translation where the client wrote in Chinese. */
function asked(job) {
  const s = job.sections || [];
  return (s.find((x) => /translat/i.test(x.heading)) ?? s.find((x) => /request/i.test(x.heading)) ?? s[0])?.text ?? "";
}

function JobOverview({ job, onPanel }) {
  const runs = Object.values(job.tally || {}).reduce((a, t) => [a[0] + t.passed, a[1] + t.total], [0, 0]);
  const rows = [["parts", "Parts and cost", job.quote_ntd ? `Quoted at ${ntd(job.quote_ntd)}` : `${job.bom.length} parts`],
    ["steps", "Build steps", "How to put it together"], ["tests", "Tests", runs[1] ? `${runs[0]} of ${runs[1]} worked` : "In the full record"], ["files", "Files", `${job.kit.length} files`]];
  const text = asked(job);
  return (
    <>
      <p className="bd-says">{job.intro.split(/(?<=\.)\s/)[0]}</p>
      {job.ok != null && <ul className="bd-goes">{rows.map(([k, name, line]) => <li key={k}><button type="button" onClick={() => onPanel(k)}><strong>{name}</strong><span>{line}</span></button></li>)}</ul>}
      {text && <section><h3>What was asked for</h3><div className="bd-clip"><Markdown text={text} /></div></section>}
    </>
  );
}

function JobPage({ record, panel, doc, onPanel, onTools, onRead }) {
  const { job, traces, error } = record;
  const circuit = useCircuit("job", job?.name);
  const [way, setWay] = useState(null);
  const [which, setWhich] = useState(null);
  const [torn, setTorn] = useState([]); // drawings that cannot be opened
  if (error) return <div className="bd-page bd-one"><p className="bd-error" role="alert">There is no example at this address.</p></div>;
  if (!job) return <div className="bd-page bd-one"><p className="bd-quiet" role="status">Opening the example…</p></div>;
  const files = job.kit.map((f) => ({ ...f, kind: kindOf(f.path) }));
  if (doc) return <Reader title={cap(job.title)} store={ofJob(job.name)} files={files} path={doc} name={doc.split("/").pop()} onRead={onRead} onBack={() => onRead(null)} />;
  const drawings = job.kit.filter((f) => f.type.startsWith("image/") && !torn.includes(f.path));
  const first = drawings.find((f) => f.path === job.picture) ?? drawings[0];
  const drawing = drawings.find((f) => f.path === which) ?? first;
  const at = way ?? (circuit.stage ? "3d" : drawing ? "drawing" : job.traces ? "test" : "none");
  const ways = [...(circuit.stage ? [["3d", "3D"]] : []), ...(drawing ? [["drawing", drawing.type === "image/png" ? "Picture" : "Drawing"]] : []), ...(job.traces ? [["test", "Watch a test"]] : [])];
  const photo = at === "drawing" && /\.png$/i.test(drawing.path);
  const look = at === "none" ? <div className="bd-drawn"><div className="bd-far"><h2>{torn.length ? "Its drawing cannot be opened" : "This one was never drawn"}</h2><p>{torn.length ? `${torn[0]} has a fault in it. It is under Files.` : job.ok == null ? "It is a request nobody has designed yet." : "What it does have is under Files."}</p></div></div> : <>
    {at === "3d" ? circuit.stage : <div className="bd-view is-paper">{at === "drawing" ? photo ? <FittedPicture src={jobKitUrl(job.name, drawing.path)} alt={`Picture of ${job.title}`} onError={() => setTorn((t) => [...t, drawing.path])} />
      : <img className="bd-drawing" src={jobKitUrl(job.name, drawing.path)} alt={`Drawing of ${job.title}`} onError={() => setTorn((t) => [...t, drawing.path])} />
      : <ProcessPane job={job} traces={traces} />}</div>}
    {(ways.length > 1 || drawings.length > 1) && <div className="bd-view-bar"><Ways ways={ways} at={at} onPick={setWay} />
      <p>{at === "test" ? "Simulated, not measured." : "Drawn by HS. Nothing has been built."}</p>
      {at !== "3d" && drawings.length > 1 && <select aria-label="Show another drawing" value={drawing.path} onChange={(e) => { setWhich(e.target.value); setWay("drawing"); }}>{drawings.map((f) => <option key={f.path} value={f.path}>{cap(f.path.split("/").pop().replace(/\.\w+$/, "").replace(/_/g, " "))}</option>)}</select>}</div>}
  </>;
  const tools = () => onTools("list");
  const panels = [["overview", "Overview", <JobOverview job={job} onPanel={onPanel} />], ...(job.ok == null ? [] : [
    ["parts", "Parts and cost", <><Parts parts={jobParts(job)} />{job.quote_ntd && <p>Quoted to the client at {ntd(job.quote_ntd)}{job.quote_ntd > jobParts(job).total_ntd ? ", with work and tax" : ""}.</p>}</>],
    ["steps", "Build steps", <JobSteps job={job} />],
    ["tests", "Tests", <JobTests job={job} onTools={() => onTools("record")} />],
    ["files", "Files", <Files store={ofJob(job.name)} files={files} onRead={onRead} />],
  ]), ...circuit.panels];
  return <Frame title={cap(job.title)} standing={<Standing as={standingOf(job)} />} look={look} panels={panels} panel={panel} onPanel={onPanel} onTools={tools} foot={FOOT} under={circuit.under} sheet={circuit.sheet} />;
}

/** The circuit of an example: its board in 3D, the table under it, and what is chosen beside it; on a narrow screen the table is a page of its own. */
function useCircuit(kind, name) {
  const { wide } = useIde();
  const [circuits, setCircuits] = useState([]); const [chosen, setChosen] = useState(null);
  const [path, setPath] = useState(null); const [plate, setPlate] = useState(null); // the board that is shown, and its copper
  const [which, setWhich] = useState(0); // the circuit in the table
  const [units, setUnits] = useState([]); const [lit, setLit] = useState(false);
  useEffect(() => {
    setCircuits([]); setChosen(null); setPath(null); if (!name) return undefined;
    const ctrl = new AbortController();
    fetchCircuits(kind, name, ctrl.signal).then((c) => { if (ctrl.signal.aborted) return; setCircuits(c?.circuits ?? []); const i = Math.max(0, (c?.circuits ?? []).findIndex((x) => x.board)); setWhich(i); setPath(c?.circuits?.[i]?.board ?? null); }).catch(() => {}); // an engine from before this has none
    return () => ctrl.abort();
  }, [kind, name]);
  const geometry = useCallback(() => fetchExampleBoard(kind, name, path).then((b) => { setPlate({ ...b, path }); return b; }), [kind, name, path]);
  const at = chosenIn(circuits, chosen); const here = Boolean(at) && at.circuit.board === path;
  const bodies = useMemo(() => (here ? bodiesOf(at, { units, onBoard: true, parts: [] }) : []), [chosen, here, units]); // eslint-disable-line react-hooks/exhaustive-deps
  const paint = useMemo(() => ({ colourOf: null, chosen: new Set(bodies), bad: new Set(), later: null }), [bodies]);
  const copper = useMemo(() => (here && at.kind === "net" && plate?.path === path ? { ...copperOf(plate, at.id), kind: at.thing.kind } : null), [chosen, here, plate, path]); // eslint-disable-line react-hooks/exhaustive-deps
  const labels = useMemo(() => { const refs = here ? refsOf(at) : []; return !refs.length || refs.length > 24 ? null : refs.filter((r) => units.includes(r)).map((r) => ({ units: [r], text: r, main: at.kind === "part" })); }, [chosen, here, units]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!circuits.length) return { panels: [] };
  const pick = (key) => { const to = chosenIn(circuits, key); if (to?.circuit.board) setPath(to.circuit.board); setChosen((c) => (c === key ? null : key)); };
  const n = circuits.findIndex((c) => c.board === path);
  const sheet = at && <CircuitSheet key={chosen} at={at} onPick={pick} onClose={() => setChosen(null)} />;
  const show = (i) => { setWhich(i); setChosen(null); if (circuits[i].board) setPath(circuits[i].board); };
  const table = <CircuitDock circuits={circuits} chosen={chosen} onPick={pick} shown={which} onShow={show} />;
  const stage = path && <div className="ide-stage"><div className="bd-view"><Suspense fallback={<p className="bd-stage-note">Opening the board…</p>}><ModelViewer3D key={path} url={exampleModelUrl(kind, name, path)} zUp={false} title={name} drawn={!lit} paint={paint} board={geometry} copper={copper} labels={labels}
    tools={wide ? {} : null} onUnits={setUnits} onPick={(unit) => setChosen(unit && circuits[n]?.parts.some((p) => p.ref === unit) ? keyOf(n, "part", unit) : null)} /></Suspense></div>
    {wide && <div className="ide-looks"><Ways ways={[["drawn", "Outlined"], ["lit", "As it looks"]]} at={lit ? "lit" : "drawn"} onPick={(k) => setLit(k === "lit")} /></div>}
    <p className="dk-says">Computer model. Nothing has been built. A plain block stands for a part whose shape nobody published.</p></div>;
  return { sheet: wide ? sheet : null, stage, panels: wide ? [] : [["circuit", "Circuit", <>{sheet}{table}</>]],
    under: wide ? <section className="ide-dock ct-under" aria-label="Circuit"><h2 className="ide-head">Circuit</h2><div className="ide-dock-body" tabIndex={0}>{table}</div></section> : null };
}

function BoardPage({ board, panel, onPanel, onTools }) {
  const circuit = useCircuit("board", board?.name);
  const [text, setText] = useState(null);
  const [prices, setPrices] = useState(null);
  useEffect(() => {
    if (!board) return undefined;
    const ctrl = new AbortController();
    if (board.has_result) fetchDesignBoardFile(board.name, "RESULT.md", ctrl.signal).then(setText).catch(() => setText(""));
    fetchDesignBoardPricing(board.name, ctrl.signal).then(setPrices).catch(() => setPrices({ status: "none" }));
    return () => ctrl.abort();
  }, [board]);
  if (!board) return <div className="bd-page bd-one"><p className="bd-error" role="alert">There is no example at this address.</p></div>;
  const [, short, around] = /^(.*?)\s*(?:\((.*)\))?$/.exec(board.title);
  const panels = [
    ["overview", "Overview", <><p className="bd-says">A circuit board HS drew from a public project's description, then routed and checked in KiCad.</p>{around && <p>Built around {around}.</p>}
      <dl className="bd-facts"><div><dt>Parts</dt><dd>{board.parts_count}</dd></div><div><dt>Connections</dt><dd>{board.nets_count}</dd></div>
        {board.size_mm && <div><dt>Size</dt><dd>{board.size_mm[0]} × {board.size_mm[1]} mm</dd></div>}</dl></>],
    ["parts", "Parts and cost", <BoardPrices prices={prices} />],
    ["tests", "Tests", board.has_result ? text == null ? <p className="bd-quiet" role="status">Opening…</p> : <Markdown text={text} /> : <p>What was checked on this board was not written down.</p>], ...circuit.panels,
  ];
  return <Frame title={short} standing={<Standing as={{ tone: "unknown", label: "Example" }} />} panels={panels} panel={panel} onPanel={onPanel} onTools={() => onTools("list")} foot={FOOT} under={circuit.under} sheet={circuit.sheet}
    look={circuit.stage || <><div className="bd-view is-paper">{board.has_preview ? <FittedPicture src={designBoardPreviewUrl(board.name)} alt={`${short}, drawn by KiCad`} /> : <div className="bd-nothing"><p>This board has no picture.</p></div>}</div>
      <div className="bd-view-bar"><p>Computer picture. Nothing has been built, and a part with no published shape shows as bare pads.</p></div></>} />;
}

function BoardPrices({ prices }) {
  if (!prices) return <p className="bd-quiet" role="status">Looking up the parts…</p>;
  if (prices.status !== "ok" || !prices.lines?.length) return <p>No prices were found for its parts.</p>;
  const { summary } = prices;
  return (
    <div data-testid="board-pricing-audit">
      <p>US${Number(summary.per_board_usd || 0).toFixed(2)} / board for the {summary.matched_groups} of {summary.total_groups} kinds of part HS could price{prices.prices_as_of ? `, ${prices.prices_as_of.slice(0, 10)}` : ""}.</p>
      <div className="wb-table-scroll"><table className="wb-table bd-parts"><thead><tr><th scope="col">Part</th><th scope="col" className="num">Qty</th><th scope="col" className="num">US$ each</th></tr></thead>
        <tbody>{prices.lines.map((r, i) => <tr key={i}><th scope="row">{r.mpn || r.value}<small>{(r.refs || []).join(", ")}{r.lcsc ? ` · LCSC ${r.lcsc}` : ""}{r.stock === 0 ? " · out of stock" : ""}</small></th>
          <td className="num">{r.qty}</td><td className="num">{Number(r.unit_usd || 0).toFixed(4)}</td></tr>)}</tbody></table></div>
      <p className="bd-quiet">{prices.claim_boundary}</p>
    </div>
  );
}

const STEP_SAYS = { clean: "Nothing wrong found", failed: "Found faults", recorded: "Done", not_run: "Not run", unknown: "Not written down" };

/** The two designs with a guided 3D view: the view is the page, and the panel says what was checked. */
function ShownPage({ id, look, panel, onPanel, onTools }) {
  const [spine, setSpine] = useState(null);
  const [tour, setTour] = useState(null);
  const [way, setWay] = useState(look === "layers" ? "layers" : "tour");
  const arm = id === "robot-arm";
  const circuit = useCircuit("example", id === "servo-board" ? id : null);
  useEffect(() => {
    const ctrl = new AbortController();
    fetchSpine(ctrl.signal).then(setSpine).catch(() => { if (!ctrl.signal.aborted) setSpine({ steps: [] }); });
    if (!arm) fetchTour(ctrl.signal).then(setTour).catch(() => {});
    return () => ctrl.abort();
  }, [arm]);
  if (!arm && id !== "servo-board") return <div className="bd-page bd-one"><p className="bd-error" role="alert">There is no example at this address.</p></div>;
  const run = spine?.run;
  const panels = arm ? [["overview", "Overview", <>
    <p className="bd-says">A small robot arm in two versions. Step through what it had to do, how its motors were chosen, how it fits together, and what changed.</p>
    <p>Version B uses cheaper motors. Where a figure fails or was never worked out, the view says so.</p></>]]
    : [["overview", "Overview", <><p className="bd-says">{tour?.summary ?? "A circuit board that drives the motors of a robot arm."}</p>
      {tour?.authored && <p className="bd-quiet">{tour.authored}</p>}
      {run?.not_checked?.length > 0 && <section><h3>Not checked</h3><ul>{run.not_checked.map((t) => <li key={t}>{t}</li>)}</ul></section>}</>],
    ["tests", "Tests", <ul className="bd-runs">{(spine?.steps ?? []).map((s) => <li key={s.key} data-result={s.run.outcome === "failed" ? "failed" : s.run.outcome === "clean" ? "passed" : "not tested"}>
      <span>{s.title}</span><span className="bd-ruling">{STEP_SAYS[s.run.outcome] ?? s.run.outcome}</span>{s.run.line && <span className="bd-quiet">{fileCap(s.run.line)}</span>}</li>)}</ul>], ...circuit.panels];
  return <Frame wide title={arm ? "Desktop robot arm" : "Servo controller board"} standing={<Standing as={{ tone: "unknown", label: "Example" }} />} panels={panels} panel={panel} onPanel={onPanel}
    onTools={() => onTools("list")} foot={FOOT} under={circuit.under} sheet={circuit.sheet} look={<><img className="bd-shown" src={renderUrl(arm ? "arm" : "board")} alt="" /><div className="bd-view is-stage">{arm ? <MachineView spine={spine} /> : way === "tour" ? <TourView spine={spine} /> : <BoardView spine={spine} />}</div>
      {!arm && <div className="bd-view-bar"><Ways ways={[["tour", "How it works"], ["layers", "Layers"]]} at={way} onPick={setWay} /><p>Computer model. Nothing has been built.</p></div>}</>} />;
}

/** One example, on the page a project has. ``record`` is the opened job; ``onTools(tool)`` opens an expert tool on it. */
export function ExamplePage({ kind, id, look, record, boards, archive, panel, doc, onRead, onPanel, onTools, onOpen, onAll }) {
  if (kind === "job") return <JobPage key={id} record={record} panel={panel} doc={doc} onRead={onRead} onPanel={onPanel} onTools={onTools} />;
  if (kind === "heldout") return <HeldoutDeliveryView key={id} name={id} jobs={archive ?? []} onSelectJob={(name) => onOpen({ kind, id: name })} onBack={onAll} />;
  if (kind === "board") return boards == null ? <div className="bd-page bd-one"><p className="bd-quiet" role="status">Opening the example…</p></div>
    : <BoardPage key={id} board={boards.find((b) => b.name === id)} panel={panel} onPanel={onPanel} onTools={onTools} />;
  return <ShownPage key={id} id={id} look={look} panel={panel} onPanel={onPanel} onTools={onTools} />;
}
