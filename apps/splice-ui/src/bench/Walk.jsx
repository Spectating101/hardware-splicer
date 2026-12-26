import { useEffect, useRef, useState } from "react";
import { Icon } from "./icons.jsx";

const STAYS_MS = (step) => 2600 + step.says.length * 38; // as long as it takes to read

/** Walks through ``steps`` ({key, title, says}): plays by itself from ``playing`` on, and stops for good when somebody takes over. ``onStep`` gets each step's key. */
export function Walk({ steps, playing = false, taken = 0, onStep }) {
  const [at, setAt] = useState(0); const [on, setOn] = useState(playing);
  const tell = useRef(onStep); tell.current = onStep;
  useEffect(() => { if (taken) setOn(false); }, [taken]);
  useEffect(() => {
    if (!on) return undefined;
    const next = setTimeout(() => { const to = (at + 1) % steps.length; setAt(to); tell.current(steps[to].key); }, STAYS_MS(steps[at]));
    return () => clearTimeout(next);
  }, [on, at, steps]);
  const go = (to) => { setOn(false); setAt(to); tell.current(steps[to].key); };
  const now = steps[at];
  return <section className="wk" aria-label="A walk through the circuit">
    <div className="wk-says" aria-live={on ? "off" : "polite"}><h2>{now.title}</h2><p>{now.says}</p></div>
    <div className="wk-bar"><button type="button" className="wb-btn" aria-label="Back" disabled={at === 0} onClick={() => go(at - 1)}><Icon name="back" size={14} /></button>
      <button type="button" className="wb-btn" aria-pressed={on} onClick={() => { if (!on) tell.current(now.key); setOn(!on); }}>{on ? "Stop" : "Play"}</button>
      <button type="button" className="wb-btn" aria-label="Next" disabled={at === steps.length - 1} onClick={() => go(at + 1)}><Icon name="chevron" size={14} /></button>
      <ol>{steps.map((s, i) => <li key={i}><button type="button" aria-label={s.title} title={s.title} aria-current={i === at ? "step" : undefined} onClick={() => go(i)} /></li>)}</ol></div>
  </section>;
}
