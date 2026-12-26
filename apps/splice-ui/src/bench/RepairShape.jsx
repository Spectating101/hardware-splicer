import { lazy, Suspense, useState } from "react";
import { useIde } from "./ide.jsx";
import { makeShape, pictureUrl, shapeUrl, sizeShape } from "./repairApi.js";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));
const about = (mm) => (mm >= 100 ? Math.round(mm / 5) * 5 : Math.round(mm));

/** One of its photographs as a 3D shape: how to have it made, or the shape. ``shaper``: who makes shapes here, and where the photograph goes for that. */
export function RepairShape({ repair, shaper, busy, act }) {
  const { wide } = useIde();
  const { id, pictures, shape } = repair;
  const [n, setN] = useState(shape?.picture ?? pictures[0]?.n);
  const [anew, setAnew] = useState(false);
  const [mm, setMm] = useState(shape?.longest_mm ?? "");
  const going = repair.going && repair.work?.who === "HS";
  if (shape && !anew && !going) {
    const [, side, thin] = shape.sides; const long = shape.longest_mm;
    const size = (e) => { e.preventDefault(); act(() => sizeShape(id, mm === "" ? null : Number(mm))); };
    return <div className="ide-stage rp-shape" data-testid="shape"><div className="bd-view"><Suspense fallback={<p className="bd-stage-note">Opening the shape…</p>}>
      <ModelViewer3D key={shapeUrl(id, shape)} url={shapeUrl(id, shape)} zUp={false} title={repair.known?.name || "your thing"} tools={wide && long ? {} : null} /></Suspense></div>
      <div className="rp-shape-bar"><form onSubmit={size}><label>Longest side <input type="number" min="1" max="5000" step="any" inputMode="decimal" value={mm} onChange={(e) => setMm(e.target.value)} /> mm</label><button type="submit" className="wb-btn" disabled={busy || String(long ?? "") === String(mm)}>Set</button></form>
        {long && <p>About {about(long)} × {about(long * side)} × {about(long * thin)} mm</p>}
        <a className="wb-btn" href={shapeUrl(id, shape)} download={`${(repair.known?.name || "shape").replace(/[^\w-]+/g, "-")}.glb`}>Save the 3D file</a><button type="button" className="wb-btn" disabled={busy || repair.going} onClick={() => setAnew(true)}>Make another</button></div>
      <p className="rp-shape-says">In colour: what photograph {shape.picture} shows, {Math.round(shape.seen * 100)} % of the surface. Grey: a guess. Not to be cut or printed to.</p></div>;
  }
  return <section className="rp-shape-start"><h2>A 3D shape from one photograph</h2>
    <p>The whole thing, alone, on a plain ground works best.</p>
    <div className="rp-strip" role="group" aria-label="Which photograph">{pictures.map((p) => <button key={p.n} type="button" aria-label={`Photograph ${p.n}`} aria-pressed={p.n === n} disabled={going} onClick={() => setN(p.n)}><img src={pictureUrl(id, p.n, { side: 320 })} alt="" /></button>)}</div>
    {going ? <p className="rp-wait" role="status"><i aria-hidden="true" />HS {repair.work.does}. It takes about ten minutes; you can leave this page.</p>
      : <><p className="rp-shape-goes">Photograph {n} goes to {shaper.goes_to}, which is given back afterwards. That uses about 0.2 of your units.</p>
        <div className="rp-go"><button type="button" className="wb-btn is-primary" disabled={busy || repair.going} onClick={() => { setAnew(false); act(() => makeShape(id, n)); }}>Make the shape</button>{shape && <button type="button" className="wb-btn" onClick={() => setAnew(false)}>Keep the one there is</button>}</div></>}
  </section>;
}
