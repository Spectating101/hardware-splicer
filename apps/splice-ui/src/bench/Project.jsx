import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { bundleUrl, getBuild, getMade, getProgress, modelUrl, pictureUrl, stopBuild } from "./buildsApi.js";
import { ago, didWhat, modelGroups, outcome } from "./buildWords.js";
import { BuyCheck } from "./BuyCheck.jsx";
import { FittedPicture } from "./FittedPicture.jsx";
import { Frame, Standing, Ways } from "./Frame.jsx";
import { Between } from "./Idea.jsx";
import { KeptPage } from "./Kept.jsx";
import { Making } from "./Making.jsx";
import { ofBuild } from "./projectLinks.js";
import { Reader } from "./Reader.jsx";
import { Files, Overview, Parts, Steps, Tests } from "./ProjectPanels.jsx";
import { Wiring } from "./Wiring.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));

/** Whether a design's picture has come: it is asked for once, and the 3D view stands in until it is there. */
function usePicture(src) {
  const [state, setState] = useState({ src: null, is: "asking" });
  useEffect(() => {
    if (!src) return undefined;
    const img = new Image();
    const wait = setTimeout(() => setState((s) => (s.src === src && s.is !== "asking" ? s : { src, is: "waiting" })), 700);
    img.onload = () => setState({ src, is: "ready" });
    img.onerror = () => setState({ src, is: "none" });
    img.src = src;
    return () => { clearTimeout(wait); img.onload = img.onerror = null; };
  }, [src]);
  return !src ? "none" : state.src === src ? state.is : "asking";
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

/** The design, large: its picture, its 3D model, or that model pulled apart. A design without a model shows its wiring. */
function Look({ build, made }) {
  const models = made.files.filter((f) => f.shows);
  const best = models.find((f) => f.path === made.best_model) || models.find((f) => /_open\.step$/i.test(f.path)) || models.find((f) => /assembl/i.test(f.path) && f.edits) || models.find((f) => f.edits) || models[0];
  const [path, setPath] = useState(best?.path ?? null);
  const [way, setWay] = useState(null); // null until the person chooses: the picture once it has come
  const [pieces, setPieces] = useState(null);
  const shown = models.find((f) => f.path === path) || best;
  const src = shown && !shown.edited && WHOLE.test(shown.path) ? pictureUrl(build.id, shown.path) : null;
  const picture = usePicture(src);
  const touched = useCallback(() => setWay((w) => w ?? "3d"), []); // somebody turning the model keeps it when the picture comes
  if (!shown) {
    return made.wiring?.controllers?.length ? <div className="bd-drawn"><Wiring wiring={made.wiring} hasBoard={false} /></div>
      : <HowFar build={build} files={made.files.length} />;
  }
  const at = picture === "ready" && !way ? "picture" : way ?? "3d";
  const board = shown.path.endsWith(".kicad_pcb");
  const ways = [...(picture === "ready" || picture === "waiting" ? [["picture", "Picture", picture !== "ready"]] : []), ["3d", "3D"], ["apart", "Pull apart", pieces === 1]];
  return (
    <>
      <div className="bd-view">
        {at === "picture" ? <FittedPicture src={src} alt={`${build.title}, drawn from the design's own parts`} />
          : picture === "asking" && !way ? <p className="bd-stage-note">Opening the picture…</p>
          : <Suspense fallback={<p className="bd-stage-note">Opening the model…</p>}>
            <ModelViewer3D key={shown.path} url={modelUrl(build.id, shown.path)} zUp={!board} title={shown.path.split("/").pop()} onTouch={touched} apart={at === "apart"} onParts={setPieces} /></Suspense>}
        {picture === "waiting" && !way && <p className="bd-taking" role="status">Drawing its picture. The first time takes a minute or two.</p>}
      </div>
      <div className="bd-view-bar">
        <Ways ways={ways} at={at} onPick={(k) => setWay(k === "picture" ? null : k)} />
        <p>{at === "picture" ? `Computer picture. Nothing has been built${board ? ", and a part with no published shape shows as bare pads" : ""}.` : "Computer model. Nothing has been built."}</p>
        {models.length > 1 && <select aria-label="Show another part of it" value={shown.path} title={shown.path} onChange={(e) => { setPath(e.target.value); setWay(null); setPieces(null); }}>
          {modelGroups(models).map((g) => <optgroup key={g.group} label={g.group}>{g.models.map((f) => <option key={f.path} value={f.path}>{f.name}</option>)}</optgroup>)}</select>}
      </div>
    </>
  );
}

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
  const other = build && <Versions build={build} versions={versions} onOpen={onOpen} />;
  if (build?.state === "running") return <Making key={build.id} build={build} progress={progress} error={error} versions={other} onOpen={onOpen} onStop={() => stopBuild(build.id).catch((err) => { setError(err.message); throw err; })} />;
  // an engine that says in words where a request stands; without a design there is nothing else to show
  if (build?.status && !build.kept && (["asking", "refused"].includes(build.status.kind) || made && !made.files.length)) {
    return <Between key={build.id} build={build} versions={other} onMoved={moved} onAgain={() => onAgain()} onOpen={onOpen}>
      {build.turns?.length > 0 && <details className="bd-fold"><summary>How far it got</summary><ol className="bd-turns">{build.turns.map((t, i) => <li key={i}>{didWhat(t)}</li>)}</ol></details>}</Between>;
  }
  if (!build || build.stage === "question" || !made) {
    return (
      <div className="bd-page bd-one" data-testid="project">
        {build && <header className="bd-head"><h1>{build.title}</h1>{other}<Standing of={build} />
          {build.stage === "question" && <button type="button" className="wb-btn is-primary" onClick={() => onAgain()}>Change it and try again</button>}</header>}
        {error && <p className="bd-error" role="alert">{error}</p>}
        {!build && !error && <p className="bd-quiet" role="status">Opening the project…</p>}
        {build?.stage === "question" && <section className="bd-question"><h2>This cannot be built as written</h2>
          <ul>{(build.tests?.cannot || []).map((c, i) => <li key={i}>{c}</li>)}</ul></section>}
      </div>
    );
  }
  if (doc) return <Reader title={build.title} store={ofBuild(build.id)} files={made.files} path={doc} name={made.project?.docs.find((d) => d.path === doc)?.name ?? doc.split("/").pop()} onRead={onRead} onBack={() => onRead(null)} />;
  if (made.project) return <KeptPage build={build} made={made} action={other} newest={versions.filter((v) => v.kept).at(-1)?.id} onOpen={onOpen} panel={panel} onPanel={onPanel} onTools={onTools} onRead={onRead} onAgain={() => onAgain()} />;
  const drawn = !made.files.some((f) => f.shows) && Boolean(made.wiring?.controllers?.length);
  const again = () => reload().catch((err) => setError(err.message));
  const panels = [
    ["overview", "Overview", <Overview build={build} made={made} onPanel={onPanel} onAgain={() => onAgain()} onMoved={moved} onOpen={onOpen} />],
    ["parts", "Parts and cost", <>{made.parts.rows.length > 0 && <BuyCheck id={build.id} files={made.files} onRead={onRead} />}<Parts parts={made.parts} /></>],
    ["steps", "Build steps", <Steps build={build} made={made} reload={again} onRedo={onAgain} drawn={drawn} />],
    ["tests", "Tests", <Tests build={build} made={made} onPanel={onPanel} />],
    ["files", "Files", <Files store={ofBuild(build.id)} bundle={bundleUrl(build.id)} files={made.files} onRead={onRead} />],
  ];
  return <Frame key={build.id} title={build.title} action={other} standing={<Standing of={build} made={made} />} look={<Look build={build} made={made} />}
    panels={panels} panel={panel} onPanel={onPanel} onTools={onTools} foot={made.claim_boundary} />;
}

/** The form's values for designing this again, with what the person has measured since. */
export function requestOf(build, rows = []) {
  const { goal, have = [], budget_ntd: budget } = build.request;
  return { goal, budget, after: build.id, have: have.map((h, i) => {
    const own = rows.filter((r) => r.owned === `own-${i + 1}` && r.measured != null).map((r) => [`${r.what} (${r.unit})`, r.measured]);
    return own.length ? { ...h, measured: { ...(h.measured || {}), ...Object.fromEntries(own) } } : h;
  }) };
}

