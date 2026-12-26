import { useCallback, useMemo, useState } from "react";
import { BoardStage } from "../bench/BoardStage.jsx";
import { CircuitDock, CircuitSheet } from "../bench/Circuit.jsx";
import { chosenIn } from "../bench/circuit.js";
import { Ide, useWide } from "../bench/ide.jsx";
import { Walk } from "../bench/Walk.jsx";
import { walkOf } from "../bench/walk.js";
import { canUseWebGL } from "../bench/webgl.js";
import { Flat } from "./Flat.jsx";

const still = () => window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches ?? false;
const SHAPES = "https://www.kicad.org/libraries/license/";

/** What the board is, in figures. */
export function Figures({ board }) {
  const { circuit, size_mm: mm } = board;
  const figures = [[circuit.parts.length, "components"], [circuit.nets.length, "wires"], ...(mm ? [[mm.map((v) => Math.round(v * 10) / 10).join(" × "), "mm"]] : [])];
  return <ul className="pg-figures">{figures.map(([n, of]) => <li key={of}><strong>{n}</strong> {of}</li>)}</ul>;
}

/** What everything on the page stands in. ``plain``: the start, where the tools of the 3D view would only be in the way. */
export function Frame({ plain = false, children }) {
  const wide = useWide();
  return <Ide.Provider value={{ wide: wide && !plain, title: null, side: null, status: null, jump: null }}><div className="hs-bench ide pg" data-first={plain || undefined}>{children}</div></Ide.Provider>;
}

/** The board, the walk through it, its components and where all of it comes from. ``model``: null where its edge does not make one board; the rest stands all the same. ``named``: its name stands over its components, not over the page. */
export function BoardBody({ board, model, says = board.says ?? "Computer model. A plain block stands for a part whose shape nobody published.", named = false, credits = null }) {
  const { circuit, geometry } = board;
  const circuits = useMemo(() => [circuit], [circuit]);
  const steps = useMemo(() => walkOf(circuit), [circuit]);
  const solid = useMemo(canUseWebGL, []);
  const [chosen, setChosen] = useState(null);
  const [taken, setTaken] = useState(0); // how often somebody took over
  const [open, setOpen] = useState(false); // whether what is chosen stands beside the board, because a person chose it
  const fetched = useCallback(() => Promise.resolve(geometry), [geometry]);
  const pick = (key) => { setTaken((t) => t + 1); setChosen((c) => (c === key ? null : key)); setOpen(Boolean(key) && key !== chosen); };
  const at = open ? chosenIn(circuits, chosen) : null;
  return <>
    <main className="pg-look" onPointerDown={(e) => { if (e.target.tagName === "CANVAS") setTaken((t) => t + 1); }}>
      {solid && model ? <BoardStage circuits={circuits} n={0} chosen={chosen} onPick={pick} url={model} geometry={fetched} title={board.title} says={says} /> : <Flat circuit={circuit} geometry={fetched} chosen={chosen} onPick={pick} title={board.title} />}
      {steps.length > 1 && <Walk steps={steps} playing={!still()} taken={taken} onStep={(key) => { setChosen(key); setOpen(false); }} />}
    </main>
    <aside className="pg-side" aria-label="The circuit">
      {named && <div className="pg-this"><h2>{board.title}</h2><Figures board={board} /></div>}
      {board.unnamed && <p className="pg-note">This file does not say what the pins of its chips are called, so less can be told. KiCad 6 and newer write it down when the board is updated from its schematic.</p>}
      {at ? <CircuitSheet key={chosen} at={at} onPick={pick} onClose={() => { setOpen(false); setChosen(null); }} /> : <CircuitDock circuits={circuits} chosen={chosen} onPick={pick} />}</aside>
    <footer className="pg-foot"><p>Worked out by Hardware Splicer from {board.from}{circuit.from === "schematic" && " and its schematic"}{board.host ? `, fetched from ${board.host}` : ""}, {board.at}. Nothing here was measured, and it is no approval of the board.</p>
      <p>Part shapes: <a href={SHAPES} target="_blank" rel="noreferrer">KiCad libraries, CC-BY-SA 4.0 with exception</a>{credits && <> · <a href={credits}>All credits</a></>}</p></footer>
  </>;
}

/** One board on a page of its own: it walks through itself until somebody touches it, then it is theirs. ``board``: {title, from, at, circuit, geometry, size_mm}. ``acts``: the buttons beside its name. */
export function BoardPage({ board, acts = null, ...how }) {
  return <Frame><header className="pg-head"><h1>{board.title}</h1><Figures board={board} />{acts && <div className="pg-acts">{acts}</div>}</header><BoardBody board={board} {...how} /></Frame>;
}
