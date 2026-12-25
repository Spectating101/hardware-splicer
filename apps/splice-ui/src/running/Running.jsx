import { useEffect, useRef, useState } from "react";
import "./running.css";

/**
 * A design that runs, in the whole window. The picture and its story come from ``show``; here are only the words, the bar, and the way back.
 * What changes sixty times a second is written into the page directly, not through React.
 */
export default function Running({ url, play = null, ask, title, onClose, still = false }) {
  const host = useRef(null); const root = useRef(null); const api = useRef(null); const el = useRef({}); const [ready, setReady] = useState(null); const [error, setError] = useState("");
  const [on, setOn] = useState({ playing: true, speed: 0, names: false, casing: true, sound: false }); const [now, setNow] = useState({ run: 0, seen: "whole" });
  const is = (k) => (n) => { el.current[k] = n; };
  useEffect(() => {
    let gone = false; let was = "";
    const tell = (s) => {
      const e = el.current; if (!e.big || !e.at) return;
      e.big.textContent = s.big; e.big.toggleAttribute("data-over", Boolean(s.over)); e.small.textContent = s.small; e.at.style.transform = `scaleX(${Math.min(1, s.t / s.seconds)})`;
      e.clock.textContent = `${s.t.toFixed(2)} s`; e.slow.textContent = s.playing && s.pace < 0.6 ? `slowed ${Math.max(2, Math.round(1 / s.pace))}x` : "";
      if (e.names && !e.names.hidden) s.places.forEach(([, x, y, front], i) => { const n = e.names.children[i]; if (n) { n.style.transform = `translate(${x}px, ${y}px) translate(-50%, -100%)`; n.hidden = !front; } });
      if (`${s.run} ${s.seen}` !== was) { was = `${s.run} ${s.seen}`; setNow({ run: s.run, seen: s.seen }); }
    };
    import("./show.js").then(({ show }) => (gone ? null : show(host.current, { url, play, ask, tell, still }))).then((x) => { if (!x) return; if (gone) { x.dispose(); return; } api.current = x; if (import.meta.env?.DEV || window.__film) window.__show = x; setReady(x); }).catch((err) => { if (!gone) setError(err?.message || "This browser cannot draw it."); });
    return () => { gone = true; api.current?.dispose(); api.current = null; };
  }, [url, play, ask, still]);
  useEffect(() => { root.current?.focus(); const key = (e) => { if (e.key === "Escape") { e.stopPropagation(); onClose?.(); } else if (!api.current || api.current.alone) return; else if (e.key === " " && !["BUTTON", "INPUT"].includes(e.target.tagName)) { e.preventDefault(); flip("playing"); } else if (/^[1-9]$/.test(e.key) && api.current?.runs[e.key - 1]) api.current.choose(e.key - 1); }; window.addEventListener("keydown", key, true); return () => window.removeEventListener("keydown", key, true); }, [onClose]); // eslint-disable-line react-hooks/exhaustive-deps
  const flip = (k) => setOn((o) => { const v = !o[k]; const a = api.current; if (k === "playing") a?.play(v); if (k === "casing") a?.casing(v); if (k === "sound") a?.sound(v); return { ...o, [k]: v }; });
  const run = ready?.runs?.[now.run]; const staged = ready && !ready.alone; // one that acts by itself has its own words and keys
  return (
    <div className="rn" role="dialog" aria-modal="true" aria-label={`${title}, running`} ref={root} tabIndex={-1} data-ready={ready ? "" : undefined} data-alone={ready?.alone ? "" : undefined}>
      <div className="rn-stage" ref={host} />
      <div className="rn-names" ref={is("names")} hidden={!on.names}>{ready?.names?.map((n, i) => <span key={n + i}>{n}</span>)}</div>
      <div className="rn-read" hidden={Boolean(ready?.alone)}><h1>{title}</h1><strong ref={is("big")} /><span ref={is("small")} />{run && <p><b>{run.name}.</b> {run.says}</p>}</div>
      {!ready && <p className="rn-wait" role="status">{error || "Setting it up…"}</p>}
      <button type="button" className="rn-close" onClick={onClose} aria-label="Back to the design">Back<span> to the design</span></button>
      {staged && <div className="rn-bar"><i ref={is("at")} />
        <div><button type="button" className="rn-play" onClick={() => flip("playing")}>{on.playing ? "Pause" : "Play"}</button>
          <input type="range" min="-2" max="1" step="0.25" value={on.speed} aria-label="Speed" onChange={(e) => { const s = Number(e.target.value); api.current?.speed(2 ** s); setOn((o) => ({ ...o, speed: s })); }} /><output>{(2 ** on.speed).toFixed(on.speed < 0 ? 2 : 1)}x</output>
          <div className="rn-runs">{ready.runs.map((r, i) => <button key={r.name + i} type="button" data-kind={r.kind} aria-pressed={i === now.run} onClick={() => { api.current?.choose(i); if (!on.playing) flip("playing"); }}><b>{i + 1}</b>{r.name}</button>)}</div>
          <span className="rn-clock" ref={is("clock")} /><span className="rn-slow" ref={is("slow")} /></div>
        <div><ul className="rn-key">{ready.about.key.map(([c, says]) => <li key={says}><i style={{ background: c }} />{says}</li>)}</ul>
          <div className="rn-views">{ready.about.views.map(([k, name]) => <button key={k} type="button" aria-pressed={now.seen === k} onClick={() => api.current?.view(k)}>{name}</button>)}</div>
          {[["names", "Names"], ["casing", "Casing"], ["sound", "Sound"]].map(([k, name]) => <button key={k} type="button" aria-pressed={on[k]} onClick={() => flip(k)}>{name}</button>)}</div></div>}
      {staged && <p className="rn-true">{ready.about.honest}{play.older ? " The design has changed since: this is an older run." : ""}</p>}
    </div>
  );
}
