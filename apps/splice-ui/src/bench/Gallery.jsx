import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { cardUrl, modelUrl, pictureUrl } from "./buildsApi.js";
import { FittedPicture } from "./FittedPicture.jsx";
import { Ways } from "./Frame.jsx";
import { Icon } from "./icons.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));

/** One picture over the whole window: first all of it, then at its own size, to be read like a drawing on a table. */
export function Enlarged({ src, caption, onClose, onStep, count }) {
  const box = useRef(null);
  const [real, setReal] = useState(false);
  useEffect(() => { const d = box.current; if (d && !d.open) { if (d.showModal) d.showModal(); else d.setAttribute("open", ""); } }, []);
  useEffect(() => { setReal(false); }, [src]);
  const keys = (e) => { const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (by && onStep && !real) { e.preventDefault(); onStep(by); } };
  return (
    <dialog className="bd-large" ref={box} aria-label={caption || "Picture"} onClose={onClose} onKeyDown={keys}>
      <div className="bd-large-bar"><p>{caption}</p>
        {onStep && <><button type="button" className="wb-btn" aria-label="Picture before" onClick={() => onStep(-1)}><Icon name="back" size={14} /></button><span>{count}</span>
          <button type="button" className="wb-btn" aria-label="Next picture" onClick={() => onStep(1)}><Icon name="chevron" size={14} /></button></>}
        <button type="button" className="wb-btn" aria-pressed={real} onClick={() => setReal((r) => !r)}>{real ? "Whole picture" : "Full size"}</button>
        <button type="button" className="wb-btn" onClick={() => (box.current?.close ? box.current.close() : onClose())}>Close</button></div>
      <div className={`bd-large-view${real ? " is-real" : ""}`}><img src={src} alt={caption || ""} /></div>
    </dialog>
  );
}

/** A kept project, large: its pictures with what each one shows, and its 3D model where it has one. ``show`` is a picture asked for from beside it. */
export function Gallery({ id, title, pictures, models, show }) {
  const all = pictures.length > 0;
  const [at, setAt] = useState(0);
  const [way, setWay] = useState(all ? "pictures" : "3d");
  const [model, setModel] = useState(models[0]?.path ?? null);
  const [pieces, setPieces] = useState(null);
  const [large, setLarge] = useState(false);
  const strip = useRef(null);
  const touch = useRef(null);
  const now = pictures[at];
  const step = useCallback((by) => setAt((n) => (n + by + pictures.length) % pictures.length), [pictures.length]);
  useEffect(() => { const n = pictures.findIndex((p) => p.path === show?.path); if (n >= 0) { setAt(n); setWay("pictures"); } }, [show, pictures]);
  useEffect(() => { const s = strip.current; const on = s?.children[at]; if (on && s.scrollWidth > s.clientWidth) s.scrollTo?.({ left: on.offsetLeft - s.clientWidth / 2 + on.clientWidth / 2, behavior: "smooth" }); }, [at]);
  const keys = (e) => { const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (by && pictures.length > 1) { e.preventDefault(); step(by); } };
  const ways = [...(all ? [["pictures", "Pictures"]] : []), ...(models.length ? [["3d", "3D"], ["apart", "Pull apart", pieces === 1]] : [])];
  const says = `${way !== "pictures" ? "Computer model." : now.kind === "drawing" ? "Drawing." : "Computer picture."} Nothing has been built.`;
  // a model that was drawn pulled apart says more than one the page pulls apart itself
  const taken = models.find((m) => /explode|pulled.?apart/i.test(`${m.path} ${m.name}`));
  const seen = way === "apart" && taken && model === models[0]?.path ? taken.path : model;
  const count = `${at + 1} of ${pictures.length}`;
  if (!all && !models.length) return <div className="bd-drawn"><div className="bd-far"><h2>There is no picture of this one</h2><p>What it does have is under Files.</p></div></div>;
  return (
    <>
      <div className="bd-view" onTouchStart={(e) => { touch.current = way === "pictures" && e.touches.length === 1 ? e.touches[0].clientX : null; }}
        onTouchEnd={(e) => { const by = touch.current == null ? 0 : e.changedTouches[0].clientX - touch.current; touch.current = null; if (Math.abs(by) > 48 && pictures.length > 1) step(by < 0 ? 1 : -1); }}>
        {way === "pictures" ? <button type="button" className="bd-enlarge" aria-label={`Enlarge: ${now.caption || title}`} onClick={() => setLarge(true)} onKeyDown={keys}>
          <FittedPicture whole src={pictureUrl(id, now.path)} alt={now.caption || title} /></button>
          : <Suspense fallback={<p className="bd-stage-note">Opening the model…</p>}><ModelViewer3D key={seen} url={modelUrl(id, seen)} zUp={!seen.endsWith(".kicad_pcb")} title={title} apart={way === "apart"} still={seen === taken?.path} onParts={setPieces} /></Suspense>}
      </div>
      {way === "pictures" && <div className="bd-caption"><p aria-live="polite">{now.caption}{ways.length < 2 && <small>{says}</small>}</p>{pictures.length > 1 && <span>{count}</span>}</div>}
      {way === "pictures" && pictures.length > 1 && <ul className="bd-strip" ref={strip} aria-label="Pictures">{pictures.map((p, i) => <li key={p.path}>
        <button type="button" aria-label={p.caption || `Picture ${i + 1}`} aria-current={i === at ? "true" : undefined} onClick={() => setAt(i)}><img src={cardUrl(id, p.path)} alt="" loading="lazy" /></button></li>)}</ul>}
      {(ways.length > 1 || way !== "pictures") && <div className="bd-view-bar">
        {ways.length > 1 && <Ways ways={ways} at={way} onPick={setWay} />}
        <p>{says}</p>
        {way !== "pictures" && models.length > 1 && <select aria-label="Show another part of it" value={seen} onChange={(e) => { setModel(e.target.value); setPieces(null); }}>{models.map((m) => <option key={m.path} value={m.path}>{m.name}</option>)}</select>}
      </div>}
      {large && <Enlarged src={pictureUrl(id, now.path)} caption={now.caption} onClose={() => setLarge(false)} onStep={pictures.length > 1 ? step : undefined} count={count} />}
    </>
  );
}
