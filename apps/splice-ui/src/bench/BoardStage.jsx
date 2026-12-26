import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { CircuitDock, CircuitSheet } from "./Circuit.jsx";
import { written } from "../page/edge.js";
import { chosenIn, copperOf, keyOf, refsOf } from "./circuit.js";
import { useIde } from "./ide.jsx";
import { Toolbar } from "./Tools3D.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));

/** The board drawn here, out of its file and the shapes at hand, which takes a second or two; KiCad's own drawing of it takes up to a minute the first time. "" while it is made, null where it cannot be. */
function useQuick(geometry, shapes) {
  const [quick, setQuick] = useState(shapes ? "" : null);
  useEffect(() => {
    if (!shapes) return undefined;
    let here = true; let url = null;
    (async () => {
      const [{ partsOf, plateOf }, board, shapeOf] = await Promise.all([import("../page/plate.js"), geometry(), import("../page/shapes.js").then((m) => m.shapesAt(shapes))]);
      if (await shapeOf.none()) throw new Error("no shapes were prepared here"); // each part would be a grey block, though KiCad has its shape
      url = await plateOf(board, await partsOf(board, shapeOf));
      if (here) setQuick(url); else URL.revokeObjectURL(url);
    })().catch((err) => { console.warn(`HS draws this board with KiCad: ${err.message}`); if (here) setQuick(null); });
    return () => { here = false; if (url) URL.revokeObjectURL(url); };
  }, [geometry, shapes]);
  return quick;
}

/** A board in 3D with circuit ``n`` of ``circuits`` in it: what is chosen lights up, a chosen wire shows its copper, and a part that is pressed is chosen.
 * ``geometry`` fetches the board's drawn geometry. ``children`` stand in the bar over it. Give it a key for each board. */
export function BoardStage({ circuits, n, chosen, onPick, url, geometry, title, shapes = null, says = "Computer model. Nothing has been built. A plain block stands for a part whose shape nobody published.", children }) {
  const { wide } = useIde();
  const [plate, setPlate] = useState(null); const [units, setUnits] = useState([]); const [lit, setLit] = useState(false);
  const once = useMemo(() => { let got = null; return () => (got ??= geometry()); }, [geometry]); // the file is read once, whoever asks for it
  const board = useCallback(() => once().then((b) => { setPlate(b); return b; }), [once]);
  const quick = useQuick(once, shapes); const from = lit || quick === null ? url : quick; // as it looks, copper and print and all, is KiCad's to draw
  const at = chosenIn(circuits, chosen); const here = Boolean(at) && at.n === n;
  const refs = useMemo(() => (here ? [...new Set(refsOf(at).map(written))] : []), [chosen, here]); // eslint-disable-line react-hooks/exhaustive-deps
  const bodies = useMemo(() => units.filter((u) => refs.includes(u)), [refs, units]);
  const paint = useMemo(() => ({ colourOf: null, chosen: new Set(bodies), bad: new Set(), later: null }), [bodies]);
  const copper = useMemo(() => (here && at.kind === "net" && plate ? { ...copperOf(plate, at.id), kind: at.thing.kind } : null), [chosen, here, plate]); // eslint-disable-line react-hooks/exhaustive-deps
  const labels = useMemo(() => (!refs.length || refs.length > 24 ? null : bodies.map((r) => ({ units: [r], text: r, main: at.kind === "part" }))), [refs, bodies]); // eslint-disable-line react-hooks/exhaustive-deps
  const looks = <span className="bd-ways" role="group" aria-label="How it is drawn"><button type="button" aria-pressed={!lit} onClick={() => setLit(false)}>Outlined</button><button type="button" aria-pressed={lit} onClick={() => setLit(true)}>As it looks</button></span>;
  const opens = <div className="bd-stage" data-tools={wide ? "" : undefined}>{wide && <Toolbar />}<p className="bd-stage-note" role="status">Opening the board…</p></div>;
  return <div className="ide-stage"><div className="bd-view"><Suspense fallback={opens}>{!from ? opens : <ModelViewer3D key={from} url={from} zUp={false} title={title} drawn={!lit} paint={paint} board={board} copper={copper} labels={labels}
    tools={wide ? {} : null} onUnits={setUnits} onPick={(unit) => onPick(unit && circuits[n]?.parts.some((p) => p.ref === unit) ? keyOf(n, "part", unit) : null)} />}</Suspense></div>
    {(wide || children) && <div className="ide-looks">{wide && looks}{children}</div>}
    <p className="dk-says">{says}</p></div>;
}

/** The boards of ``source``, each in 3D with its circuit: {stage, table, sheet}, or nothing where it has none.
 * ``source``: {circuits(signal), geometry(path), model(path), page(path)}, the same object as long as it is the same thing. ``source.boards``: the paths of its boards where they are known beforehand,
 * so that the first is drawn while its circuit is still being read. ``source.beside``: what one can do with it stands beside the board, and not on it. */
export function useBoards(source, title) {
  const [got, setGot] = useState({ of: null, circuits: [] }); const [chosen, setChosen] = useState(null);
  const [taken, setTaken] = useState(0); const [shown, setShown] = useState(false); // how often a person chose something; whether what is chosen was chosen by them, and not by a walk
  const circuits = got.of === source ? got.circuits : []; // of the thing one was at before, nothing is shown or asked for
  const [path, setPath] = useState(null); // the board that is shown
  const [which, setWhich] = useState(0); // the circuit in the table
  useEffect(() => {
    setGot({ of: null, circuits: [] }); setChosen(null); setPath(source?.boards?.[0] ?? null); if (!source) return undefined;
    const ctrl = new AbortController();
    source.circuits(ctrl.signal).then((c) => { if (ctrl.signal.aborted) return; const all = c?.circuits ?? []; const i = Math.max(0, all.findIndex((x) => x.board)); setGot({ of: source, circuits: all }); setWhich(i); setPath(all[i]?.board ?? null); }).catch(() => { if (!ctrl.signal.aborted) setGot({ of: source, circuits: [] }); }); // an engine from before this has none
    return () => ctrl.abort();
  }, [source]);
  const geometry = useCallback(() => source.geometry(path), [source, path]);
  const waits = Boolean(source) && got.of !== source;
  if (!circuits.length && !(waits && path)) return { waits };
  const light = (key) => { const to = chosenIn(circuits, key); if (to?.circuit.board) setPath(to.circuit.board); setChosen(key); setShown(false); };
  const pick = (key) => { light(chosen === key ? null : key); setShown(chosen !== key); setTaken((n) => n + 1); };
  const show = (i) => { setWhich(i); setChosen(null); if (circuits[i].board) setPath(circuits[i].board); };
  const at = chosenIn(circuits, chosen);
  return {
    waits, light, pick, taken, n: which, circuit: circuits[which] ?? null, path,
    sheet: at && shown && <CircuitSheet key={chosen} at={at} onPick={pick} onClose={() => setChosen(null)} />,
    table: circuits.length > 0 && <CircuitDock circuits={circuits} chosen={chosen} onPick={pick} shown={which} onShow={show} />,
    stage: path && <BoardStage key={path} circuits={circuits} n={circuits.findIndex((c) => c.board === path)} chosen={chosen} onPick={(key) => { setChosen(key); setShown(Boolean(key)); setTaken((n) => n + 1); }} url={source.model(path)} geometry={geometry} title={title} shapes={source.shapes ?? null}>
      {!source.beside && <a className="wb-btn" href={source.page(path)} download title="Its 3D model and what every component does, in one file that opens anywhere">Save as a page</a>}</BoardStage>,
  };
}
