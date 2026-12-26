import { useCallback, useEffect, useRef, useState } from "react";
import { bundleUrl, getBuild, getMade, getProgress, pictureUrl, stopBuild } from "./buildsApi.js";
import { ago, didWhat, outcome, sectionsOf } from "./buildWords.js";
import { BuyCheck } from "./BuyCheck.jsx";
import { Desk } from "./Desk.jsx";
import { Standing } from "./Frame.jsx";
import { Between } from "./Idea.jsx";
import { PlaceHead, useIde } from "./ide.jsx";
import { KeptPage } from "./Kept.jsx";
import { Making } from "./Making.jsx";
import { ofBuild } from "./projectLinks.js";
import { Reader } from "./Reader.jsx";
import { Files, Overview, Parts, Steps, Tests } from "./ProjectPanels.jsx";

/** Whether a design's picture has come: drawing it the first time takes a minute or two, and until then it is not offered. */
function usePicture(src) {
  const [ready, setReady] = useState(null);
  useEffect(() => {
    if (!src) return undefined;
    const img = new Image();
    img.onload = () => setReady(src);
    img.onerror = () => setReady(null);
    img.src = src;
    return () => { img.onload = img.onerror = null; };
  }, [src]);
  return Boolean(src) && ready === src;
}

/** Where there is nothing to look at: what was done, in order, up to where it ended. */
function HowFar({ build, files }) {
  const turns = build.turns || [];
  return (
    <div className="bd-drawn"><div className="bd-far">
      <h2>{files ? "There is no drawing of this one" : "It ended before anything was drawn"}</h2>
      <p>{files ? "What it does have is under Files." : turns.length ? "This is how far it got." : "It was stopped before the designer started."}</p>
      {turns.length > 0 && <ol className="bd-turns">{turns.map((t, i) => <li key={i}>{didWhat(t)}</li>)}</ol>}
    </div></div>
  );
}

const WHOLE = /_open\.(step|stp)$|assembl[^/]*\.(step|stp)$|\.kicad_pcb$/i; // what is worth a picture

/** One project, followed while it is being designed and opened when it is done. */
export function useBuild(id, live) {
  const [build, setBuild] = useState(null);
  const [made, setMade] = useState(null);
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState("");
  const [turn, setTurn] = useState(0); // goes up when a person moved the build on, so it is looked at again at once
  const moved = useCallback(() => setTurn((n) => n + 1), []);
  const shown = useRef(null);
  const reload = useCallback((signal) => getMade(id, signal).then((m) => { if (!signal?.aborted) setMade(m); }), [id]);
  useEffect(() => {
    if (shown.current !== id) { setBuild(null); setMade(null); setProgress(null); shown.current = id; }
    setError("");
    if (!live || !id) return undefined;
    const ctrl = new AbortController();
    let timer;
    const look = async () => {
      try {
        const next = await getBuild(id, ctrl.signal);
        if (ctrl.signal.aborted) return;
        setBuild(next); setError("");
        if (next.state === "running") {
          if (next.stage === "checking") await reload(ctrl.signal).catch(() => null); // what is being tested lies there whole, and is shown meanwhile
          const seen = await getProgress(id, ctrl.signal).catch(() => null); // an engine from before this has none
          if (ctrl.signal.aborted) return;
          setProgress(seen);
          timer = setTimeout(look, 4000);
        }
        else {
          if (next.stage !== "question" && next.stage !== "refused") await reload(ctrl.signal);
          if (next.state === "waiting" && next.stage !== "question") timer = setTimeout(look, 15000); // it starts by itself
        }
      } catch (err) {
        if (ctrl.signal.aborted) return;
        setError(err.status === 404 ? "There is no project at this address. It may have been removed." : err.message);
        if (err.status !== 404) timer = setTimeout(look, 8000);
      }
    };
    look();
    return () => { ctrl.abort(); clearTimeout(timer); };
  }, [live, id, reload, turn]);
  const here = build?.id === id; // another project's, for the moment before this one has come
  return { build: here ? build : null, made: here ? made : null, progress: here ? progress : null, error, setError, reload, moved };
}

/** The other designs of the same request. The newest is not always the best, so each says where it stands. */
function Versions({ build, versions, onOpen }) {
  if (versions.length < 2) return null;
  const says = (v) => { const { label, open } = outcome(v); return `${label}${open ? `, ${open} not tested` : ""}`; };
  return <select className="bd-versions" aria-label="Version" value={build.id} onChange={(e) => onOpen(e.target.value)}>
    {versions.map((v, i) => <option key={v.id} value={v.id}>{v.id === build.id ? `Version ${i + 1} of ${versions.length}` : `Version ${i + 1}, ${ago(v.started_at)}: ${says(v)}`}</option>)}</select>;
}

export function ProjectPage({ project, versions = [], panel, doc, onPanel, onTools, onAgain, onOpen, onRead }) {
  const { build, made, progress, error, setError, reload, moved } = project;
  const { wide } = useIde();
  const shown = made?.files.filter((f) => f.shows && !f.edited) ?? [];
  const whole = !made || made.project || build?.state === "running" ? null : (shown.find((f) => f.path === made.best_model && WHOLE.test(f.path)) ?? shown.find((f) => WHOLE.test(f.path)))?.path;
  const drawnYet = usePicture(whole ? pictureUrl(build.id, whole, shown.find((f) => f.path === whole)?.at) : null);
  const other = build && <Versions build={build} versions={versions} onOpen={onOpen} />;
  const testing = build?.state === "running" && build.stage === "checking" && made?.files.length > 0; // kept a moment ago: the design is all there, only HS's tests are still going
  if (build?.state === "running" && !testing) return <Making key={build.id} panel={panel} onPanel={onPanel} build={build} progress={progress} error={error} versions={other} onOpen={onOpen} onStop={() => stopBuild(build.id).catch((err) => { setError(err.message); throw err; })} />;
  // an engine that says in words where a request stands; without a design there is nothing else to show
  const together = build?.status?.kind === "working_together"; // the empty desk is where it begins, and what is there grows on it
  if (build?.status && !build.kept && !together && (["asking", "refused"].includes(build.status.kind) || made && !made.files.length)) {
    return <Between key={build.id} build={build} versions={other} onMoved={moved} onAgain={() => onAgain()} onOpen={onOpen}>
      {build.turns?.length > 0 && <details className="bd-fold"><summary>How far it got</summary><ol className="bd-turns">{build.turns.map((t, i) => <li key={i}>{didWhat(t)}</li>)}</ol></details>}</Between>;
  }
  if (!build || build.stage === "question" || !made) {
    return (
      <div className="bd-page bd-one" data-testid="project">
        {build && <PlaceHead><h1>{build.title}</h1>{other}<Standing of={build} />
          {build.stage === "question" && <button type="button" className="wb-btn is-primary" onClick={() => onAgain()}>Change it and try again</button>}</PlaceHead>}
        {error && <p className="bd-error" role="alert">{error}</p>}
        {!build && !error && <p className="bd-quiet" role="status">Opening the project…</p>}
        {build?.stage === "question" && <section className="bd-question"><h2>This cannot be built as written</h2>
          <ul>{(build.tests?.cannot || []).map((c, i) => <li key={i}>{c}</li>)}</ul></section>}
      </div>
    );
  }
  const named = doc && (made.project?.docs.find((d) => d.path === doc)?.name ?? (made.project?.reviews.some((r) => r.path === doc) ? "What a second reader said" : doc.split("/").pop()));
  const reader = doc && <Reader bare={wide} title={build.title} store={ofBuild(build.id)} files={made.files} path={doc} name={named} onRead={onRead} onBack={() => onRead(null)} />;
  if (doc && !wide) return reader;
  const paper = doc ? { path: doc, name: named, node: reader, onClose: () => onRead(null) } : null;
  if (made.project) return <KeptPage versions={versions} paper={paper} build={build} made={made} action={other} newest={versions.filter((v) => v.kept).at(-1)?.id} onOpen={onOpen} panel={panel} onPanel={onPanel} onTools={onTools} onRead={onRead} onAgain={() => onAgain()} onSaved={() => reload().catch((err) => setError(err.message))} />;
  const drawn = !made.files.some((f) => f.shows) && Boolean(made.wiring?.controllers?.length);
  const again = () => reload().catch((err) => setError(err.message));
  const panels = [
    ["overview", "Overview", <Overview build={build} made={made} onPanel={onPanel} onAgain={() => onAgain()} onMoved={moved} onOpen={onOpen} />],
    ["parts", "Parts and cost", <Parts parts={made.parts} />],
    ["steps", "Build steps", <Steps build={build} made={made} reload={again} onRedo={onAgain} drawn={drawn} />],
    ["tests", "Tests", <Tests build={build} made={made} onPanel={onPanel} />],
    ["buy", "Before I buy", made.parts.rows.length > 0 ? <BuyCheck id={build.id} files={made.files} onRead={onRead} /> : <p className="bd-quiet">There is no parts list to check yet.</p>],
    ["files", "Files", <Files store={ofBuild(build.id)} bundle={bundleUrl(build.id)} files={made.files} onRead={onRead} />],
  ];
  // what whoever worked on it has drawn itself stands first: it shows the thing in use
  const own = made.files.filter((f) => /^design\/pictures\/[^/]+\.(png|jpe?g)$/i.test(f.path)).map((f) => ({ path: f.path, at: f.at, caption: "A picture from the design's own 3D model", kind: "picture" }));
  const picture = drawnYet ? [{ path: whole, caption: `${build.title}, drawn from the design's own parts`, kind: "picture" }] : [];
  return <Desk key={build.id} versions={versions} bundle={bundleUrl(build.id)} paper={paper} onRead={onRead} build={build} made={made} title={build.title} action={other} testing={testing} standing={testing ? <span className="bd-standing is-running">HS is testing it</span> : <Standing of={build} made={made} />} panels={panels} panel={panel} onPanel={onPanel} onTools={onTools} onSaved={again} onOpen={(id) => { onOpen(id); if (id === build.id) moved(); }} foot={made.claim_boundary}
    pictures={own.length ? own : picture} onAgain={() => onAgain()} steps={stepsIn(made.assembly)} guide={build.id} onStep={() => onPanel("steps")} together={together} howFar={<HowFar build={build} files={made.files.length} />} />;
}

/** The steps of a design HS wrote as one text: its headings. */
const stepsIn = (text) => sectionsOf(text ?? "").filter((s) => s.title);

/** The form's values for designing this again, with what the person has measured since. */
export function requestOf(build, rows = []) {
  const { goal, have = [], budget_ntd: budget } = build.request;
  return { goal, budget, after: build.id, have: have.map((h, i) => {
    const own = rows.filter((r) => r.owned === `own-${i + 1}` && r.measured != null).map((r) => [`${r.what} (${r.unit})`, r.measured]);
    return own.length ? { ...h, measured: { ...(h.measured || {}), ...Object.fromEntries(own) } } : h;
  }) };
}

