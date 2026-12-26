import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { CircuitDock, CircuitSheet } from "./Circuit.jsx";
import { bodiesOf, chosenIn, copperOf, keyOf, refsOf } from "./circuit.js";
import { useIde } from "./ide.jsx";

const ModelViewer3D = lazy(() => import("./ModelViewer3D.jsx"));

/** A board in 3D with circuit ``n`` of ``circuits`` in it: what is chosen lights up, a chosen wire shows its copper, and a part that is pressed is chosen.
 * ``geometry`` fetches the board's drawn geometry. ``children`` stand in the bar over it. Give it a key for each board. */
export function BoardStage({ circuits, n, chosen, onPick, url, geometry, title, says = "Computer model. Nothing has been built. A plain block stands for a part whose shape nobody published.", children }) {
  const { wide } = useIde();
  const [plate, setPlate] = useState(null); const [units, setUnits] = useState([]); const [lit, setLit] = useState(false);
  const board = useCallback(() => geometry().then((b) => { setPlate(b); return b; }), [geometry]);
  const at = chosenIn(circuits, chosen); const here = Boolean(at) && at.n === n;
  const bodies = useMemo(() => (here ? bodiesOf(at, { units, onBoard: true, parts: [] }) : []), [chosen, here, units]); // eslint-disable-line react-hooks/exhaustive-deps
  const paint = useMemo(() => ({ colourOf: null, chosen: new Set(bodies), bad: new Set(), later: null }), [bodies]);
  const copper = useMemo(() => (here && at.kind === "net" && plate ? { ...copperOf(plate, at.id), kind: at.thing.kind } : null), [chosen, here, plate]); // eslint-disable-line react-hooks/exhaustive-deps
  const labels = useMemo(() => { const refs = here ? refsOf(at) : []; return !refs.length || refs.length > 24 ? null : refs.filter((r) => units.includes(r)).map((r) => ({ units: [r], text: r, main: at.kind === "part" })); }, [chosen, here, units]); // eslint-disable-line react-hooks/exhaustive-deps
  const looks = <span className="bd-ways" role="group" aria-label="How it is drawn"><button type="button" aria-pressed={!lit} onClick={() => setLit(false)}>Outlined</button><button type="button" aria-pressed={lit} onClick={() => setLit(true)}>As it looks</button></span>;
  return <div className="ide-stage"><div className="bd-view"><Suspense fallback={<p className="bd-stage-note">Opening the board…</p>}><ModelViewer3D url={url} zUp={false} title={title} drawn={!lit} paint={paint} board={board} copper={copper} labels={labels}
    tools={wide ? {} : null} onUnits={setUnits} onPick={(unit) => onPick(unit && circuits[n]?.parts.some((p) => p.ref === unit) ? keyOf(n, "part", unit) : null)} /></Suspense></div>
    {(wide || children) && <div className="ide-looks">{wide && looks}{children}</div>}
    <p className="dk-says">{says}</p></div>;
}

/** The boards of ``source``, each in 3D with its circuit: {stage, table, sheet}, or nothing where it has none.
 * ``source``: {circuits(signal), geometry(path), model(path), page(path)}, the same object as long as it is the same thing. */
export function useBoards(source, title) {
  const [circuits, setCircuits] = useState([]); const [chosen, setChosen] = useState(null);
  const [path, setPath] = useState(null); // the board that is shown
  const [which, setWhich] = useState(0); // the circuit in the table
  useEffect(() => {
    setCircuits([]); setChosen(null); setPath(null); if (!source) return undefined;
    const ctrl = new AbortController();
    source.circuits(ctrl.signal).then((c) => { if (ctrl.signal.aborted) return; const all = c?.circuits ?? []; const i = Math.max(0, all.findIndex((x) => x.board)); setCircuits(all); setWhich(i); setPath(all[i]?.board ?? null); }).catch(() => {}); // an engine from before this has none
    return () => ctrl.abort();
  }, [source]);
  const geometry = useCallback(() => source.geometry(path), [source, path]);
  if (!circuits.length) return {};
  const pick = (key) => { const to = chosenIn(circuits, key); if (to?.circuit.board) setPath(to.circuit.board); setChosen((c) => (c === key ? null : key)); };
  const show = (i) => { setWhich(i); setChosen(null); if (circuits[i].board) setPath(circuits[i].board); };
  const at = chosenIn(circuits, chosen);
  return {
    sheet: at && <CircuitSheet key={chosen} at={at} onPick={pick} onClose={() => setChosen(null)} />,
    table: <CircuitDock circuits={circuits} chosen={chosen} onPick={pick} shown={which} onShow={show} />,
    stage: path && <BoardStage key={path} circuits={circuits} n={circuits.findIndex((c) => c.board === path)} chosen={chosen} onPick={setChosen} url={source.model(path)} geometry={geometry} title={title}>
      <a className="wb-btn" href={source.page(path)} download title="Its 3D model and what every component does, in one file that opens anywhere">Save as a page</a></BoardStage>,
  };
}
