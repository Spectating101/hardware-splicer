import { useEffect, useMemo, useState } from "react";
import { blocksOf, chosenIn, copperOf, keyOf, refsOf } from "../bench/circuit.js";
import { loopsOf } from "./edge.js";

const line = (points) => `M${points.map(([x, y]) => `${x} ${y}`).join("L")}`;

/** The board from above, where the browser cannot draw in 3D: its edge, its parts, what is chosen and the copper of a chosen wire. */
export function Flat({ circuit, geometry, chosen, onPick, title }) {
  const [board, setBoard] = useState(null);
  useEffect(() => { let here = true; geometry().then((b) => here && setBoard(b)); return () => { here = false; }; }, [geometry]);
  const drawn = useMemo(() => board && { edge: loopsOf(board.edges ?? []).map((l) => `${line(l)}Z`).join(""), parts: blocksOf(board) }, [board]);
  if (!drawn) return null;
  const at = chosenIn([circuit], chosen); const lit = new Set(refsOf(at)); const copper = at?.kind === "net" ? copperOf(board, at.id) : null;
  const { x, y, w, h } = board.bbox; const room = Math.max(w, h) * 0.04; const small = Math.max(w, h) / 45;
  return <div className="ide-stage"><svg className="fl" viewBox={`${x - room} ${y - room} ${w + 2 * room} ${h + 2 * room}`} role="img" aria-label={`${title}, from above`} onClick={() => onPick(null)}>
    <path className="fl-edge" d={drawn.edge || `M${x} ${y}h${w}v${h}h${-w}Z`} fillRule="evenodd" strokeWidth={small / 9} />
    {copper?.tracks.map((t, i) => <path key={i} className="fl-copper" d={line(t.points)} strokeWidth={Math.max(t.width, small / 5)} />)}
    {drawn.parts.map((p) => <g key={p.ref} className="fl-part" data-on={lit.has(p.ref) || undefined} data-under={p.under || undefined} onClick={(e) => { e.stopPropagation(); onPick(circuit.parts.some((c) => c.ref === p.ref) ? keyOf(0, "part", p.ref) : null); }}>
      <rect x={p.box[0]} y={p.box[1]} width={p.box[2] - p.box[0]} height={p.box[3] - p.box[1]} strokeWidth={small / 12}><title>{p.ref}</title></rect>
      {(lit.has(p.ref) && lit.size < 25) && <text x={(p.box[0] + p.box[2]) / 2} y={p.box[1] - small / 4} fontSize={small} strokeWidth={small / 4}>{p.ref}</text>}</g>)}
  </svg><p className="dk-says">This browser does not draw in 3D, so this is the board from above.</p></div>;
}
