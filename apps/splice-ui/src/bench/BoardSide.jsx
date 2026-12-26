import { useEffect, useMemo, useRef, useState } from "react";
import { Do } from "./AtAGlance.jsx";
import { keyOf } from "./circuit.js";
import { Walk } from "./Walk.jsx";
import { walkOf } from "./walk.js";

const some = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** What the check of a board came to. Nothing found is never told as a pass, and what is only a maker's own rule is told as that. */
function Found({ told, onRef }) {
  if (told.failed) return <p className="bd-error" role="alert">{told.failed}</p>;
  return <div className="bs-found" role="status"><h3>{told.found.length ? `${some(told.found.length + told.more, "thing")} to look at` : "No short and no missing connection found"}</h3>
    {told.found.length > 0 && <ul>{told.found.map((f) => <li key={f.says}>{f.says} {f.refs.map((r) => <button key={r} type="button" className="bd-link" onClick={() => onRef(r)}>Show {r}</button>)}</li>)}</ul>}
    <p className="bd-quiet">{told.ran} looked for tracks that touch and connections that are missing. That is not a test of the board.{told.close > 0 && ` ${some(told.close, "place")} lie closer than KiCad's usual rules; this board's own rules are not in the file.`}</p></div>;
}

/**
 * Beside a board: the walk through it, and what one can do with it. ``boards``: what ``useBoards`` gave; ``check(name, signal)`` looks for faults; ``page``: the address of the board as one page;
 * ``onBroken``: the board on somebody's table does not work.
 */
export function BoardSide({ boards, check, page, busy, onBroken }) {
  const { circuit, n, path, light, pick, taken, waits } = boards;
  const steps = useMemo(() => walkOf(circuit, n), [circuit, n]);
  const [told, setTold] = useState(null); const [going, setGoing] = useState(false); const [dumb, setDumb] = useState(false);
  const stop = useRef(null);
  useEffect(() => { setTold(null); setGoing(false); setDumb(false); return () => stop.current?.abort(); }, [path]);
  const run = () => {
    stop.current = new AbortController(); const { signal } = stop.current; setGoing(true); setTold(null);
    check(path, signal).then((got) => { if (!signal.aborted) setTold(got); }).catch((err) => { if (!signal.aborted) setTold({ failed: err.message }); }).finally(() => { if (!signal.aborted) setGoing(false); });
  };
  const show = (ref) => pick(keyOf(n, "part", ref));
  const silent = (circuit?.parts ?? []).filter((p) => !p.does && !p.says).map((p) => p.ref);
  return <div className="bs">
    {steps.length > 0 ? <Walk key={`${path} ${n}`} steps={steps} taken={taken} onStep={light} /> : waits && <p className="bd-quiet" role="status">HS reads its circuit…</p>}
    {circuit?.failed && <p className="bd-error" role="alert">HS could not read its circuit: {circuit.failed}</p>}
    <Do items={[path && ["check", going ? "Checking…" : "Check it for faults", going ? null : run, "It is being checked"], path && ["download", "Save as a page", page(path)],
      silent.length > 0 && ["help", `${some(silent.length, "part")} not explained`, () => setDumb((d) => !d)], onBroken && ["mend", "Mine does not work", busy ? null : onBroken]]} />
    {going && <p className="rp-wait" role="status"><i aria-hidden="true" />KiCad checks it on this computer. A small board takes seconds, a large one a minute.</p>}
    {told && <Found told={told} onRef={show} />}
    {dumb && <div className="bs-silent"><p className="bd-quiet">The connections do not say what these are for.</p><p>{silent.map((r) => <button key={r} type="button" className="bd-link" onClick={() => show(r)}>{r}</button>)}</p></div>}
  </div>;
}
