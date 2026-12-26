import { useCallback, useMemo, useState } from "react";
import { BoardStage } from "../bench/BoardStage.jsx";
import { CircuitDock, CircuitSheet } from "../bench/Circuit.jsx";
import { chosenIn } from "../bench/circuit.js";
import { Ide, useWide } from "../bench/ide.jsx";
import { Walk } from "../bench/Walk.jsx";
import { walkOf } from "../bench/walk.js";

const still = () => window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches ?? false;

/** One board on a page of its own: it walks through itself until somebody touches it, then it is theirs. ``board``: {title, from, at, circuit, geometry, size_mm}. */
export function BoardPage({ board, model, says = "Computer model. A plain block stands for a part whose shape nobody published.", onBack = null }) {
  const wide = useWide();
  const { circuit, geometry } = board;
  const circuits = useMemo(() => [circuit], [circuit]);
  const steps = useMemo(() => walkOf(circuit), [circuit]);
  const [chosen, setChosen] = useState(null);
  const [taken, setTaken] = useState(0); // how often somebody took over
  const [open, setOpen] = useState(false); // whether what is chosen stands beside the board, because a person chose it
  const fetched = useCallback(() => Promise.resolve(geometry), [geometry]);
  const pick = (key) => { setTaken((t) => t + 1); setChosen((c) => (c === key ? null : key)); setOpen(Boolean(key) && key !== chosen); };
  const at = open ? chosenIn(circuits, chosen) : null;
  const figures = [[circuit.parts.length, "components"], [circuit.nets.length, "wires"], ...(board.size_mm ? [[board.size_mm.map((v) => Math.round(v * 10) / 10).join(" × "), "mm"]] : [])];
  return <Ide.Provider value={{ wide, title: null, side: null, status: null, jump: null }}><div className="hs-bench ide pg" data-wide={wide || undefined}>
    <header className="pg-head"><h1>{board.title}</h1><ul>{figures.map(([n, of]) => <li key={of}><strong>{n}</strong> {of}</li>)}</ul>{onBack && <button type="button" className="wb-btn" onClick={onBack}>Open another</button>}</header>
    <main className="pg-look" onPointerDown={(e) => { if (e.target.tagName === "CANVAS") setTaken((t) => t + 1); }}>
      <BoardStage circuits={circuits} n={0} chosen={chosen} onPick={pick} url={model} geometry={fetched} title={board.title} says={says} />
      {steps.length > 1 && <Walk steps={steps} playing={!still()} taken={taken} onStep={(key) => { setChosen(key); setOpen(false); }} />}
    </main>
    <aside className="pg-side" aria-label="The circuit">{at ? <CircuitSheet key={chosen} at={at} onPick={pick} onClose={() => { setOpen(false); setChosen(null); }} /> : <CircuitDock circuits={circuits} chosen={chosen} onPick={pick} />}</aside>
    <footer className="pg-foot">Worked out by Hardware Splicer from {board.from}, {board.at}. Nothing here was measured, and it is no approval of the board.</footer>
  </div></Ide.Provider>;
}
