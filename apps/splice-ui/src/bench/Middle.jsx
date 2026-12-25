import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { cardUrl, getPlayback, modelUrl, pictureUrl, readWords } from "./buildsApi.js";
import { FittedPicture } from "./FittedPicture.jsx";
import { Ways } from "./Frame.jsx";
import { Enlarged } from "./Gallery.jsx";
import { modelGroups } from "./buildWords.js";
import { Icon } from "./icons.jsx";
import { Wiring } from "./Wiring.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));
const CadEditor = lazy(() => import("./CadEditor.jsx"));
const Running = lazy(() => import("../running/Running.jsx"));
const EXPLODED = /explode|pulled.?apart/i;
const RUNS = /_(running|live)\.glb$/i; // the model with what moves in bodies of its own; it is for the running view and in no list
const LIVE = /_live\.glb$/i; // its scene acts by itself and asks HS, so it needs no kept run

/** The work itself: the model in the colours of where its parts come from, pulled apart, its pictures, its wiring, or SolidCraft on it. */
export function Middle({ build, made, pictures, show, paint, onPick, onUnits, onSaved, howFar, source, want, look, leads, wide, onWide }) {
  const every = made.project ? made.project.models : made.files.filter((f) => f.shows).map((f) => ({ path: f.path, name: f.path.split("/").pop() }));
  const models = every.filter((m) => !RUNS.test(m.path));
  const best = models.find((m) => m.path === made.best_model && !EXPLODED.test(m.path)) ?? models.find((m) => /_open\.|assembl/i.test(m.path)) ?? models[0];
  const wired = made.wiring?.controllers?.length > 0;
  const [path, setPath] = useState(best?.path ?? null);
  const [way, setWay] = useState(models.length ? "3d" : wired ? "wiring" : pictures.length ? "pictures" : "none");
  const first = models.length ? "3d" : wired ? "wiring" : pictures.length ? "pictures" : "none";
  useEffect(() => { setWay((w) => (w === "none" || look && w === "wiring" ? first : w)); }, [first]); // eslint-disable-line react-hooks/exhaustive-deps
  const [small] = useState(() => window.matchMedia?.("(max-width: 900px)").matches ?? false); // the editor needs a wide screen and a mouse
  const [asked, setAsked] = useState(null); // the person's choice; until then the thing looks as it will, unless most of it is known to come out of old devices
  
  const [play, setPlay] = useState(null); // HS's own simulation of it, where there is one
  const [running, setRunning] = useState(false);
  useEffect(() => { const stop = new AbortController(); setPlay(null); if (models.length) getPlayback(build.id, stop.signal).then((p) => setPlay(p?.ran && p.runs?.length && !p.broke ? p : null)).catch(() => {}); return () => stop.abort(); }, [build.id, models.length]); // an engine from before this has none
  const stop = useCallback(() => setRunning(false), []);
  const lives = every.some((m) => LIVE.test(m.path));
  const [at, setAt] = useState(0);
  const [large, setLarge] = useState(false);
  const [pieces, setPieces] = useState(null);
  const [covers, setCovers] = useState(0); // how many bodies hide what is inside
  const [real, setReal] = useState(false); // a model with true materials is shown as it looks
  const count = useCallback((n, hiding, made_) => { setPieces(n); setCovers(hiding ?? 0); setReal(Boolean(made_)); }, []);
  const inside = asked === "inside" && covers > 0;
  const plain = asked ? asked !== "from" : real || !(source?.share > 0.5);
  useEffect(() => { const n = pictures.findIndex((p) => p.path === show?.path); if (n >= 0) { setAt(n); setWay("pictures"); } }, [show, pictures]);
  useEffect(() => { if (want) setWay(want.way); }, [want]);
  const step = useCallback((by) => setAt((n) => (n + by + pictures.length) % pictures.length), [pictures.length]);
  const model = models.find((m) => m.path === path) ?? best;
  const edits = made.files.filter((f) => f.edits);
  const edit = edits.find((f) => f.path === model?.path) ?? edits[0];
  const ways = [...(models.length ? [["3d", "3D"], ["apart", "Pull apart", pieces === 1]] : []), ...(pictures.length ? [["pictures", "Pictures"]] : []), ...(wired ? [["wiring", "Wiring"]] : []), ...(edit && !small ? [["edit", "Edit"]] : [])];
  if (way === "none") return <>{howFar}</>;
  const now = pictures[at];
  const drawnBy = { sketch: "HS's quick sketch, not the finished model.", no_script: "Computer model; the script that drew it is missing." }[made.files.find((f) => f.path === model?.path)?.drawn];
  const says = way === "pictures" ? (now.kind === "drawing" ? "Drawing." : "Computer picture.") : way === "wiring" ? "" : drawnBy ?? "Computer model.";
  return (
    <>
      <div className="dk-bar">
        <Ways ways={ways} at={way} onPick={setWay} />
        {(play || lives) && <button type="button" className="wb-btn dk-run" onClick={() => setRunning(true)}><Icon name="play" size={13} />Running</button>}
        {(way === "3d" || way === "apart") && <Ways ways={[["looks", "As it looks"], ...(covers > 0 ? [["inside", "Inside"]] : []), ["from", "By source"]]} at={inside ? "inside" : plain ? "looks" : "from"} onPick={setAsked} />}
        {way !== "pictures" && way !== "wiring" && way !== "edit" && models.length > 1 && <select aria-label="Show another part of it" value={model.path} onChange={(e) => { setPath(e.target.value); setPieces(null); }}>
          {made.project ? models.map((m) => <option key={m.path} value={m.path}>{m.name}</option>) : modelGroups(made.files.filter((f) => f.shows)).map((g) => <optgroup key={g.group} label={g.group}>{g.models.map((f) => <option key={f.path} value={f.path}>{f.name}</option>)}</optgroup>)}</select>}
      </div>
      {way === "edit" ? <Suspense fallback={<p className="bd-stage-note">Opening SolidCraft…</p>}><CadEditor key={edit.path} buildId={build.id} path={edit.path} onSaved={onSaved} onClose={() => setWay("3d")} /></Suspense>
        : <div className="bd-view">
          {way === "wiring" ? <div className="bd-drawn"><Wiring wiring={made.wiring} hasBoard={false} /></div>
            : way === "pictures" ? <button type="button" className="bd-enlarge" aria-label={`Enlarge: ${now.caption || build.title}`} onClick={() => setLarge(true)}><FittedPicture whole src={pictureUrl(build.id, now.path)} alt={now.caption || build.title} /></button>
            : <Suspense fallback={<p className="bd-stage-note">Opening the model…</p>}><ModelViewer3D key={`${model.path} ${look?.version ?? ""}`} url={`${modelUrl(build.id, model.path)}${look ? "&draft=true" : ""}`} zUp={!model.path.endsWith(".kicad_pcb")} title={build.title} apart={way === "apart"} still={EXPLODED.test(model.path)}
              inside={inside} leads={leads} wide={wide} onWide={onWide} onParts={count} onUnits={onUnits} onPick={onPick} paint={plain ? { ...paint, colourOf: null } : paint} /></Suspense>}
        </div>}
      {way === "pictures" && <div className="bd-caption"><p aria-live="polite">{now.caption}</p>{pictures.length > 1 && <span>{at + 1} of {pictures.length}</span>}</div>}
      {way === "pictures" && pictures.length > 1 && <ul className="bd-strip" aria-label="Pictures">{pictures.map((p, i) => <li key={p.path}><button type="button" aria-label={p.caption || `Picture ${i + 1}`} aria-current={i === at ? "true" : undefined} onClick={() => setAt(i)}><img src={cardUrl(build.id, p.path)} alt="" loading="lazy" /></button></li>)}</ul>}
      {way !== "edit" && <p className="dk-says">{(way === "3d" || way === "apart") && !plain && !(source?.share > 0) && <strong>{source?.knows ? "Nothing in it is known to come out of an old device. " : "HS does not know yet which part comes from where. "}</strong>}{says}{inside ? " Covers are drawn as clear glass." : ""} Nothing has been built.{look ? ` The draft after round ${look.round}; it can still change.` : ""}</p>}
      {running && (play || lives) && createPortal(<Suspense fallback={null}><Running url={modelUrl(build.id, (every.find((m) => RUNS.test(m.path)) ?? best).path)} play={play} ask={readWords} title={build.title} onClose={stop} /></Suspense>, document.body)}
      {large && <Enlarged src={pictureUrl(build.id, now.path)} caption={now.caption} onClose={() => setLarge(false)} onStep={pictures.length > 1 ? step : undefined} count={`${at + 1} of ${pictures.length}`} />}
    </>
  );
}
