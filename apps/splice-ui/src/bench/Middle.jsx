import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { cardUrl, getBoard, modelUrl, pictureUrl } from "./buildsApi.js";
import { FittedPicture } from "./FittedPicture.jsx";
import { Ways } from "./Frame.jsx";
import { Enlarged } from "./Gallery.jsx";
import { modelGroups } from "./buildWords.js";
import { Wiring } from "./Wiring.jsx";
import { drawnForStage } from "../stage/made.js";
import { Tabs } from "./ide.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));
const CadEditor = lazy(() => import("./CadEditor.jsx"));
const WholeStage = lazy(() => import("../stage/WholeStage.jsx"));
const EXPLODED = /explode|pulled.?apart/i;

/** The work itself: the model in the colours of where its parts come from, pulled apart, its pictures, its wiring, or SolidCraft on it. */
export function Middle({ build, made, pictures, show, paint, onPick, onUnits, onSaved, howFar, source, want, look, leads, joins = false, wide, onWide, bay = null, onShown, copper = null, labels = null }) {
  const models = made.project ? made.project.models : made.files.filter((f) => f.shows && f !== drawnForStage(made)).map((f) => ({ path: f.path, name: f.path.split("/").pop(), at: f.at }));
  const best = models.find((m) => m.path === made.best_model && !EXPLODED.test(m.path)) ?? models.find((m) => /_open\.|assembl/i.test(m.path)) ?? models[0];
  const wired = made.wiring?.controllers?.length > 0;
  const [path, setPath] = useState(best?.path ?? null);
  const [way, setWay] = useState(models.length ? "3d" : wired ? "wiring" : pictures.length ? "pictures" : "none");
  const first = models.length ? "3d" : wired ? "wiring" : pictures.length ? "pictures" : "none";
  useEffect(() => { setWay((w) => (w === "none" || look && w === "wiring" ? first : w)); }, [first]); // eslint-disable-line react-hooks/exhaustive-deps
  const [small] = useState(() => window.matchMedia?.("(max-width: 900px)").matches ?? false); // the editor needs a wide screen and a mouse
  const [asked, setAsked] = useState(null); // the person's choice; until then it is a drawing in the parts' own colours, unless most of it is known to come out of old devices
  
  const [filled, setFilled] = useState(false); // the stage over the whole window
  const [at, setAt] = useState(0);
  const [large, setLarge] = useState(false);
  const [pieces, setPieces] = useState(null);
  const [covers, setCovers] = useState(0); // how many bodies hide what is inside
  const [real, setReal] = useState(false); // a model with true materials is shown as it looks
  const count = useCallback((n, hiding, made_) => { setPieces(n); setCovers(hiding ?? 0); setReal(Boolean(made_)); }, []);
  const view = asked ?? (!joins ? null : covers > 0 ? "inside" : source?.share > 0 ? "from" : null); // where the joins are told one looks at them: inside it, or at which piece comes from where
  const inside = view === "inside" && covers > 0;
  const plain = view ? view !== "from" : real || !(source?.share > 0.5);
  useEffect(() => { const n = pictures.findIndex((p) => p.path === show?.path); if (n >= 0) { setAt(n); setWay("pictures"); } }, [show, pictures]);
  useEffect(() => { if (!want) return; setWay(want.way); if (want.path && models.some((m) => m.path === want.path) && want.path !== path) { setPath(want.path); setPieces(null); } }, [want]); // eslint-disable-line react-hooks/exhaustive-deps
  const shade = useMemo(() => (plain ? { ...paint, colourOf: null } : paint), [paint, plain]);
  const step = useCallback((by) => setAt((n) => (n + by + pictures.length) % pictures.length), [pictures.length]);
  const model = models.find((m) => m.path === path) ?? best;
  const plate = useCallback(() => getBoard(build.id, model.path), [build.id, model?.path]);
  useEffect(() => { onShown?.(model?.path ?? null); }, [model?.path, onShown]);
  const edits = made.files.filter((f) => f.edits);
  const edit = edits.find((f) => f.path === model?.path) ?? edits[0];
  const ways = [...(models.length ? [["3d", "3D"], ["apart", "Pull apart", pieces === 1]] : []), ...(pictures.length ? [["pictures", "Pictures"]] : []), ...(wired ? [["wiring", "Wiring"]] : []), ...(edit && !small ? [["edit", "Edit"]] : [])];
  const staged = drawnForStage(made); if (staged && !small) ways.unshift(["whole", "How it came together"]);
  if (way === "none" && !bay) return <>{howFar}</>;
  const now = pictures[at] ?? {};
  const drawnBy = { sketch: made.project ? undefined : "HS's quick sketch, not the finished model.", no_script: "Computer model; the script that drew it is missing." }[made.files.find((f) => f.path === model?.path)?.drawn];
  const says = way === "pictures" ? (now.kind === "drawing" ? "Drawing." : "Computer picture.") : way === "wiring" ? "" : drawnBy ?? "Computer model.";
  const solid = way === "3d" || way === "apart";
  const looks = solid && <Ways ways={[["drawn", "Outlined"], ["looks", "As it looks"], ...(covers > 0 ? [["inside", "Inside"]] : []), ["from", "By source"]]} at={inside ? "inside" : view === "looks" ? "looks" : plain ? "drawn" : "from"} onPick={setAsked} />;
  const other = way !== "pictures" && way !== "wiring" && way !== "edit" && way !== "whole" && models.length > 1 && <select aria-label="Show another part of it" value={model.path} onChange={(e) => { setPath(e.target.value); setPieces(null); }}>
    {made.project ? models.map((m) => <option key={m.path} value={m.path}>{m.name}</option>) : modelGroups(made.files.filter((f) => f.shows)).map((g) => <optgroup key={g.group} label={g.group}>{g.models.map((f) => <option key={f.path} value={f.path}>{f.name}</option>)}</optgroup>)}</select>;
  const sheet = bay?.sheets.find(([k]) => k === bay.at); // a table or a paper stands where the model stood, which waits behind it as it was left
  const show_ = (k) => { if (bay.sheets.some(([x]) => x === k)) bay.onPick(k); else { setWay(k); if (sheet) bay.onPick(null); } };
  return (
    <>
      {bay ? <Tabs label="Open" tabs={[...ways.filter(([k]) => k !== "apart").map(([k, n]) => [k, n]), ...bay.sheets.map(([k, n]) => [k, n])]} at={sheet ? sheet[0] : way === "apart" ? "3d" : way} onPick={show_} onClose={bay.onClose}>{!sheet && other}</Tabs>
        : <div className="dk-bar"><Ways ways={ways} at={way} onPick={setWay} />{looks}{other}</div>}
      {sheet && <section className="ide-sheet bd-side-body" data-sheet={sheet[0]} aria-label={sheet[1]}>{sheet[2]}</section>}
      <div className="ide-stage" hidden={Boolean(sheet)}>
      {bay && looks && <div className="ide-looks">{looks}</div>}
      {way === "none" ? howFar : way === "whole" ? <Suspense fallback={<p className="bd-stage-note">Opening what it is made of…</p>}><div className="dk-glass"><WholeStage build={build} made={made} wide={filled} onWide={setFilled} /></div></Suspense>
        : way === "edit" ? <Suspense fallback={<p className="bd-stage-note">Opening SolidCraft…</p>}><CadEditor key={edit.path} buildId={build.id} path={edit.path} onSaved={onSaved} onClose={() => setWay("3d")} /></Suspense>
        : <div className="bd-view">
          {way === "wiring" ? <div className="bd-drawn"><Wiring wiring={made.wiring} hasBoard={false} /></div>
            : way === "pictures" ? <button type="button" className="bd-enlarge" aria-label={`Enlarge: ${now.caption || build.title}`} onClick={() => setLarge(true)}><FittedPicture whole src={pictureUrl(build.id, now.path, now.at)} alt={now.caption || build.title} /></button>
            : <Suspense fallback={<p className="bd-stage-note">Opening the model…</p>}><ModelViewer3D key={`${model.path} ${model.at ?? ""} ${look?.version ?? ""}`} url={`${modelUrl(build.id, model.path, model.at)}${look ? "&draft=true" : ""}`} zUp={!model.path.endsWith(".kicad_pcb")} title={build.title} apart={way === "apart"} still={EXPLODED.test(model.path)}
              inside={inside} drawn={view !== "looks"} leads={leads} wide={wide} onWide={onWide} onParts={count} onUnits={onUnits} onPick={onPick} tools={bay ? { onApart: pieces === 1 ? undefined : () => setWay(way === "apart" ? "3d" : "apart") } : null} paint={shade} copper={copper} labels={labels} board={model.path.endsWith(".kicad_pcb") ? plate : null} /></Suspense>}
        </div>}
      {way === "pictures" && <div className="bd-caption"><p aria-live="polite">{now.caption}</p>{pictures.length > 1 && <span>{at + 1} of {pictures.length}</span>}</div>}
      {way === "pictures" && pictures.length > 1 && <ul className="bd-strip" aria-label="Pictures">{pictures.map((p, i) => <li key={p.path}><button type="button" aria-label={p.caption || `Picture ${i + 1}`} aria-current={i === at ? "true" : undefined} onClick={() => setAt(i)}><img src={cardUrl(build.id, p.path, p.at)} alt="" loading="lazy" /></button></li>)}</ul>}
      {way !== "edit" && way !== "whole" && <p className="dk-says">{(way === "3d" || way === "apart") && !plain && !(source?.share > 0) && <strong>{source?.knows ? "Nothing in it is known to come out of what you have. " : "HS does not know yet which part comes from where. "}</strong>}{says}{inside ? " Covers are drawn as clear glass." : ""} Nothing has been built.{look ? ` The draft after round ${look.round}; it can still change.` : ""}</p>}
      </div>
      {large && <Enlarged src={pictureUrl(build.id, now.path, now.at)} caption={now.caption} onClose={() => setLarge(false)} onStep={pictures.length > 1 ? step : undefined} count={`${at + 1} of ${pictures.length}`} />}
    </>
  );
}
